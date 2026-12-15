; Inno Setup Script for SpoolPilot — Focused Bambu Lab Command Center (PL + EN)
#ifndef AppVersion
  #define AppVersion "10.0.1"
#endif
#ifndef OutputBaseFilename
  #define OutputBaseFilename "SpoolPilot_Setup_v" + AppVersion
#endif

[Setup]
AppId={{9B4E2D1A-7C83-4F2A-A915-B4D88090A1AA}
AppName=SpoolPilot
AppVersion={#AppVersion}
AppPublisher=SpoolPilot Open-Source
DefaultDirName={localappdata}\Programs\SpoolPilot
UsePreviousAppDir=no
DefaultGroupName=SpoolPilot
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=dist
OutputBaseFilename={#OutputBaseFilename}
SetupIconFile=assets\bambuspool.ico
UninstallDisplayIcon={app}\SpoolPilot.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
CloseApplicationsFilter=*.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"

[CustomMessages]
english.CreateDesktopIcon=Create a &desktop shortcut
polish.CreateDesktopIcon=Utwórz skrót na &Pulpicie
english.AdditionalIcons=Additional shortcuts:
polish.AdditionalIcons=Dodatkowe ikony:
english.StartInTray=Start minimized in system tray on &Windows startup
polish.StartInTray=Uruchamiaj w zasobniku systemowym przy &starcie systemu Windows
english.AutomationGroup=Automation:
polish.AutomationGroup=Automatyzacja:
english.LaunchNow=Launch SpoolPilot v{#AppVersion} now
polish.LaunchNow=Uruchom aplikację SpoolPilot v{#AppVersion} teraz
english.UninstallApp=Uninstall SpoolPilot
polish.UninstallApp=Odinstaluj SpoolPilot

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "{cm:StartInTray}"; GroupDescription: "{cm:AutomationGroup}"

[Files]
Source: "dist\SpoolPilot\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SpoolPilot"; Filename: "{app}\SpoolPilot.exe"; IconFilename: "{app}\_internal\assets\bambuspool.ico"
Name: "{group}\{cm:UninstallApp}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SpoolPilot"; Filename: "{app}\SpoolPilot.exe"; IconFilename: "{app}\_internal\assets\bambuspool.ico"; Tasks: desktopicon

[InstallDelete]
; Clean up legacy Startup folder shortcuts so Windows never launches duplicate SpoolPilot / BambuSpool instances
Type: files; Name: "{userstartup}\SpoolPilot.lnk"
Type: files; Name: "{userstartup}\BambuSpool.lnk"

[Registry]
; Unified Windows autostart (matches desktop_app.py & Settings toggle — single mechanism, zero duplicate launches)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SpoolPilot"; ValueData: """{app}\SpoolPilot.exe"" --minimized"; Tasks: autostart; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "BambuSpool"; Flags: deletevalue dontcreatekey

[Run]
Filename: "{app}\SpoolPilot.exe"; Description: "{cm:LaunchNow}"; Flags: nowait postinstall skipifsilent
; In-app updates run the installer with /SILENT: start the new version automatically afterwards
; (the entry above is skipped in silent mode, so the app used to just disappear after an update).
Filename: "{app}\SpoolPilot.exe"; Flags: nowait; Check: WizardSilent

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  // Cleanly stop any running SpoolPilot.exe, legacy BambuSpool.exe, or background run_server.py before replacing binaries (100% preserves user DB!)
  // NO "/T" (kill process tree): an in-app update starts this installer as a CHILD of SpoolPilot.exe, so killing
  // the tree killed the installer itself halfway — the app vanished and the update was never installed.
  Exec('taskkill.exe', '/F /IM SpoolPilot.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('taskkill.exe', '/F /IM BambuSpool.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process -Filter ''Name = ''''python.exe'''' OR Name = ''''pythonw.exe'''''' | Where-Object { $_.CommandLine -match ''run_server\.py|desktop_app\.py'' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(400);
  Result := '';
end;
