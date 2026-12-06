# Camera node firmware (Arduino/C)

The **OV5640 makes the JPEG itself**; the ESP32-S3 only passes it on. A JPEG is much smaller than
raw pixels, so:

- higher resolution: QSXGA, 2560×1920 (5 MP)
- faster sending (0.3–0.8 MB instead of 1–3 MB of raw pixels)

The Pi decodes the JPEG and cuts out the card.

## Endpoints

| Address | What |
|---|---|
| `/status` | JSON: lane, IP, signal, battery, memory, image format, `"format": "jpeg"` |
| `/capture?ae=-2` | whole frame as a greyscale JPEG, automatic exposure |
| `/capture?exp=300&gain=0` | the same, fixed exposure |
| `/ota?url=…&token=…` | download new firmware from that URL, install it and restart (used by the server) |

`x/y/w/h/s` are ignored: cropping happens on the Pi.

## Flashing with PlatformIO (VS Code)

1. Install the **PlatformIO IDE** extension in VS Code.
2. Copy `src/config_example.h` to `src/config.h` and fill in wifi, lane number and host name.
3. Open the `esp32_arduino` folder in VS Code (**File → Open Folder**).
4. Connect the board to the **UART/COM** USB-C port and click **→ (Upload)** at the bottom.
   The first time, PlatformIO downloads the toolchain; that takes a few minutes.
5. Click the **plug (Serial Monitor)**: you see the IP address and the timings of every photo.

From the command line: `pio run -t upload`, then `pio device monitor`.

## Two builds: USB and update

The same code is built in two ways (see `platformio.ini`):

| Build | Command | What it does |
|---|---|---|
| `esp32s3cam` (default) | `pio run -t upload` | for flashing over USB. Stores lane number, wifi, host name and token from `config.h` in the board's flash (NVS) |
| `ota` | `pio run -e ota` | the **update file for all lanes**: `.pio/build/ota/firmware.bin`. Ignores lane number and wifi in `config.h` and uses what is stored on the board |

So: flash every new board **once over USB** with its own `LANE` in `config.h`. After that, updates
go over wifi:

1. `pio run -e ota`
2. On the server: **Camera test → Firmware**, upload `firmware.bin` (once, it fits every lane).
3. Per lane: **Update firmware**. The camera downloads the file from the Pi, installs it and restarts.

Safety nets:

- The server refuses the USB build (it would give every camera the lane number from `config.h`).
- A new firmware that does not get on the wifi after the restart is **rolled back** automatically.
  This also happens when the update build lands on a board that was never flashed over USB with
  firmware 0.4.0 or later: it does not know its lane yet.
- With `OTA_TOKEN` in `config.h`, the camera only accepts updates with that token; put the same
  value as `ota_token:` under the camera in `config.yaml` on the server.

### Arduino IDE

Make a folder `dvscam`, put `main.cpp` in it renamed to `dvscam.ino`, plus `config.h`.
Board: **ESP32S3 Dev Module**, PSRAM: **OPI PSRAM**, Flash Size: **16MB**, Partition: **16M Flash (3MB APP)**.

## Settings in config.h

| Setting | Meaning |
|---|---|
| `STATIC_IP` | 1 = fixed address 192.168.0.(100 + `LANE`), so lane 1–6 is .101–.106 (outside the DHCP range of the Pi, .10–.99). 0 = address from DHCP |
| `STATIC_NET` | first three numbers of that address, default `192, 168, 0`; the Pi is .1 |
| `FRAME_SIZE` | `FRAMESIZE_QSXGA` (2560×1920). If that does not work: `FRAMESIZE_QXGA` |
| `JPEG_QUALITY` | 4–63, lower is better. 6–10 is good for small holes. Too low can give "photo failed": then set it a bit higher |
| `CAMERA_OFF_WHILE_SENDING` | 1 = camera off while sending (its clock disturbs the wifi) |
| `CAMERA_IDLE_OFF` | 1 (default) = camera off between photos: cooler, less noise, ~40 mA less; a photo takes ~0.5–1 s longer. 0 = camera stays on |
| `VFLIP` / `HMIRROR` | rotate the image |
| pins | Freenove layout. Only change them if the camera does not start |

## What to check

On the **Camera test** page you see the time and size of every photo. Look at:

- **time** per photo (~1.5–2.5 s)
- **sharpness** of the holes in the crop
- **blocks** around the holes from the JPEG compression (then lower `JPEG_QUALITY`)
