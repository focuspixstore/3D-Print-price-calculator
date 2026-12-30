; PrintQuote 3D — Inno Setup 6 Windows Installer Script
; Compile via scripts/build_windows.ps1 or directly with ISCC.exe

#ifndef MyAppName
  #define MyAppName "Print Quote 3D - Price Estimate"
#endif
#ifndef MyAppVersion
  #define MyAppVersion "1.0.1"
#endif
#ifndef MyAppPublisher
  #define MyAppPublisher "FocusPix"
#endif
#ifndef MyAppURL
  #define MyAppURL "https://focuspixstore.github.io/3D-Print-price-calculator/"
#endif
#ifndef MyAppExeName
  #define MyAppExeName "printquote_3d.exe"
#endif
#ifndef SourceBuildDir
  #define SourceBuildDir "..\..\build\windows"
#endif
#ifndef OutputDistDir
  #define OutputDistDir "..\..\dist"
#endif

[Setup]
AppId={{8D4F62C3-9E1B-4A7C-B5D2-3F8E91A04C62}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDistDir}
OutputBaseFilename={#MyAppName}_{#MyAppVersion}_Setup_x64
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceBuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
