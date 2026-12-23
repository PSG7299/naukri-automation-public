# One-time: installs a GitHub Actions runner on THIS PC for your repo, so the
# LinkedIn part runs here (home internet, real Chrome) instead of on GitHub's
# servers, which LinkedIn tends to block. Starts at sign-in, re-checks every
# 15 minutes, and restarts itself if it stops.
# Needs: GitHub CLI signed in (gh auth login), run from your own repo folder.
param([string]$Repo = "")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$gh = (Get-Command gh -ErrorAction SilentlyContinue).Source
if (-not $gh) { $gh = "C:\Program Files\GitHub CLI\gh.exe" }
if (-not $Repo) { $Repo = (& $gh repo view --json nameWithOwner -q .nameWithOwner) }
if (-not $Repo) { throw "Could not tell which repo to use. Run: .\setup_runner.ps1 -Repo yourname/your-repo" }

$dir = Join-Path $env:LOCALAPPDATA ("naukri-bot\runner-" + ($Repo -replace '/', '-'))
New-Item -ItemType Directory -Force $dir | Out-Null
Set-Location $dir

if (-not (Test-Path ".\config.cmd")) {
    $ver = (& $gh api repos/actions/runner/releases/latest --jq .tag_name).TrimStart("v")
    $zip = "actions-runner-win-x64-$ver.zip"
    Write-Host "Downloading GitHub Actions runner $ver ..."
    Invoke-WebRequest "https://github.com/actions/runner/releases/download/v$ver/$zip" -OutFile $zip
    Expand-Archive $zip -DestinationPath . -Force
    Remove-Item $zip
}

if (-not (Test-Path ".\.runner")) {
    Write-Host "Registering this PC as a runner for $Repo ..."
    $token = & $gh api -X POST "repos/$Repo/actions/runners/registration-token" --jq .token
    & .\config.cmd --unattended --replace --url "https://github.com/$Repo" --token $token `
        --name "$env:COMPUTERNAME-linkedin" --labels "linkedin"
    if ($LASTEXITCODE -ne 0) { throw "Runner registration failed." }
}

@"
# Keeps the GitHub Actions runner running: restarts it if it exits.
while (`$true) {
    & "$dir\run.cmd"
    Start-Sleep -Seconds 30
}
"@ | Set-Content -Encoding UTF8 (Join-Path $dir "keepalive.ps1")

$task = "Naukri bot runner (" + ($Repo -replace '/', '-') + ")"
# conhost --headless: no window at all (Windows Terminal ignores -WindowStyle Hidden,
# and closing a visible runner window would stop the runner).
$action = New-ScheduledTaskAction -Execute "conhost.exe" `
    -Argument "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$dir\keepalive.ps1`""
# Full COMPUTER\user name: a bare user name fails ("The parameter is incorrect") when the PC has the same name
$logon = New-ScheduledTaskTrigger -AtLogOn -User ([Security.Principal.WindowsIdentity]::GetCurrent().Name)
$every15 = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 15)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit 0 `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $task -Action $action -Trigger @($logon, $every15) -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $task
Start-Sleep -Seconds 20

$status = & $gh api "repos/$Repo/actions/runners" --jq '.runners[] | .name + \" \" + .status'
Write-Host $status
Write-Host "Runner installed. It starts when you sign in to Windows and keeps itself running." -ForegroundColor Green
Write-Host "To remove it later: Unregister-ScheduledTask -TaskName '$task'; then delete $dir"
