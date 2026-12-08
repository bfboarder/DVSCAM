# Makes windows\build\DVSCAM-Setup-<version>.exe.
# Needs Python 3.12 (64-bit), PlatformIO (for the camera firmware) and Inno Setup 6:
#   winget install JRSoftware.InnoSetup
# Run:  powershell -ExecutionPolicy Bypass -File windows\build.ps1
param([string]$Version = (Get-Date -Format "yyyy.M.d"))
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$build = Join-Path $PSScriptRoot "build"
$python = Join-Path $build "venv\Scripts\python.exe"

function Invoke-Step([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program stopped with error $LASTEXITCODE" }
}

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found. Install it with: winget install JRSoftware.InnoSetup" }

New-Item -ItemType Directory -Force $build | Out-Null
# an own Python environment: only what is in requirements.txt ends up in the program
if (-not (Test-Path $python)) { Invoke-Step "py" @("-3.12", "-m", "venv", (Join-Path $build "venv")) }
Invoke-Step $python @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", (Join-Path $PSScriptRoot "requirements.txt"))

& (Join-Path $PSScriptRoot "build_firmware.ps1")
foreach ($old in "dist", "work", "licenses") {
    $path = Join-Path $build $old
    if (Test-Path $path) { Remove-Item -Recurse -Force $path }
}
Invoke-Step $python @((Join-Path $PSScriptRoot "prepare.py"), $build, $Version)
Invoke-Step $python @("-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--distpath", (Join-Path $build "dist"),
    "--workpath", (Join-Path $build "work"), (Join-Path $PSScriptRoot "dvscam.spec"))
$test = Start-Process (Join-Path $build "dist\DVSCAM\DVSCAM.exe") "--selftest" -Wait -PassThru
if ($test.ExitCode -ne 0) { throw "Self test failed: $(Get-Content "$env:TEMP\dvscam-selftest.txt")" }
Invoke-Step $iscc @("/Qp", "/DAppVersion=$Version", (Join-Path $PSScriptRoot "installer.iss"))
Get-Item (Join-Path $build "DVSCAM-Setup-$Version.exe") | Select-Object Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB, 1) } }
