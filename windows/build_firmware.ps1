# Makes the camera firmware that goes into the Windows program: windows\build\firmware.
# One file for every camera: lane number and wifi are added when a board is flashed (server/flasher.py).
# Built in a copy of esp32_arduino with config_example.h, so your own config.h (wifi password!) is never in it.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$build = Join-Path $PSScriptRoot "build"
$work = Join-Path $build "firmware_src"
$out = Join-Path $build "firmware"

$pio = @("$env:USERPROFILE\.platformio\penv\Scripts\pio.exe", (Get-Command pio -ErrorAction SilentlyContinue).Source) |
    Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $pio) { throw "PlatformIO not found: install the PlatformIO extension in VS Code, or: pip install platformio" }

New-Item -ItemType Directory -Force (Join-Path $work "src"), $out | Out-Null
Copy-Item (Join-Path $root "esp32_arduino\platformio.ini") $work -Force
Copy-Item (Join-Path $root "esp32_arduino\src\main.cpp") (Join-Path $work "src") -Force
Copy-Item (Join-Path $root "esp32_arduino\src\config_example.h") (Join-Path $work "src\config.h") -Force
# the framework puts the folder it is in into the firmware; without your Windows user name
$core = "$env:USERPROFILE\.platformio"
$env:PLATFORMIO_BUILD_FLAGS = "-fmacro-prefix-map=" + $core.Replace('\', '\\') + "=pio"
& $pio run -d $work -e ota --silent
if ($LASTEXITCODE -ne 0) { throw "Building the firmware failed" }

$bin = Join-Path $work ".pio\build\ota"
Copy-Item (Join-Path $bin "bootloader.bin"), (Join-Path $bin "partitions.bin"), (Join-Path $bin "firmware.bin") $out -Force
Copy-Item "$env:USERPROFILE\.platformio\packages\framework-arduinoespressif32\tools\partitions\boot_app0.bin" $out -Force
# the same files for the Pi (deploy/install_flasher.sh): put this zip in the release
Compress-Archive -Path (Join-Path $out "*.bin") -DestinationPath (Join-Path $build "dvscam-camera-firmware.zip") -Force
