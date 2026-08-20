; Inno Setup script for Kaff - hand-gesture virtual mouse.
;
; Produces installer\Output\KaffSetup.exe: one file the user double-clicks.
; No Python, no pip, no manual dependencies.
;
; Build with:  iscc installer\kaff_setup.iss
; (run tools\build.ps1 to do the whole chain: icon -> PyInstaller -> installer)

#define AppName        "Kaff"
#define AppVersion     "1.0.0"
#define AppPublisher   "Kaff"
#define AppExeName     "Kaff.exe"
#define SourceDir      "..\dist\Kaff"

[Setup]
AppId={{7C4F1E2A-9D3B-4A61-8E77-5A2C0B9F1D48}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=Output
OutputBaseFilename=KaffSetup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExeName}
UninstallDisplayName={#AppName} {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
; Admin installs to Program Files; pass /CURRENTUSER to install per-user
; into %LOCALAPPDATA%\Programs instead, with no elevation prompt.
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline dialog
AppComments=Your hand is the mouse.
AppReadmeFile={app}\README.md

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked
Name: "autostart"; Description: "Run {#AppName} when Windows starts"; GroupDescription: "Startup:"

[Files]
Source: "{#SourceDir}\{#AppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Comment: "Your hand is the mouse."
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
; Per-user autostart, so it needs no elevation and is removed cleanly.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppExeName}"""; \
    Flags: uninsdeletevalue; Tasks: autostart
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: none; ValueName: "{#AppName}"; \
    Flags: deletevalue uninsdeletevalue; Tasks: not autostart

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName} now"; \
    Flags: nowait postinstall skipifsilent

[UninstallRun]
; Stop a running instance before removing its files.
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im {#AppExeName}"; \
    Flags: runhidden; RunOnceId: "StopKaff"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
// Settings and logs live in %APPDATA%\Kaff. Offer to remove them on uninstall,
// but never take them without asking - they hold the user's calibration.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\{#AppName}');
    if DirExists(DataDir) then
      if MsgBox('Also remove your Kaff settings and calibration?' + #13#10 + DataDir,
                mbConfirmation, MB_YESNO) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
