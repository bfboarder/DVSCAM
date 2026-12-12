// DVSCAM - ESP32-S3 + OV5640 camera node (Arduino/C version)
//
// The OV5640 makes the JPEG itself: the ESP only forwards it. Small (0.3-0.8 MB for 5 MP),
// so high resolution and fast. The Raspberry Pi decodes the JPEG and cuts out the card.
//
// Endpoints (no web page, only data):
//   GET /status
//       JSON: lane, ip, rssi, battery_v, free_kb, uptime_s, width, height, format, settings,
//       version, build
//   GET /ota?url=http://host/firmware.bin[&token=...]
//       Download new firmware from that URL, install it and restart. A new version that does
//       not get on the wifi after the restart is rolled back automatically.
//   GET /restart[?token=...]
//       Restart the board (after answering), for example to join the strongest access point again.
//
// Lane number, wifi, host name and token live in the board's flash (NVS). The USB build
// (env esp32s3cam) writes them there from config.h at every start; the update build (env ota)
// only reads them, so one update file fits every lane. See platformio.ini.
//   GET /capture?ae=-2            automatic exposure with this level (-2..2)
//   GET /capture?exp=300&gain=0   fixed exposure
//       Always the whole frame as a greyscale JPEG (x/y/w/h/s are ignored: the Pi crops).
//       Headers X-Width / X-Height / X-Format: jpeg / X-Capture-Ms.

#include <Arduino.h>
#include <WiFi.h>
#include <HTTPUpdate.h>
#include <Preferences.h>
#include "esp_camera.h"
#include "esp_heap_caps.h"
#include "esp_ota_ops.h"
#include "config.h"

#define FW_VERSION "0.5.0"   // raise for every release; shown in /status
#ifndef OTA_BUILD
#define OTA_BUILD 0          // 1 = update file for all lanes (env ota in platformio.ini)
#endif
#if OTA_BUILD
#define BUILD_KIND "ota"
#else
#define BUILD_KIND "usb"
#endif
// The server finds this text in an uploaded firmware.bin to show its version and check its kind.
extern "C" __attribute__((used)) const char FW_ID[] = "DVSCAM-FW " FW_VERSION " " BUILD_KIND " ";
#ifndef STATIC_IP
#define STATIC_IP 0          // 0 = address from DHCP
#endif
#ifndef STATIC_NET
#define STATIC_NET 192, 168, 0   // first three numbers of the camera network (the Pi is .1)
#endif
#ifndef OTA_TOKEN
#define OTA_TOKEN ""         // empty = /ota works without a token (only on a closed network)
#endif
#ifndef RSSI_LOG
#define RSSI_LOG 1
#endif
#ifndef CAMERA_IDLE_OFF
#define CAMERA_IDLE_OFF 1    // camera off between photos: cooler (less noise), ~40 mA less
#endif

static const size_t CHUNK = 16384;
static bool camOn = false;
static int frameW = 0, frameH = 0;
static int jpegQuality = JPEG_QUALITY;                // can be raised at run time (?q= or automatically)
// one fixed copy buffer, reserved once at start-up: no allocating and freeing per photo,
// so the PSRAM cannot get fragmented by it
static const size_t JPEG_BUF_SIZE = 1400 * 1024;
static uint8_t *jpegBuf = nullptr;

// exposure: wanted = what the Pi asked for, current = what the sensor has now
struct Exposure {
  bool fixed;
  int ae;
  int exp;
  int gain;
  bool operator==(const Exposure &o) const {
    return fixed == o.fixed && (fixed ? (exp == o.exp && gain == o.gain) : ae == o.ae);
  }
};
static Exposure wanted = {false, DEFAULT_AE, 0, 0};
static Exposure current = {false, 99, -1, -1};      // "nothing applied yet"

WiFiServer server(80);

// ---- settings in flash (NVS) --------------------------------------------------
struct Settings {
  int lane;
  String ssid, password, hostname, token;
  bool staticIp;
};
static Settings cfg;

#if OTA_BUILD
// update build: use what the USB build stored on this board
bool loadSettings() {
  Preferences p;
  if (!p.begin("dvscam", true)) return false;        // nothing stored yet
  bool ok = p.isKey("lane") && p.isKey("ssid");
  if (ok) {
    cfg.lane = p.getInt("lane");
    cfg.ssid = p.getString("ssid");
    cfg.password = p.getString("password");
    cfg.hostname = p.getString("hostname");
    cfg.token = p.getString("token");
    cfg.staticIp = p.getBool("static_ip");
  }
  p.end();
  return ok;
}
#else
// USB build: config.h is the truth; store it so that a later update build keeps it
static void putIfChanged(Preferences &p, const char *key, const String &value) {
  if (!p.isKey(key) || p.getString(key) != value) p.putString(key, value);
}

