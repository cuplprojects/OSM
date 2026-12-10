; =============================================================================
; Inno Setup Script for OSM Desktop Application (PyInstaller 6 --onedir bundle)
; Copies OSMScanner.exe and the complete _internal runtime tree to {app}
; =============================================================================

#define MyAppName "OSM Desktop Scanner"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "OSM"
#define MyAppExeName "OSMScanner.exe"
#define BuildDistDir "dist\OSMScanner"

#if !FileExists(BuildDistDir + "\" + MyAppExeName)
  #error "Build executable not found: " + BuildDistDir + "\" + MyAppExeName + ". Run PyInstaller OSMScanner.spec first."
#endif
#if !FileExists(BuildDistDir + "\_internal\python310.dll")
  #error "Required runtime DLL missing: " + BuildDistDir + "\_internal\python310.dll"
#endif
#if !FileExists(BuildDistDir + "\_internal\vcruntime140.dll")
  #error "Required VC++ runtime DLL missing: " + BuildDistDir + "\_internal\vcruntime140.dll"
#endif

[Setup]
AppId={{D9C6A3D2-5D4F-4E9C-A7E8-1A4E89B4C201}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName=C:\OSM
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
OutputDir=installer_output
OutputBaseFilename=OSMScannerSetup
SetupIconFile=czur_app\assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/fast
SolidCompression=no
DiskSpanning=yes
DiskSliceSize=2000000000
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Main executable at {app}\OSMScanner.exe
Source: "{#BuildDistDir}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
; Complete _internal directory and all subdirectories (python310.dll, PyQt6, OpenCV, PyTorch, EasyOCR, PyZbar, MySQL DLLs, assets)
Source: "{#BuildDistDir}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
#if FileExists("redist\vc_redist.x64.exe")
Source: "redist\vc_redist.x64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsVCRedist
#endif

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\_internal\czur_app\assets\app_icon.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\_internal\czur_app\assets\app_icon.ico"; Tasks: desktopicon

[Run]
#if FileExists("redist\vc_redist.x64.exe")
Filename: "{tmp}\vc_redist.x64.exe"; Parameters: "/install /passive /norestart"; StatusMsg: "Installing Microsoft Visual C++ 2015-2022 Redistributable (x64)..."; Flags: waituntilterminated; Check: NeedsVCRedist
#endif
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Code]
function HasVCRedistX64(): Boolean;
var
  Installed: Cardinal;
begin
  Result := False;
  if RegQueryDWordValue(HKLM, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Installed', Installed) then
  begin
    Result := (Installed = 1);
  end;
end;

function NeedsVCRedist(): Boolean;
begin
  Result := not HasVCRedistX64();
end;

function InitializeSetup(): Boolean;
begin
  Result := True;
  if not HasVCRedistX64() then
  begin
    #if !FileExists("redist\vc_redist.x64.exe")
    if SuppressibleMsgBox(
      'Microsoft Visual C++ 2015-2022 Redistributable (x64) does not appear to be installed on this PC.' + #13#10 + #13#10 +
      'Bundled VC++ runtime DLLs are included inside _internal, but some Windows/scanner/OCR components may require the official Microsoft VC++ x64 Redistributable (aka.ms/vs/17/release/vc_redist.x64.exe).' + #13#10 + #13#10 +
      'Do you want to continue installation?',
      mbConfirmation, MB_YESNO, IDYES) = IDNO then
    begin
      Result := False;
    end;
    #endif
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  MissingFiles: string;
begin
  if CurStep = ssPostInstall then
  begin
    MissingFiles := '';
    if not FileExists(ExpandConstant('{app}\{#MyAppExeName}')) then
      MissingFiles := MissingFiles + #13#10 + ' - ' + ExpandConstant('{app}\{#MyAppExeName}');
    if not FileExists(ExpandConstant('{app}\_internal\python310.dll')) then
      MissingFiles := MissingFiles + #13#10 + ' - ' + ExpandConstant('{app}\_internal\python310.dll');
    if not FileExists(ExpandConstant('{app}\_internal\vcruntime140.dll')) then
      MissingFiles := MissingFiles + #13#10 + ' - ' + ExpandConstant('{app}\_internal\vcruntime140.dll');

    if MissingFiles <> '' then
    begin
      MsgBox(
        'Installation completed with missing core runtime files:' + MissingFiles + #13#10 + #13#10 +
        'The application cannot start until the complete _internal runtime folder is present.',
        mbError, MB_OK
      );
      Abort;
    end;
  end;
end;
