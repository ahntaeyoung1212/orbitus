# Build QuantumChem-TUS for Windows x64: PyInstaller one-folder app, zip and Inno Setup installer.
#
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 [-SkipInstaller] [-SelfTest]
#
# Run from a checkout on Windows x64 (Windows 10/11). Needs:
#   - Python 3.12 x64 (python.org installer; found with "py -3.12", or -Python C:\path\to\python.exe)
#   - Inno Setup 6.3+ for the installer (https://jrsoftware.org/isinfo.php), unless -SkipInstaller
# Steps: (re)create .venv with Python 3.12, install packaging\requirements-windows.txt and the
# project, run PyInstaller with packaging\quantumchem-tus.spec, optionally run the self-test of the
# frozen app, zip the folder, build the installer, print sizes and SHA-256 (also written to
# dist\SHA256SUMS-Windows-x64.txt).
# Outputs in dist\:
#   QuantumChem-TUS\QuantumChem-TUS.exe            (one-folder build)
#   QuantumChem-TUS-<version>-Windows-x64.zip       (the same folder, zipped)
#   QuantumChem-TUS-<version>-Windows-x64-Setup.exe (installer)
# Other switches: -Python <python.exe> (base interpreter for a new .venv), -SkipInstall (use .venv
# as it is), -InstallOnly (stop after the venv), -SelfTestDir / -SelfTestTimeout.
# PowerShell 5.1 compatible; keep this file ASCII-only.
[CmdletBinding()]
param(
    [switch]$SkipInstaller,
    [switch]$SelfTest,
    [string]$SelfTestDir = '',
    [int]$SelfTestTimeout = 900,
    [string]$Python = '',
    [switch]$SkipInstall,     # reuse .venv as it is (no pip install)
    [switch]$InstallOnly      # only create/refresh .venv (CI runs pytest in it before building)
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Spec = Join-Path $Root 'packaging\quantumchem-tus.spec'
$Req = Join-Path $Root 'packaging\requirements-windows.txt'
$Iss = Join-Path $Root 'packaging\windows\installer.iss'
$Dist = Join-Path $Root 'dist'
$Work = Join-Path $Root 'build\pyinstaller'
$AppDir = Join-Path $Dist 'QuantumChem-TUS'
$Exe = Join-Path $AppDir 'QuantumChem-TUS.exe'
$Venv = Join-Path $Root '.venv'
$VenvPy = Join-Path $Venv 'Scripts\python.exe'

function Fail([string]$msg) {
    Write-Host "error: $msg" -ForegroundColor Red
    exit 1
}

function Invoke-Native {
    # run a native command; stop on a non-zero exit code
    param([string]$File, [string[]]$Arguments)
    Write-Host "> $File $($Arguments -join ' ')"
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { Fail "'$File' exited with code $LASTEXITCODE" }
}

function Test-Python312x64([string[]]$cmd) {
    # $cmd: executable followed by its fixed arguments (e.g. 'py','-3.12')
    try {
        $exeName = $cmd[0]
        $pre = @()
        if ($cmd.Count -gt 1) { $pre = $cmd[1..($cmd.Count - 1)] }
        $out = & $exeName @pre -c "import sys, struct, platform; print('%d.%d %d %s' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P') * 8, platform.machine()))" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $out) { return $false }
        return ([string]$out).Trim() -match '^3\.12 64 (AMD64|x86_64)$'
    } catch {
        return $false
    }
}

# ------------------------------------------------------------------ checks
$arch = $env:PROCESSOR_ARCHITECTURE
if ($env:PROCESSOR_ARCHITEW6432) { $arch = $env:PROCESSOR_ARCHITEW6432 }
if ($arch -ne 'AMD64') { Fail "this build needs Windows x64 (PROCESSOR_ARCHITECTURE = $arch)" }

$version = $null
$init = Get-Content -LiteralPath (Join-Path $Root 'src\quantumchem_tus\__init__.py') -Raw
if ($init -match '(?m)^__version__\s*=\s*["'']([^"'']+)["'']') { $version = $Matches[1] }
if (-not $version) { Fail '__version__ not found in src\quantumchem_tus\__init__.py' }
$numeric = (([regex]::Matches($version, '\d+') | Select-Object -First 4 | ForEach-Object { $_.Value }) -join '.')
Write-Host "== QuantumChem-TUS $version (Windows x64)"