bool loadSettings() {
  cfg = {LANE, WIFI_SSID, WIFI_PASSWORD, HOSTNAME, OTA_TOKEN, STATIC_IP != 0};
  Preferences p;
  if (p.begin("dvscam", false)) {                    // only write what changed: spares the flash
    if (!p.isKey("lane") || p.getInt("lane") != cfg.lane) p.putInt("lane", cfg.lane);
    putIfChanged(p, "ssid", cfg.ssid);
    putIfChanged(p, "password", cfg.password);
    putIfChanged(p, "hostname", cfg.hostname);
    putIfChanged(p, "token", cfg.token);
    if (!p.isKey("static_ip") || p.getBool("static_ip") != cfg.staticIp) p.putBool("static_ip", cfg.staticIp);
    p.end();
  } else {
    Serial.println("WARNING: could not store the settings in flash");
  }
  return true;
}
#endif

// ---- wifi -------------------------------------------------------------------
void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(cfg.hostname.c_str());
  WiFi.setSleep(false);                              // no power saving: much faster sending
  if (cfg.staticIp) {
    // fixed address from the lane number: lane N gets x.x.x.(100+N); the Pi is x.x.x.1
    IPAddress ip(STATIC_NET, 100 + cfg.lane), gateway(STATIC_NET, 1), mask(255, 255, 255, 0);
    WiFi.config(ip, gateway, mask, gateway);
  }
  WiFi.begin(cfg.ssid.c_str(), cfg.password.c_str());
  Serial.print("Connecting to wifi");
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("No wifi, restarting in 5 s");
    delay(5000);
    ESP.restart();
  }
  Serial.printf("Connected: %s  RSSI %d\n", WiFi.localIP().toString().c_str(), WiFi.RSSI());
}

// ---- camera -----------------------------------------------------------------
bool applyExposure() {
  if (wanted == current) return false;
  sensor_t *s = esp_camera_sensor_get();
  if (wanted.fixed) {
    s->set_exposure_ctrl(s, 0);
    s->set_gain_ctrl(s, 0);
    s->set_aec_value(s, wanted.exp);
    s->set_agc_gain(s, wanted.gain);
  } else {
    s->set_exposure_ctrl(s, 1);
    s->set_gain_ctrl(s, 1);
    s->set_ae_level(s, wanted.ae);
  }
  current = wanted;
  return true;
}

void settle(int frames) {
  for (int i = 0; i < frames; i++) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) return;                                 // no frames coming: do not wait 10 times
    esp_camera_fb_return(fb);
  }
}

bool cameraOn() {
  if (camOn) return true;
  camera_config_t c = {};
  c.pin_pwdn = PIN_PWDN;
  c.pin_reset = PIN_RESET;
  c.pin_xclk = PIN_XCLK;
  c.pin_sccb_sda = PIN_SIOD;
  c.pin_sccb_scl = PIN_SIOC;
  c.pin_d7 = PIN_Y9;
  c.pin_d6 = PIN_Y8;
  c.pin_d5 = PIN_Y7;
  c.pin_d4 = PIN_Y6;
  c.pin_d3 = PIN_Y5;
  c.pin_d2 = PIN_Y4;
  c.pin_d1 = PIN_Y3;
  c.pin_d0 = PIN_Y2;
  c.pin_vsync = PIN_VSYNC;
  c.pin_href = PIN_HREF;
  c.pin_pclk = PIN_PCLK;
  c.xclk_freq_hz = XCLK_MHZ * 1000000;
  c.ledc_timer = LEDC_TIMER_0;
  c.ledc_channel = LEDC_CHANNEL_0;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAME_SIZE;
  c.jpeg_quality = jpegQuality;
  // two buffers, always keep the newest: the camera keeps capturing, so a fresh frame is
  // ready at once. With one buffer it has to start a new 5 MP frame for every request (slow).
  c.fb_count = 2;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;

  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("Camera start failed: 0x%x\n", err);
    return false;
  }
  sensor_t *s = esp_camera_sensor_get();
  s->set_vflip(s, VFLIP);
  s->set_hmirror(s, HMIRROR);
  if (s->set_special_effect) s->set_special_effect(s, 2);   // 2 = greyscale: smaller JPEG, no colour noise
  camOn = true;
  current = {false, 99, -1, -1};
  applyExposure();
  settle(wanted.fixed ? 3 : 10);

  camera_fb_t *fb = esp_camera_fb_get();             // learn the real frame size
  if (fb) {
    frameW = fb->width;
    frameH = fb->height;
    Serial.printf("Camera on: %dx%d, first frame %u bytes, starts with %02X %02X\n", frameW, frameH,
                  (unsigned)fb->len, fb->len > 0 ? fb->buf[0] : 0, fb->len > 1 ? fb->buf[1] : 0);
    esp_camera_fb_return(fb);
  } else {
    Serial.println("Camera on, but no frame");
  }
  return true;
}

