# One-time (or whenever Naukri asks for an OTP again): log in on this PC in a
# visible Chrome window, type the emailed OTP yourself, and store the resulting
# session cookies as the GitHub secret NAUKRI_STATE_SEED so cloud runs skip
# the login/OTP. Needs: Python, Google Chrome, GitHub CLI (gh auth login).
# Run it from your own copy of the repo (git clone), or pass -Repo owner/name.
param([string]$Repo = "")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$gh = (Get-Command gh -ErrorAction SilentlyContinue).Source
if (-not $gh) { $gh = "C:\Program Files\GitHub CLI\gh.exe" }
if (-not $Repo) { $Repo = (& $gh repo view --json nameWithOwner -q .nameWithOwner) }
if (-not $Repo) { throw "Could not tell which GitHub repo to use. Run: .\seed_session.ps1 -Repo yourname/your-repo" }
Write-Host "Saving the session to GitHub repo: $Repo"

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

$state = Join-Path $env:TEMP "naukri_state_$PID.json"
$env:INTERACTIVE = "1"
$env:NAUKRI_STATE_IN = ""
$env:NAUKRI_STATE_OUT = $state
try {
    & "$venv\Scripts\python.exe" update_naukri.py
    if ($LASTEXITCODE -ne 0) { throw "Login/refresh failed; session not saved." }

    $b64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($state))
    if ($b64.Length -gt 48000) { throw "Session too large for a GitHub secret ($($b64.Length) chars)." }
    $b64 | & $gh secret set NAUKRI_STATE_SEED --repo $Repo

    # Key used to encrypt the refreshed session in the Actions cache (create once).
    if (-not ((& $gh secret list --repo $Repo) -match "^NAUKRI_STATE_KEY\s")) {
        $bytes = New-Object byte[] 32
        [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        [Convert]::ToBase64String($bytes) | & $gh secret set NAUKRI_STATE_KEY --repo $Repo
    }
    # New seed version => cloud runs ignore older cached sessions.
    & $gh variable set NAUKRI_SEED_VERSION --repo $Repo --body (Get-Date -Format "yyyyMMddHHmmss")
    Write-Host "Session saved to GitHub. Cloud runs will reuse it." -ForegroundColor Green
}
finally {
    Remove-Item $state -ErrorAction SilentlyContinue
}
