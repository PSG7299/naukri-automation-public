# One-time (or whenever LinkedIn signs you out): opens Chrome with the bot's
# own profile so you can sign in to LinkedIn yourself. The session stays in
# %LOCALAPPDATA%\naukri-bot\linkedin-profile on this PC; no password is saved.
# Needs: Python and Google Chrome.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venv = Join-Path $PSScriptRoot ".venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    python -m venv $venv
    & "$venv\Scripts\python.exe" -m pip install -q --upgrade pip
}
$req = @("$PSScriptRoot\requirements.txt", "$PSScriptRoot\..\requirements.txt") | Where-Object { Test-Path $_ } | Select-Object -First 1
& "$venv\Scripts\python.exe" -m pip install -q --only-binary=:all: -r $req

& "$venv\Scripts\python.exe" linkedin_apply.py --login
exit $LASTEXITCODE