void cameraOff() {
  // the 20 MHz camera clock disturbs the 2.4 GHz wifi: stop it while sending
  if (camOn) {
    esp_camera_deinit();
    camOn = false;
  }
  pinMode(PIN_XCLK, OUTPUT);
  digitalWrite(PIN_XCLK, LOW);
}

// ---- battery ----------------------------------------------------------------
float batteryVolts() {
  if (BATTERY_ADC_PIN < 0) return NAN;
  uint32_t mv = 0;
  for (int i = 0; i < 8; i++) mv += analogReadMilliVolts(BATTERY_ADC_PIN);
  return mv / 8.0f / 1000.0f * BATTERY_DIVIDER;
}

// ---- http -------------------------------------------------------------------
bool queryStr(const String &path, const char *key, String &out) {
  int q = path.indexOf('?');
  if (q < 0) return false;
  String needle = String(key) + "=";
  int pos = q + 1;
  while (pos < (int)path.length()) {
    int amp = path.indexOf('&', pos);
    if (amp < 0) amp = path.length();
    if (path.substring(pos, pos + needle.length()) == needle) {
      out = path.substring(pos + needle.length(), amp);
      return true;
    }
    pos = amp + 1;
  }
  return false;
}

bool queryInt(const String &path, const char *key, int &out) {
  String v;
  if (!queryStr(path, key, v)) return false;
  out = v.toInt();
  return true;
}

// minimal %XX decoding for the url parameter (':' and '/' may arrive encoded)
String urlDecode(const String &in) {
  String out;
  for (size_t i = 0; i < in.length(); i++) {
    char c = in[i];
    if (c == '%' && i + 2 < in.length()) {
      out += (char)strtol(in.substring(i + 1, i + 3).c_str(), nullptr, 16);
      i += 2;
    } else {
      out += (c == '+') ? ' ' : c;
    }
  }
  return out;
}

void sendHead(WiFiClient &client, const char *status, const char *ctype, size_t length, const String &extra = "") {
  client.printf("HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %u\r\n%s"
                "Connection: close\r\nCache-Control: no-store\r\n\r\n",
                status, ctype, (unsigned)length, extra.c_str());
}

void sendJson(WiFiClient &client, const String &body, const char *status = "200 OK") {
  sendHead(client, status, "application/json", body.length());
  client.print(body);
}

bool sendAll(WiFiClient &client, const uint8_t *data, size_t len) {
  size_t sent = 0;
  uint32_t lastProgress = millis();
  while (sent < len) {
    size_t n = client.write(data + sent, min(CHUNK, len - sent));
    if (n > 0) {
      sent += n;
      lastProgress = millis();
    } else {
      if (!client.connected() || millis() - lastProgress > 10000) return false;
      delay(1);
    }
  }
  return true;
}

