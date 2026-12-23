#define ODPVersion GetStringFileInfo("..\dist\OpenDronePlanner\OpenDronePlanner.exe", "ProductVersion")
[Setup]
AppId=OpenDronePlanner
AppName=OpenDronePlanner
AppVersion={#ODPVersion}
SetupIconFile=..\build\desktop-resources\OpenDronePlanner.ico
DefaultDirName={localappdata}\Programs\OpenDronePlanner
DefaultGroupName=OpenDronePlanner
PrivilegesRequired=lowest
OutputDir=release
OutputBaseFilename=OpenDronePlanner-Windows-x64-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE
UninstallDisplayIcon={app}\OpenDronePlanner.exe
[Files]
Source: "..\dist\OpenDronePlanner\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\OpenDronePlanner"; Filename: "{app}\OpenDronePlanner.exe"
Name: "{autodesktop}\OpenDronePlanner"; Filename: "{app}\OpenDronePlanner.exe"
[Run]
Filename: "{app}\OpenDronePlanner.exe"; Description: "Launch OpenDronePlanner"; Flags: nowait postinstall skipifsilent
