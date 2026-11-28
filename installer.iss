; Inno Setup Script for BambuSpool Ultimate v7.1 MAX (Multi-Language Windows Installer)

[Setup]
AppId={{9B4E2D1A-7C83-4F2A-A915-B4D88090A1AA}
AppName=BambuSpool Pro
AppVersion=7.1.0
AppPublisher=BambuSpool Hybrid
DefaultDirName={autopf}\BambuSpool
DefaultGroupName=BambuSpool Pro
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=dist
OutputBaseFilename=BambuSpool-Setup
SetupIconFile=assets\bambuspool.ico
UninstallDisplayIcon={app}\BambuSpool.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
CloseApplicationsFilter=*.exe

[Languages]
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Utwórz skrót na &Pulpicie"; GroupDescription: "Dodatkowe ikony:"
Name: "autostart"; Description: "Uruchamiaj w zasobniku systemowym przy &starcie systemu Windows"; GroupDescription: "Automatyzacja:"

[Files]
Source: "dist\BambuSpool\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\BambuSpool Pro"; Filename: "{app}\BambuSpool.exe"; IconFilename: "{app}\_internal\assets\bambuspool.ico"
Name: "{group}\Odinstaluj BambuSpool Pro"; Filename: "{uninstallexe}"
Name: "{autodesktop}\BambuSpool Pro"; Filename: "{app}\BambuSpool.exe"; IconFilename: "{app}\_internal\assets\bambuspool.ico"; Tasks: desktopicon
Name: "{userstartup}\BambuSpool Pro"; Filename: "{app}\BambuSpool.exe"; Parameters: "--minimized"; Tasks: autostart

[Run]
Filename: "{app}\BambuSpool.exe"; Description: "Uruchom aplikację BambuSpool Ultimate 7.1 MAX teraz"; Flags: nowait postinstall skipifsilent
