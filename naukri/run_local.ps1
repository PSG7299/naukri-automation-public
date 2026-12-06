# One-off local run of update_naukri.py. Credentials are prompted, kept only
# in this process's environment, and never written to disk.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venv = Join-Path $PSScriptRoot ".venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    python -m venv $venv
    & "$venv\Scripts\python.exe" -m pip install -q --upgrade pip
    & "$venv\Scripts\python.exe" -m pip install -q --only-binary=:all: playwright
}

if (-not $env:NAUKRI_EMAIL) { $env:NAUKRI_EMAIL = Read-Host "Naukri email" }
if (-not $env:NAUKRI_PASSWORD) {
    $sec = Read-Host "Naukri password" -AsSecureString
    $env:NAUKRI_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}

& "$venv\Scripts\python.exe" update_naukri.py
exit $LASTEXITCODE
