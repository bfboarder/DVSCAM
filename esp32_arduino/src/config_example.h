// Copy this file to config.h (in the same folder) and fill it in.
// config.h is in .gitignore, so your wifi password never ends up on GitHub.
#pragma once

#define WIFI_SSID      "DVSCAM"        // the access point on the Pi
#define WIFI_PASSWORD  "change-me"

#define LANE           2               // lane number
#define HOSTNAME       "dvscam2"
#define STATIC_IP      1               // 1 = fixed address 192.168.0.(100 + LANE); 0 = DHCP (e.g. at home)
#define STATIC_NET     192, 168, 0     // first three numbers of that address; the Pi is .1

// Image. The OV5640 makes the JPEG itself; the ESP only passes it on.
// FRAMESIZE_QSXGA = 2560x1920 (5 MP). If that fails, try FRAMESIZE_QXGA (2048x1536).
#define FRAME_SIZE     FRAMESIZE_QSXGA
#define JPEG_QUALITY   10              // 4-63, lower = better and larger. On "photo failed": set it higher.
#define XCLK_MHZ       20
#define CAMERA_OFF_WHILE_SENDING 1     // 1 = camera off while sending (its clock disturbs the wifi)
#define CAMERA_IDLE_OFF 1              // 1 = camera off between photos: cooler, less noise, ~40 mA less;
                                       //     a photo takes ~0.5-1 s longer (0 = camera stays on)
#define VFLIP          true            // both true = rotated 180 degrees
#define HMIRROR        false
#define DEFAULT_AE     -2              // automatic exposure at startup (-2 = darkest)
#define RSSI_LOG       1               // 1 = signal strength every second in the Serial Monitor (0 = off)
#define OTA_TOKEN      "change-me-too" // password for firmware updates over wifi (/ota); "" = none

// Battery voltage (optional). -1 = no measurement.
#define BATTERY_ADC_PIN  -1
#define BATTERY_DIVIDER  5.55f

// Camera pins of the ESP32-S3 CAM (Freenove layout, also the Otronic N16R8 and diymore N16R8).
// Only change these if your board has a different layout.
#define PIN_PWDN   -1
#define PIN_RESET  -1
#define PIN_XCLK   15
#define PIN_SIOD    4
#define PIN_SIOC    5
#define PIN_Y9     16
#define PIN_Y8     17
#define PIN_Y7     18
#define PIN_Y6     12
#define PIN_Y5     10
#define PIN_Y4      8
#define PIN_Y3      9
#define PIN_Y2     11
#define PIN_VSYNC   6
#define PIN_HREF    7
#define PIN_PCLK   13
