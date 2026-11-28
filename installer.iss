; Inno Setup Script for SpoolPilot v8.1.0 — Universal 3D Printer & Filament Command Center (English Default + Multi-Language)

[Setup]
AppId={{9B4E2D1A-7C83-4F2A-A915-B4D88090A1AA}
AppName=SpoolPilot
AppVersion=8.1.0
AppPublisher=SpoolPilot Open-Source
DefaultDirName={autopf}\SpoolPilot
DefaultGroupName=SpoolPilot
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=dist
OutputBaseFilename=SpoolPilot_Setup_v8.1.0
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
english.LaunchNow=Launch SpoolPilot v8.1.0 now
polish.LaunchNow=Uruchom aplikację SpoolPilot v8.1.0 teraz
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
Name: "{userstartup}\SpoolPilot"; Filename: "{app}\SpoolPilot.exe"; Parameters: "--minimized"; Tasks: autostart

[Run]
Filename: "{app}\SpoolPilot.exe"; Description: "{cm:LaunchNow}"; Flags: nowait postinstall skipifsilent