String statusJson() {
  float v = batteryVolts();
  String settings = wanted.fixed
      ? "{\"mode\":\"fixed\",\"exp\":" + String(wanted.exp) + ",\"gain\":" + String(wanted.gain) + "}"
      : "{\"mode\":\"auto\",\"ae\":" + String(wanted.ae) + "}";
  String s = "{";
  s += "\"lane\":" + String(cfg.lane);
  s += ",\"ip\":\"" + WiFi.localIP().toString() + "\"";
  s += ",\"rssi\":" + String(WiFi.RSSI());
  s += ",\"battery_v\":" + (BATTERY_ADC_PIN < 0 ? String("null") : String(v, 2));
  s += ",\"free_kb\":" + String(ESP.getFreeHeap() / 1024);
  s += ",\"psram_free_kb\":" + String(ESP.getFreePsram() / 1024);
  s += ",\"uptime_s\":" + String(millis() / 1000);
  s += ",\"width\":" + String(frameW);
  s += ",\"height\":" + String(frameH);
  s += ",\"format\":\"jpeg\",\"firmware\":\"arduino\"";
  s += ",\"jpeg_quality\":" + String(jpegQuality);
  s += ",\"camera_idle_off\":" + String(CAMERA_IDLE_OFF ? "true" : "false");
  s += ",\"psram_largest_kb\":" + String(heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM) / 1024);
  s += ",\"settings\":" + settings;
  s += ",\"version\":\"" FW_VERSION "\"";
  s += ",\"build\":\"" __DATE__ " " __TIME__ "\"";
  s += ",\"build_kind\":\"" BUILD_KIND "\"";
  s += ",\"hostname\":\"" + cfg.hostname + "\"";
  s += ",\"static_ip\":" + String(cfg.staticIp ? "true" : "false");
  s += "}";
  return s;
}

void handleCapture(WiFiClient &client, const String &path) {
  uint32_t tReq = millis();
  int v, g;
  if (queryInt(path, "exp", v)) {
    wanted = {true, 0, v, queryInt(path, "gain", g) ? g : 0};
  } else if (queryInt(path, "ae", v)) {
    wanted = {false, v, 0, 0};
  }
  if (!cameraOn()) {
    sendJson(client, "{\"error\":\"camera does not start\"}", "503 Service Unavailable");
    return;
  }
  if (applyExposure()) settle(3);
  int q;
  if (queryInt(path, "q", q) && q >= 4 && q <= 63 && q != jpegQuality) {
    jpegQuality = q;
    sensor_t *s = esp_camera_sensor_get();
    s->set_quality(s, jpegQuality);
    settle(2);
  }

  uint32_t t0 = millis();
  camera_fb_t *fb = esp_camera_fb_get();             // drop one: may be from before the request
  if (fb) esp_camera_fb_return(fb);
  fb = nullptr;
  for (int attempt = 0; attempt < 6 && !fb; attempt++) {
    if (attempt == 3 && jpegQuality < 30) {
      // three misses in a row: most likely the JPEG no longer fits in the driver's buffer
      // (sharp, noisy image). Compress a bit more from now on, until restart.
      jpegQuality += 3;
      sensor_t *s = esp_camera_sensor_get();
      s->set_quality(s, jpegQuality);
      Serial.printf("JPEG does not fit: quality now %d (higher number = smaller file)\n", jpegQuality);
      settle(2);
    } else if (attempt == 3) {
      break;
    }
    fb = esp_camera_fb_get();
    if (!fb) {
      Serial.printf("photo failed, attempt %d: no frame from the camera\n", attempt + 1);
    } else if (fb->len < 100 || fb->buf[0] != 0xFF || fb->buf[1] != 0xD8) {   // not a JPEG
      Serial.printf("photo failed, attempt %d: no JPEG (%u bytes, %dx%d, starts with %02X %02X %02X %02X)\n",
                    attempt + 1, (unsigned)fb->len, (int)fb->width, (int)fb->height,
                    fb->len > 0 ? fb->buf[0] : 0, fb->len > 1 ? fb->buf[1] : 0,
                    fb->len > 2 ? fb->buf[2] : 0, fb->len > 3 ? fb->buf[3] : 0);
      esp_camera_fb_return(fb);
      fb = nullptr;
    }
  }
  if (!fb) {
    sendJson(client, "{\"error\":\"photo failed\"}", "503 Service Unavailable");
    return;
  }
  uint32_t t1 = millis();

  // copy, give the frame back and switch the camera off before sending
  size_t len = fb->len;
  int w = fb->width, h = fb->height;
  if (!jpegBuf || len > JPEG_BUF_SIZE) {
    esp_camera_fb_return(fb);
    Serial.printf("photo too large for the copy buffer: %u kB\n", (unsigned)(len / 1024));
    sendJson(client, "{\"error\":\"photo too large\"}", "503 Service Unavailable");
    return;
  }
  uint8_t *jpeg = jpegBuf;
  memcpy(jpeg, fb->buf, len);

  // keep the JPEG well inside the driver's frame buffer (~960 kB at 5 MP): a noisy, sharp
  // image (dark room, high gain) makes large files. Compress more when close to the limit,
  // and less again once there is room, but never better than the configured quality.
  int newQuality = jpegQuality;
  if (len > 780 * 1024 && jpegQuality < 30) newQuality = jpegQuality + 2;
  else if (len < 450 * 1024 && jpegQuality > JPEG_QUALITY) newQuality = jpegQuality - 1;
  esp_camera_fb_return(fb);
  if (newQuality != jpegQuality) {
    jpegQuality = newQuality;                        // used by the next cameraOn()
#if !CAMERA_OFF_WHILE_SENDING
    sensor_t *s = esp_camera_sensor_get();
    s->set_quality(s, jpegQuality);
#endif
    Serial.printf("JPEG %u kB: quality for the next photo %d\n", (unsigned)(len / 1024), jpegQuality);
  }
#if CAMERA_OFF_WHILE_SENDING
  cameraOff();
#endif
  uint32_t t2 = millis();

  String extra = "X-Width: " + String(w) + "\r\nX-Height: " + String(h) +
                 "\r\nX-Format: jpeg\r\nX-Capture-Ms: " + String(t1 - t0) + "\r\n";
  sendHead(client, "200 OK", "image/jpeg", len, extra);
  bool ok = sendAll(client, jpeg, len);
  uint32_t t3 = millis();
  Serial.printf("capture %dx%d (%u kB, q%d)%s | prepare %u ms | photo %u ms | copy %u ms | sent in %u ms\n",
                w, h, (unsigned)(len / 1024), jpegQuality, ok ? "" : " ABORTED",
                (unsigned)(t0 - tReq), (unsigned)(t1 - t0), (unsigned)(t2 - t1), (unsigned)(t3 - t2));
  Serial.printf("memory: heap %u kB free | PSRAM %u kB free, largest block %u kB\n",
                (unsigned)(ESP.getFreeHeap() / 1024), (unsigned)(ESP.getFreePsram() / 1024),
                (unsigned)(heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM) / 1024));
}

