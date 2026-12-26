; Inno Setup : ISCC packaging\installateur.iss
[Setup]
AppId={{7D0B5C0E-3B7C-4E0C-9C53-2A8B6B0F5E11}
AppName=Photos Trought
AppVersion=1.1.0
AppPublisher=Photos Trought
DefaultDirName={autopf}\Photos Trought
DefaultGroupName=Photos Trought
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=PhotosTrought-Installation
SetupIconFile=..\photos_trought\data\icone.ico
UninstallDisplayIcon={app}\PhotosTrought.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\PhotosTrought\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Photos Trought"; Filename: "{app}\PhotosTrought.exe"
Name: "{autodesktop}\Photos Trought"; Filename: "{app}\PhotosTrought.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PhotosTrought.exe"; Description: "{cm:LaunchProgram,Photos Trought}"; Flags: nowait postinstall skipifsilent
