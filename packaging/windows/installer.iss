; Inno Setup 6 script for OrbiTUS (Windows x64, per-user, no administrator rights).
;
; Built by packaging\build_windows.ps1, which calls:
;   ISCC.exe /DAppVersion=0.2.3 /DAppSourceDir=<repo>\dist\OrbiTUS /DOutputDir=<repo>\dist packaging\windows\installer.iss
; Output: OrbiTUS-<version>-Windows-x64-Setup.exe
;
; Silent install (CI): OrbiTUS-...-Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /CURRENTUSER /NORESTART
; This file is UTF-8 with BOM (needed for the Japanese messages). Needs Inno Setup 6.3 or later
; (x64compatible architecture identifier).
;
; Up to 0.2.0 the app was called QuantumChem-TUS (AppId {A612B0AB-...}). OrbiTUS has its own
; AppId; PrepareToInstall (see [Code]) silently runs the uninstaller of an installed
; QuantumChem-TUS first, so that installing OrbiTUS replaces it. The results folder
; %USERPROFILE%\QuantumChem-TUS is user data and is never touched.

#if VER < EncodeVer(6, 3, 0)
  #error Inno Setup 6.3 or later is required
#endif

#ifndef AppVersion
  #error Pass the version: ISCC /DAppVersion=0.2.3 ...
#endif
; numeric x.y.z(.w) for the version resource of the installer (AppVersion may carry a suffix)
#ifndef AppVersionNumeric
  #define AppVersionNumeric AppVersion
#endif
#ifndef AppSourceDir
  #define AppSourceDir "..\..\dist\OrbiTUS"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

#define AppName "OrbiTUS"
#define AppExe "OrbiTUS.exe"
#define AppPublisher "Mochizuki Laboratory, Tokyo University of Science"
#define WebView2Guid "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
#define WebView2Url "https://developer.microsoft.com/microsoft-edge/webview2/"
; the same product up to 0.2.0, under its old name and AppId
#define OldAppName "QuantumChem-TUS"
#define OldAppId "{A612B0AB-CBAA-4A39-A9D7-974F8B8010F4}"