// ---- firmware update over wifi ------------------------------------------------
// A new firmware stays 'pending' until it is on the wifi; the bootloader rolls back a
// pending firmware that restarts before that (see markFirmwareGood).
extern "C" bool verifyRollbackLater() { return true; }

void markFirmwareGood() {
  const esp_partition_t *running = esp_ota_get_running_partition();
  esp_ota_img_states_t state;
  if (esp_ota_get_state_partition(running, &state) == ESP_OK && state == ESP_OTA_IMG_PENDING_VERIFY) {
    esp_ota_mark_app_valid_cancel_rollback();
    Serial.println("New firmware works: kept");
  }
}

// /ota and /restart need the token from NVS, if one is set
bool tokenOk(WiFiClient &client, const String &path) {
  String token;
  queryStr(path, "token", token);
  if (cfg.token.length() > 0 && token != cfg.token) {
    sendJson(client, "{\"error\":\"wrong token\"}", "403 Forbidden");
    return false;
  }
  return true;
}

void handleRestart(WiFiClient &client, const String &path) {
  if (!tokenOk(client, path)) return;
  Serial.println("Restart asked over wifi");
  sendJson(client, "{\"ok\":true,\"message\":\"restarting\"}");
  client.flush();
  client.stop();
  cameraOff();
  delay(500);
  ESP.restart();
}

