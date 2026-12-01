#ifndef MyAppVersion
  #define MyAppVersion "0.3.0"
#endif

[Setup]
AppId={{6F1C85E3-ED10-4C5C-98A7-0E624D728F65}
AppName=Toram Build Studio
AppVersion={#MyAppVersion}
AppVerName=Toram Build Studio {#MyAppVersion}
AppPublisher=Independent fan project
DefaultDirName={autopf}\Toram Build Studio
DefaultGroupName=Toram Build Studio
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist\release
OutputBaseFilename=ToramBuildStudioSetup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\ToramBuildStudio.exe
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Files]
Source: "..\dist\ToramBuildStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Toram Build Studio"; Filename: "{app}\ToramBuildStudio.exe"
Name: "{autodesktop}\Toram Build Studio"; Filename: "{app}\ToramBuildStudio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ToramBuildStudio.exe"; Description: "Launch Toram Build Studio"; Flags: nowait postinstall skipifsilent