# ------------------------------------------------------------------ venv
if (-not $SkipInstall) {
    $venvOk = (Test-Path -LiteralPath $VenvPy) -and (Test-Python312x64 @($VenvPy))
    if (-not $venvOk) {
        $base = $null
        if ($Python) {
            if (Test-Python312x64 @($Python)) { $base = @($Python) }
            else { Fail "-Python $Python is not a 64-bit Python 3.12" }
        } elseif ((Get-Command py -ErrorAction SilentlyContinue) -and (Test-Python312x64 @('py', '-3.12'))) {
            $base = @('py', '-3.12')
        } elseif ((Get-Command python -ErrorAction SilentlyContinue) -and (Test-Python312x64 @('python'))) {
            $base = @('python')
        } else {
            Fail ("Python 3.12 (64-bit) not found. Install it from https://www.python.org/downloads/windows/ " +
                  "(Windows installer 64-bit, with the 'py' launcher) or pass -Python C:\path\to\python.exe")
        }
        if (Test-Path -LiteralPath $Venv) {
            Write-Host "== removing $Venv (not a 64-bit Python 3.12 venv)"
            Remove-Item -LiteralPath $Venv -Recurse -Force
        }
        Write-Host "== creating $Venv with $($base -join ' ')"
        $pre = @()
        if ($base.Count -gt 1) { $pre = $base[1..($base.Count - 1)] }
        Invoke-Native $base[0] ($pre + @('-m', 'venv', $Venv))
    }
    Invoke-Native $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '--upgrade', 'pip')
    Invoke-Native $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check',
                            '--only-binary', ':all:', '--no-binary', 'geometric,proxy-tools', '-r', $Req)
    Invoke-Native $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-deps', '-e', $Root)
} elseif (-not (Test-Path -LiteralPath $VenvPy)) {
    Fail "-SkipInstall given but $VenvPy does not exist"
}
Invoke-Native $VenvPy @('-c', "import pyscf, webview, clr, PyInstaller; print('pyscf', pyscf.__version__, '/ pywebview', webview.__version__ if hasattr(webview, '__version__') else '?')")
Invoke-Native $VenvPy @('-m', 'quantumchem_tus', '--help')
if ($InstallOnly) { Write-Host "== .venv ready: $VenvPy"; exit 0 }

# ------------------------------------------------------------------ PyInstaller
$t0 = Get-Date
Invoke-Native $VenvPy @('-m', 'PyInstaller', '--noconfirm', '--clean', '--workpath', $Work, '--distpath', $Dist, $Spec)
$secs = [int]((Get-Date) - $t0).TotalSeconds
if (-not (Test-Path -LiteralPath $Exe)) { Fail "PyInstaller finished but $Exe is missing" }
$appBytes = (Get-ChildItem -LiteralPath $AppDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
Write-Host ("== built {0} in {1} s ({2:N0} MB)" -f $Exe, $secs, ($appBytes / 1MB))
foreach ($must in @('_internal\pyscf\lib\libcint.dll', '_internal\pyscf\lib\libxc.dll', '_internal\pyscf\lib\libgomp-1.dll',
                    '_internal\webview\lib\Microsoft.Web.WebView2.Core.dll',
                    '_internal\webview\lib\runtimes\win-x64\native\WebView2Loader.dll',
                    '_internal\pythonnet\runtime\Python.Runtime.dll',
                    '_internal\quantumchem_tus\web\index.html', '_internal\pyscf\gto\basis\bse_meta.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $AppDir $must))) {
        Write-Host "warning: expected file missing from the build: $must" -ForegroundColor Yellow
    }
}

# ------------------------------------------------------------------ self-test (optional)
if ($SelfTest) {
    if (-not $SelfTestDir) { $SelfTestDir = Join-Path $Root 'build\selftest-windows' }
    & (Join-Path $Root 'packaging\windows\run_selftest.ps1') -Exe $Exe -OutDir $SelfTestDir -TimeoutSeconds $SelfTestTimeout
    if ($LASTEXITCODE -ne 0) { Fail "self-test of the frozen app failed (see $SelfTestDir)" }
}

# ------------------------------------------------------------------ zip
$zip = Join-Path $Dist ("QuantumChem-TUS-{0}-Windows-x64.zip" -f $version)
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Add-Type -AssemblyName System.IO.Compression.FileSystem
Write-Host "== zipping $AppDir"
[System.IO.Compression.ZipFile]::CreateFromDirectory($AppDir, $zip, [System.IO.Compression.CompressionLevel]::Optimal, $true)
$outputs = @($zip)

# ------------------------------------------------------------------ installer
if (-not $SkipInstaller) {
    $iscc = $null
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $iscc = $cmd.Path }
    if (-not $iscc) {
        $candidates = @()
        if (${env:ProgramFiles(x86)}) { $candidates += (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe') }
        if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe') }
        if ($env:LOCALAPPDATA) { $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe') }
        foreach ($c in $candidates) { if (Test-Path -LiteralPath $c) { $iscc = $c; break } }
    }
    if (-not $iscc) {
        Fail ("Inno Setup 6 (ISCC.exe) not found. Install it from https://jrsoftware.org/isdl.php " +
              "(or 'winget install JRSoftware.InnoSetup'), or run with -SkipInstaller to build only the zip.")
    }
    Invoke-Native $iscc @('/Q', "/DAppVersion=$version", "/DAppVersionNumeric=$numeric",
                          "/DAppSourceDir=$AppDir", "/DOutputDir=$Dist", $Iss)
    $setup = Join-Path $Dist ("QuantumChem-TUS-{0}-Windows-x64-Setup.exe" -f $version)
    if (-not (Test-Path -LiteralPath $setup)) { Fail "ISCC finished but $setup is missing" }
    $outputs = @($setup) + $outputs
}

# ------------------------------------------------------------------ sizes and SHA-256
$sums = Join-Path $Dist 'SHA256SUMS-Windows-x64.txt'
$lines = @()
Write-Host ''
Write-Host '== outputs'
foreach ($f in $outputs) {
    $item = Get-Item -LiteralPath $f
    $hash = (Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.ToLower()
    Write-Host ("{0}  {1,8:N1} MB  sha256 {2}" -f $item.Name, ($item.Length / 1MB), $hash)
    $lines += ("{0}  {1}" -f $hash, $item.Name)
}
[System.IO.File]::WriteAllLines($sums, [string[]]$lines)
Write-Host "== SHA-256 written to $sums"
exit 0
