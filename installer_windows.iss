; ============================================================
; SignPDF — Inno Setup Installer Script
; Creates a Windows installer (.exe) for SignPDF.
;
; Prerequisites:
;   - Inno Setup 6 (https://jrsoftware.org/isinfo.php)
;   - Run build_windows.bat first to create dist_win\SignPDF\
;
; Usage:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer_windows.iss
; ============================================================

#define MyAppName "SignPDF"
#define MyAppVersion "1.1.3"
#define MyAppPublisher "Sorin Hostiuc"
#define MyAppURL "https://github.com/sorinhostiuc/signpdf-desktop"
#define MyAppExeName "SignPDF.exe"

[Setup]
AppId={{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Output installer to dist_win\ (dist\ is the macOS build — do not touch)
OutputDir=dist_win
OutputBaseFilename=SignPDF-Setup-{#MyAppVersion}
; Icon
SetupIconFile=src\assets\icons\SignPDF.ico
UninstallDisplayIcon={app}\SignPDF.exe
; Compression
Compression=lzma2/ultra64
SolidCompression=yes
; UI
WizardStyle=modern
WizardImageFile=compiler:WizModernImage.bmp
WizardSmallImageFile=compiler:WizModernSmallImage.bmp
; Privileges
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
; Architecture
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "associatepdf"; Description: "Associate with .pdf files"; GroupDescription: "File associations:"

[InstallDelete]
; Libraries of the previous version must not mix with the new ones
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; Bundle the entire dist_win\SignPDF\ folder
Source: "dist_win\SignPDF\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Start Menu shortcut
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
; Desktop shortcut (optional) — {autodesktop} adapts to per-user / all-users install
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; PDF file association (optional task)
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "SignPDF.pdf"; ValueData: ""; Flags: uninsdeletevalue; Tasks: associatepdf
Root: HKA; Subkey: "Software\Classes\SignPDF.pdf"; ValueType: string; ValueName: ""; ValueData: "PDF Document"; Flags: uninsdeletekey; Tasks: associatepdf
Root: HKA; Subkey: "Software\Classes\SignPDF.pdf\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#MyAppExeName},0"; Tasks: associatepdf
Root: HKA; Subkey: "Software\Classes\SignPDF.pdf\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: associatepdf

[Run]
; Launch after install
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Clean up config on uninstall (optional — user data in %APPDATA%)
Type: filesandordirs; Name: "{localappdata}\SignPDF"
