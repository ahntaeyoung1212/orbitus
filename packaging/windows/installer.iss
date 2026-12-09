; Inno Setup 6 script for QuantumChem-TUS (Windows x64, per-user, no administrator rights).
;
; Built by packaging\build_windows.ps1, which calls:
;   ISCC.exe /DAppVersion=0.2.0 /DAppSourceDir=<repo>\dist\QuantumChem-TUS /DOutputDir=<repo>\dist packaging\windows\installer.iss
; Output: QuantumChem-TUS-<version>-Windows-x64-Setup.exe
;
; Silent install (CI): QuantumChem-TUS-...-Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /CURRENTUSER /NORESTART
; This file is UTF-8 with BOM (needed for the Japanese messages). Needs Inno Setup 6.3 or later
; (x64compatible architecture identifier).

#if VER < EncodeVer(6, 3, 0)
  #error Inno Setup 6.3 or later is required
#endif

#ifndef AppVersion
  #error Pass the version: ISCC /DAppVersion=0.2.0 ...
#endif
; numeric x.y.z(.w) for the version resource of the installer (AppVersion may carry a suffix)
#ifndef AppVersionNumeric
  #define AppVersionNumeric AppVersion
#endif
#ifndef AppSourceDir
  #define AppSourceDir "..\..\dist\QuantumChem-TUS"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

#define AppName "QuantumChem-TUS"
#define AppExe "QuantumChem-TUS.exe"
#define AppPublisher "Mochizuki Laboratory, Tokyo University of Science"
#define WebView2Guid "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
#define WebView2Url "https://developer.microsoft.com/microsoft-edge/webview2/"

[Setup]
; Fixed for all versions: never change it, or upgrades install side by side.
AppId={{A612B0AB-CBAA-4A39-A9D7-974F8B8010F4}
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
japanese.WebView2Missing=QuantumChem-TUS の画面を表示するには「Microsoft Edge WebView2 ランタイム」が必要ですが，このパソコンには見つかりませんでした．%n%nMicrosoft のサイト（%1）から「Evergreen ブートストラップ」をダウンロードしてインストールしてから，QuantumChem-TUS を起動してください．%n%nいまダウンロードのページを開きますか？
english.WebView2Missing=QuantumChem-TUS needs the Microsoft Edge WebView2 Runtime, which was not found on this PC.%n%nPlease download and install the "Evergreen Bootstrapper" from Microsoft (%1), then start QuantumChem-TUS.%n%nOpen the download page now?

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
; the WebView2 cache of the app (results in %USERPROFILE%\QuantumChem-TUS and the logs stay)
Type: filesandordirs; Name: "{localappdata}\{#AppName}\WebView2"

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