void handleOta(WiFiClient &client, const String &path) {
  String url;
  if (!queryStr(path, "url", url) || url.length() == 0) {
    sendJson(client, "{\"error\":\"use /ota?url=http://host/firmware.bin\"}", "400 Bad Request");
    return;
  }
  url = urlDecode(url);
  if (!tokenOk(client, path)) return;
  cameraOff();                                       // its clock disturbs the wifi; frees PSRAM too
  Serial.printf("Firmware update from %s\n", url.c_str());
  WiFiClient download;
  httpUpdate.rebootOnUpdate(false);                  // answer the caller first, then restart
  t_httpUpdate_return result = httpUpdate.update(download, url);
  if (result == HTTP_UPDATE_OK) {
    Serial.println("Firmware update done, restarting");
    sendJson(client, "{\"ok\":true,\"message\":\"installed, restarting\"}");
    client.flush();
    client.stop();
    delay(500);
    ESP.restart();
  }
  String err = result == HTTP_UPDATE_NO_UPDATES ? String("no update") : httpUpdate.getLastErrorString();
  Serial.printf("Firmware update failed: %s\n", err.c_str());
  err.replace("\"", "'");
  sendJson(client, "{\"error\":\"update failed: " + err + "\"}", "500 Internal Server Error");
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.printf("\n%s\n", FW_ID);
  if (!loadSettings()) {
    // update build on a board that was never flashed over USB with firmware 0.4 or later:
    // it does not know its lane or wifi. Restarting makes the bootloader roll back to the
    // previous firmware (this one is still unconfirmed).
    Serial.println("No lane number and wifi stored on this board: flash it once over USB "
                   "(env esp32s3cam). Restarting in 10 s.");
    delay(10000);
    ESP.restart();
  }
  Serial.printf("Lane %d, wifi %s, host name %s, %s\n", cfg.lane, cfg.ssid.c_str(), cfg.hostname.c_str(),
                cfg.staticIp ? "fixed address" : "DHCP");
  if (!psramFound()) Serial.println("WARNING: no PSRAM found, check platformio.ini");
  jpegBuf = (uint8_t *)ps_malloc(JPEG_BUF_SIZE);     // before the camera takes its buffers
  if (!jpegBuf) Serial.println("WARNING: copy buffer not allocated");
  connectWifi();                                     // first: reachable even if the camera hangs
  if (!cameraOn()) Serial.println("Camera does not work: check the pins in config.h");
#if CAMERA_IDLE_OFF
  cameraOff();                                       // only on for a photo (frame size is known now)
  Serial.println("Camera off between photos (CAMERA_IDLE_OFF)");
#endif
  server.begin();
  markFirmwareGood();                                // on the wifi and serving: keep this firmware
  Serial.printf("Ready: http://%s/status  (%dx%d, JPEG quality %d, firmware %s)\n",
                WiFi.localIP().toString().c_str(), frameW, frameH, jpegQuality, FW_VERSION);
}

// signal strength once a second in the Serial Monitor, with the mean of the last 10 s
void logRssi() {
#if RSSI_LOG
  static uint32_t last = 0;
  static int samples[10];
  static int count = 0, pos = 0;
  if (millis() - last < 1000) return;
  last = millis();
  int r = WiFi.RSSI();
  samples[pos] = r;
  pos = (pos + 1) % 10;
  if (count < 10) count++;
  long sum = 0;
  for (int i = 0; i < count; i++) sum += samples[i];
  Serial.printf("RSSI %d dBm  (average over %d s: %.1f)\n", r, count, sum / (float)count);
#endif
}

void loop() {
  logRssi();
  WiFiClient client = server.available();
  if (!client) {
    if (WiFi.status() != WL_CONNECTED) connectWifi();
    delay(2);
    return;
  }
  client.setNoDelay(true);
  // Wait up to 3 s for the request itself: browsers often open a connection first and send
  // the request later. Stream::setTimeout is in milliseconds in every Arduino-ESP32 version
  // (WiFiClient::setTimeout is seconds in 2.x but milliseconds in 3.x).
  uint32_t waitStart = millis();
  while (client.connected() && !client.available() && millis() - waitStart < 3000) delay(1);
  if (!client.available()) {                         // nothing came: an unused spare connection
    client.stop();
    return;
  }
  client.Stream::setTimeout(2000);
  String line = client.readStringUntil('\n');
  // read and ignore the rest of the headers
  uint32_t start = millis();
  while (client.connected() && millis() - start < 2000) {
    String header = client.readStringUntil('\n');
    if (header.length() <= 1) break;
  }
  int sp1 = line.indexOf(' ');
  int sp2 = line.indexOf(' ', sp1 + 1);
  String path = (sp1 >= 0 && sp2 > sp1) ? line.substring(sp1 + 1, sp2) : "/";

  bool wasCapture = false;
  if (path.startsWith("/capture")) {
    wasCapture = true;
    handleCapture(client, path);
  } else if (path.startsWith("/status")) {
    sendJson(client, statusJson());
  } else if (path.startsWith("/ota")) {
    handleOta(client, path);
  } else if (path.startsWith("/restart")) {
    handleRestart(client, path);
  } else {
    sendJson(client, "{\"error\":\"use /status, /capture, /ota or /restart\"}", "404 Not Found");
  }
  client.flush();
  client.stop();
#if CAMERA_IDLE_OFF
  cameraOff();                                       // stays cool until the next photo
#else
  if (wasCapture) cameraOn();                        // ready (exposure settled) for the next photo
#endif
}
