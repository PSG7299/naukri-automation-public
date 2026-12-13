# Local run of update_naukri.py on this PC, in a visible Chrome window.
# Uses the bot's own Chrome profile (%LOCALAPPDATA%\naukri-bot\naukri-profile),
# so the Naukri login is remembered: the first time, type the OTP in the
# Chrome window if Naukri asks; later runs (and the "PC fallback" workflow)
# reuse that login. Credentials are prompted, kept only in this process's
# environment, and never written to disk.
#   .\run_local.ps1            refresh the headline
#   .\run_local.ps1 -Diagnose  find the headline and open/close its editor, save nothing
param([switch]$Diagnose)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venv = Join-Path $PSScriptRoot ".venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    python -m venv $venv
    & "$venv\Scripts\python.exe" -m pip install -q --upgrade pip
    $req = @("$PSScriptRoot\requirements.txt", "$PSScriptRoot\..\requirements.txt") | Where-Object { Test-Path $_ } | Select-Object -First 1
    & "$venv\Scripts\python.exe" -m pip install -q --only-binary=:all: -r $req
}

if (-not $env:NAUKRI_EMAIL) { $env:NAUKRI_EMAIL = Read-Host "Naukri email" }
if (-not $env:NAUKRI_PASSWORD) {
    $sec = Read-Host "Naukri password" -AsSecureString
    $env:NAUKRI_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}
$env:NAUKRI_PROFILE_DIR = Join-Path $env:LOCALAPPDATA "naukri-bot\naukri-profile"
$env:INTERACTIVE = "1"
if ($Diagnose) { $env:DIAGNOSE = "1" }

& "$venv\Scripts\python.exe" update_naukri.py
exit $LASTEXITCODE
