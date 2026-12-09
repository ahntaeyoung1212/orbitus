# Run the self-test of a built QuantumChem-TUS.exe and fail on a non-zero exit code.
#
#   powershell -ExecutionPolicy Bypass -File packaging\windows\run_selftest.ps1 `
#       -Exe dist\QuantumChem-TUS\QuantumChem-TUS.exe -OutDir build\selftest
#
# The exe is a windowed (GUI) program: the shell does not wait for it, so it is
# started with Start-Process -PassThru and waited for with a hard limit. The app
# writes OutDir\report.json, OutDir\*.png and OutDir\server.log; this script adds
# OutDir\app.log (a copy of %LOCALAPPDATA%\QuantumChem-TUS\logs\quantumchem-tus.log).
# Exit codes of the app: 0 all steps passed, 1 a step failed, 2 no report in time.
# PowerShell 5.1 compatible; keep this file ASCII-only (5.1 reads BOM-less files as ANSI).
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [Parameter(Mandatory = $true)][string]$OutDir,
    # passed to the app (--self-test-timeout); this script waits 120 s longer, then kills
    [int]$TimeoutSeconds = 900
)
$ErrorActionPreference = 'Stop'

$Exe = (Resolve-Path -LiteralPath $Exe).Path
if (-not (Test-Path -LiteralPath $OutDir)) { New-Item -ItemType Directory -Path $OutDir | Out-Null }
$OutDir = (Resolve-Path -LiteralPath $OutDir).Path

$logFile = Join-Path $env:LOCALAPPDATA 'QuantumChem-TUS\logs\quantumchem-tus.log'
$logStart = 0
if (Test-Path -LiteralPath $logFile) { $logStart = (Get-Item -LiteralPath $logFile).Length }

Write-Host "== self-test: $Exe"
Write-Host "   output:    $OutDir"
Write-Host "   TEMP:      $env:TEMP"
Write-Host "   timeout:   $TimeoutSeconds s (+120 s before the process is killed)"

# Start-Process joins -ArgumentList with spaces and does not quote: quote paths ourselves.
$argLine = '--self-test "{0}" --self-test-timeout {1}' -f $OutDir, $TimeoutSeconds
$t0 = Get-Date
$p = Start-Process -FilePath $Exe -ArgumentList $argLine -PassThru
$null = $p.Handle          # keep the handle, otherwise ExitCode can be empty after exit (PowerShell quirk)

$finished = $p.WaitForExit(($TimeoutSeconds + 120) * 1000)
if (-not $finished) {
    Write-Host "!! the app did not exit in time: killing process tree $($p.Id)"
    & taskkill.exe /PID $p.Id /T /F | Out-Host
    $code = 124
} else {
    $p.WaitForExit()
    $code = $p.ExitCode
}
$elapsed = [int]((Get-Date) - $t0).TotalSeconds
Write-Host "== app exit code: $code after $elapsed s"

# app log (only the part written by this run)
if (Test-Path -LiteralPath $logFile) {
    $bytes = [System.IO.File]::ReadAllBytes($logFile)
    if ($bytes.Length -gt $logStart) {
        $part = New-Object byte[] ($bytes.Length - $logStart)
        [Array]::Copy($bytes, $logStart, $part, 0, $part.Length)
        [System.IO.File]::WriteAllBytes((Join-Path $OutDir 'app.log'), $part)
    }
}

$report = Join-Path $OutDir 'report.json'
if (Test-Path -LiteralPath $report) {
    $r = Get-Content -LiteralPath $report -Raw -Encoding UTF8 | ConvertFrom-Json
    Write-Host ("report: ok = {0}, platform = {1}, frozen = {2}" -f $r.ok, $r.platform, $r.frozen)
    if ($r.steps) {
        foreach ($s in $r.steps) {
            $mark = 'FAIL'
            if ($s.ok) { $mark = 'ok  ' }
            $detail = [string]$s.detail
            if ($detail.Length -gt 300) { $detail = $detail.Substring(0, 300) + '...' }
            Write-Host ("  {0} {1,-22} {2,6} s  {3}" -f $mark, $s.name, $s.seconds, $detail)
        }
    }
    if ($r.errors) { foreach ($e in $r.errors) { Write-Host "  error: $e" } }
} else {
    Write-Host "!! no report.json was written"
}
$serverLog = Join-Path $OutDir 'server.log'
if (Test-Path -LiteralPath $serverLog) {
    Write-Host "== last lines of server.log"
    Get-Content -LiteralPath $serverLog -Encoding UTF8 -Tail 25 | Out-Host
}

if ($code -ne 0) {
    Write-Host "!! self-test failed (exit code $code)"
    exit 1
}
Write-Host "== self-test passed"
exit 0