[Setup]
; Fixed for all versions from OrbiTUS 0.2.1 on: never change it, or upgrades install side by
; side. (QuantumChem-TUS up to 0.2.0 used {#OldAppId}; see RemoveOldVersion below.)
AppId={{C9065E54-396C-4F04-8668-83253B420D27}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppCopyright=MIT License, {#AppPublisher}
VersionInfoVersion={#AppVersionNumeric}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} Setup
; per-user install: no UAC prompt, files under %LOCALAPPDATA%\Programs
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
UsePreviousAppDir=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Windows 10 1809 or later (WebView2 and .NET Framework 4.7.2 for pythonnet)
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename={#AppName}-{#AppVersion}-Windows-x64-Setup
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName} {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
ShowLanguageDialog=auto
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
japanese.WebView2Missing=OrbiTUS の画面を表示するには「Microsoft Edge WebView2 ランタイム」が必要ですが，このパソコンには見つかりませんでした．%n%nMicrosoft のサイト（%1）から「Evergreen ブートストラップ」をダウンロードしてインストールしてから，OrbiTUS を起動してください．%n%nいまダウンロードのページを開きますか？
english.WebView2Missing=OrbiTUS needs the Microsoft Edge WebView2 Runtime, which was not found on this PC.%n%nPlease download and install the "Evergreen Bootstrapper" from Microsoft (%1), then start OrbiTUS.%n%nOpen the download page now?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; an update must not keep libraries of the previous version
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#AppSourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; the WebView2 cache of the app (results in %USERPROFILE%\OrbiTUS and the logs stay)
Type: filesandordirs; Name: "{localappdata}\{#AppName}\WebView2"
; the settings (orbitus/settings.py: the chosen results folder) and a temporary file of an
; interrupted save. Only these files: the results folder itself, wherever it is, is never
; touched. [UninstallDelete] runs only on uninstall, so an upgrade install keeps the settings.
Type: files; Name: "{localappdata}\{#AppName}\settings.json"
Type: files; Name: "{localappdata}\{#AppName}\.settings-*.tmp"

[Code]
// Microsoft's documented check: the "pv" value of the Evergreen runtime's client key,
// per machine (32-bit registry view on 64-bit Windows) or per user; empty or 0.0.0.0
// means not installed.
// https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution#detect-if-a-webview2-runtime-is-already-installed
function HasVersion(RootKey: Integer; SubKey: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(RootKey, SubKey, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0');
end;

function WebView2Installed(): Boolean;
begin
  Result := HasVersion(HKLM32, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{#WebView2Guid}')
         or HasVersion(HKLM64, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{#WebView2Guid}')
         or HasVersion(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{#WebView2Guid}');
end;

// ---- replace an installed QuantumChem-TUS (the same app up to 0.2.0) -------------------
// It was installed per user (PrivilegesRequired=lowest), so its uninstall entry is in HKCU;
// HKLM is only a fallback. Nothing here may fail the installation: problems are logged
// (Setup log, /LOG=...) and the installation goes on.
const
  OldUninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#OldAppId}_is1';
  OldUninstallWaitSeconds = 60;

function FindOldUninstallKey(var RootKey: Integer): Boolean;
begin
  Result := True;
  RootKey := HKCU;
  if RegKeyExists(RootKey, OldUninstallKey) then Exit;
  RootKey := HKLM64;
  if RegKeyExists(RootKey, OldUninstallKey) then Exit;
  RootKey := HKLM32;
  if RegKeyExists(RootKey, OldUninstallKey) then Exit;
  Result := False;
end;

// Cache and logs of the old version only: %LOCALAPPDATA%\QuantumChem-TUS\{WebView2,logs}.
// The results folder (%USERPROFILE%\QuantumChem-TUS) is user data and is never touched.
procedure RemoveOldCacheFolder();
var
  Dir: String;
begin
  Dir := ExpandConstant('{localappdata}\{#OldAppName}');
  if DirExists(Dir + '\WebView2') then
    if not DelTree(Dir + '\WebView2', True, True, True) then
      Log('{#OldAppName}: could not remove ' + Dir + '\WebView2');
  if DirExists(Dir + '\logs') then
    if not DelTree(Dir + '\logs', True, True, True) then
      Log('{#OldAppName}: could not remove ' + Dir + '\logs');
  if DirExists(Dir) then
  begin
    if RemoveDir(Dir) then
      Log('{#OldAppName}: removed ' + Dir)
    else
      Log('{#OldAppName}: kept ' + Dir + ' (not empty)');
  end;
end;

procedure RemoveOldVersion();
var
  RootKey, ResultCode, I: Integer;
  UninstallExe, OldDir: String;
begin
  if not FindOldUninstallKey(RootKey) then
  begin
    Log('{#OldAppName}: not installed');
    Exit;
  end;
  Log('{#OldAppName}: installed; running its uninstaller before installing {#AppName}');
  if not RegQueryStringValue(RootKey, OldUninstallKey, 'UninstallString', UninstallExe) then
    UninstallExe := '';
  UninstallExe := RemoveQuotes(UninstallExe);
  if (UninstallExe = '') or (not FileExists(UninstallExe)) then
    Log('{#OldAppName}: uninstaller not found (' + UninstallExe + '); old version left in place')
  else
  begin
    if Exec(UninstallExe, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE,
            ewWaitUntilTerminated, ResultCode) then
      Log(Format('{#OldAppName}: uninstaller exit code %d', [ResultCode]))
    else
      Log('{#OldAppName}: uninstaller could not be started: ' + SysErrorMessage(ResultCode));
    // The uninstaller re-launches a copy of itself from %TEMP%; the process we waited for may
    // end before the removal is complete, so wait for the entry and unins000.exe to go.
    for I := 1 to OldUninstallWaitSeconds do
    begin
      if (not RegKeyExists(RootKey, OldUninstallKey)) and (not FileExists(UninstallExe)) then
        Break;
      Sleep(1000);
    end;
  end;
  if RegKeyExists(RootKey, OldUninstallKey) then
    Log('{#OldAppName}: still registered after the uninstaller; continuing')
  else
  begin
    Log('{#OldAppName}: removed');
    // leftovers in the default program folder only (the app writes no user data there)
    OldDir := ExpandConstant('{localappdata}\Programs\{#OldAppName}');
    if DirExists(OldDir) then
    begin
      if DelTree(OldDir, True, True, True) then
        Log('{#OldAppName}: removed leftover ' + OldDir)
      else
        Log('{#OldAppName}: could not remove leftover ' + OldDir);
    end;
  end;
  RemoveOldCacheFolder();
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  try
    RemoveOldVersion();
  except
    Log('{#OldAppName}: removal failed: ' + GetExceptionMessage);
  end;
  Result := '';  // never stop the installation because of the old version
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ErrorCode: Integer;
begin
  if (CurStep = ssPostInstall) and (not WebView2Installed()) then
  begin
    Log('WebView2 runtime not found');
    if SuppressibleMsgBox(FmtMessage(CustomMessage('WebView2Missing'), ['{#WebView2Url}']),
                          mbInformation, MB_YESNO, IDNO) = IDYES then
      ShellExecAsOriginalUser('open', '{#WebView2Url}', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
  end;
end;
