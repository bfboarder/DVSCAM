; Inno Setup: packs windows\build\dist\DVSCAM into one Setup file. Run by build.ps1.
#ifndef AppVersion
  #define AppVersion "0"
#endif
#define Exe "DVSCAM.exe"

[Setup]
; never change the AppId: it lets a newer version replace the older one
AppId={{6E0A3C55-0C1B-4E0B-9E0D-6D1B6F2B7C1A}
AppName=DVS CAM
AppVersion={#AppVersion}
AppPublisher=DVSCAM contributors
AppPublisherURL=https://github.com/bfboarder/DVSCAM
DefaultDirName={autopf}\DVSCAM
DisableProgramGroupPage=yes
DisableDirPage=auto
LicenseFile=..\LICENSE
InfoAfterFile=after_install.txt
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; administrator: for the firewall. /CURRENTUSER installs without it (phones may then be blocked).
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline
OutputDir=build
OutputBaseFilename=DVSCAM-Setup-{#AppVersion}
SetupIconFile=build\dvscam.ico
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName=DVS CAM
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
; an update does not switch 'Start with Windows' on again after it was switched off at the icon
UsePreviousTasks=no

[Tasks]
Name: desktopicon; Description: "Shortcut on the desktop"
Name: autostart; Description: "Start DVS CAM with Windows (for a PC that stays at the range). You can change this later at the icon next to the clock."; Flags: unchecked

[InstallDelete]
; files of the previous version; settings and photos are not here
Type: filesandordirs; Name: "{app}\_internal"

[Dirs]
; settings, photos and database: every user of this PC can use them; stays after uninstalling
Name: "{commonappdata}\DVSCAM"; Permissions: users-modify; Flags: uninsneveruninstall

[Files]
Source: "build\dist\DVSCAM\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\DVS CAM"; Filename: "{app}\{#Exe}"
Name: "{autodesktop}\DVS CAM"; Filename: "{app}\{#Exe}"; Tasks: desktopicon

[Run]
; phones and tablets on the same network may open the site. Also on 'public' networks: Windows calls the
; camera network that, because it has no internet.
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""DVS CAM"""; Flags: runhidden; Check: IsAdminInstallMode
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""DVS CAM"" dir=in action=allow protocol=TCP program=""{app}\{#Exe}"" remoteip=localsubnet profile=any"; StatusMsg: "Firewall..."; Flags: runhidden; Check: IsAdminInstallMode
Filename: "{app}\{#Exe}"; Parameters: "--autostart on"; Flags: runasoriginaluser; Tasks: autostart
Filename: "{app}\{#Exe}"; Description: "Start DVS CAM now"; Flags: postinstall nowait runasoriginaluser skipifsilent

[UninstallRun]
Filename: "{app}\{#Exe}"; Parameters: "--autostart off"; RunOnceId: "autostart"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""DVS CAM"""; Flags: runhidden; RunOnceId: "firewall"; Check: IsAdminInstallMode

[Code]
// stop the running program before its files are replaced or removed (the database can handle that)
procedure StopProgram;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#Exe}', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if Code = 0 then Sleep(1000);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopProgram;
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then StopProgram;
end;
