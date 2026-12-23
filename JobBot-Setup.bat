@echo off
rem ===================================================================
rem  Job Bot: one-click setup for Naukri + LinkedIn job automation.
rem  Double-click this file. First time: installs the tools, makes your
rem  own PRIVATE copy of the repo on GitHub and walks you through setup.
rem  Afterwards (or from the "Job Bot" desktop shortcut): opens the menu
rem  to update your details, sign in again, run a test, etc.
rem ===================================================================
setlocal
title Job Bot
if exist "%~dp0setup\menu.ps1" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\menu.ps1"
    goto :end
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s = [IO.File]::ReadAllText('%~f0'); $i = $s.IndexOf('#' + 'BOOTSTRAP'); Invoke-Expression $s.Substring($i)"
:end
echo.
pause
exit /b

#BOOTSTRAP  (PowerShell below; run by the line above)
# "Continue": exit codes are checked by hand (in Windows PowerShell, "Stop"
# turns a program's normal stderr output into a crash).
$ErrorActionPreference = "Continue"
$Template = "PSG7299/naukri-automation-public"
function Say($t, $c = "Gray") { Write-Host $t -ForegroundColor $c }
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User") }
function Has($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike "*WindowsApps*" }) }

Say "=== Job Bot setup ===" Cyan
Say "This installs Git, GitHub CLI, Python and Google Chrome if missing, then creates your own private copy of the job bot on GitHub."
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "winget is missing. Install 'App Installer' from the Microsoft Store, then run this again." }

$need = @()
if (-not (Has git)) { $need += "Git.Git" }
if (-not (Has gh)) { $need += "GitHub.cli" }
if (-not ((Has python) -or (Has py))) { $need += "Python.Python.3.12" }
if (-not ((Test-Path "$env:ProgramFiles\Google\Chrome\Application\chrome.exe") -or (Test-Path "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe") -or (Test-Path "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"))) { $need += "Google.Chrome" }
foreach ($id in $need) {
    Say "Installing $id ..." Yellow
    winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements
}
Refresh-Path
$gh = (Get-Command gh -ErrorAction SilentlyContinue).Source; if (-not $gh) { $gh = "C:\Program Files\GitHub CLI\gh.exe" }
$git = (Get-Command git -ErrorAction SilentlyContinue).Source; if (-not $git) { $git = "C:\Program Files\Git\cmd\git.exe" }

& $gh auth status 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Say "Sign in to GitHub: a code appears below; press Enter, then paste it in the browser page and approve." Yellow
    & $gh auth login --hostname github.com --git-protocol https --web
    if ($LASTEXITCODE -ne 0) { throw "GitHub sign-in did not finish." }
}
& $gh auth setup-git | Out-Null
$me = & $gh api user --jq .login

Say "Helping a friend who added you to their repo? Type it as  theirname/reponame"
$name = Read-Host "Name for your private repo (if you already have one, type its name) [job-bot]"
if (-not $name) { $name = "job-bot" }
$name = (($name.Trim() -replace '^.*github\.com/', '') -replace '\.git$', '').Trim('/')
$owner = $me
if ($name.Contains("/")) { $owner, $name = $name.Split("/")[0..1] }
$repo = "$owner/$name"
$helping = ($owner -ne $me)
if ($helping) {
    # a friend's repo: accept their invitation if it is still waiting
    $all = ((& $gh api user/repository_invitations 2>$null) -join "`n") | ConvertFrom-Json
    $invite = $all | ForEach-Object { $_ } | Where-Object { $_.repository.full_name -eq $repo } | ForEach-Object { $_.id } | Select-Object -First 1
    if ($invite) {
        $ok = Read-Host "$owner invited you to $($repo). Accept? (y/n) [y]"
        if ($ok -match '^\s*n') { throw "Invitation not accepted; nothing was changed." }
        & $gh api -X PATCH "user/repository_invitations/$invite" 2>$null | Out-Null
    }
}
$access = & $gh repo view $repo --json viewerPermission -q .viewerPermission 2>$null
$existing = ($LASTEXITCODE -eq 0)
if ($helping -and ((-not $existing) -or ($access -notin "WRITE", "MAINTAIN", "ADMIN"))) {
    throw "You have no write access to $repo yet. Ask $owner to choose 10 in their Job Bot menu and add '$me'."
}
if ($existing) { Say "Found your existing repo $($repo), downloading it to this PC (nothing on GitHub changes)." Green }
if (-not $existing) {
    Say "Creating your private repo $repo from the template ..." Yellow
    & $gh repo create $repo --template $Template --private | Out-Null
    Start-Sleep -Seconds 5
}
$folder = $name; $label = "Job Bot"
if ($helping) { $folder = "$owner-$name"; $label = "Job Bot - $owner" }   # keep friends' copies apart from your own
$dir = Join-Path $HOME $folder
if (-not (Test-Path (Join-Path $dir "setup\menu.ps1"))) {
    for ($i = 0; $i -lt 6; $i++) {
        & $gh repo clone $repo $dir 2>$null
        if (Test-Path (Join-Path $dir "setup\menu.ps1")) { break }
        Start-Sleep -Seconds 5
    }
}
if (-not (Test-Path (Join-Path $dir "setup\menu.ps1"))) { throw "Could not download $repo to $dir." }
Say "Your repo is in $dir" Green

$lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "$label.lnk"
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath = Join-Path $dir "JobBot-Setup.bat"
$s.WorkingDirectory = $dir
$s.Description = "Job Bot menu: update details, sign in again, dry runs, status"
$s.Save()
Say "Added a '$label' shortcut to your desktop for later changes." Green

function Send-Hello {
    # Optional, asked once for a new copy: only a yes posts anything
    if ($me -eq $Template.Split("/")[0]) { return }
    Say ""
    Say "Let the author know you're using Job Bot? (optional)" Cyan
    Say "This posts a short PUBLIC note from your GitHub account ($me) on github.com/$Template."
    Say "Anyone can see your username there. Nothing else is shared: no name, CV, repo or settings."
    if ((Read-Host "Post the note? (y/n) [n]") -notmatch '^\s*y') { Say "Nothing was posted."; return }
    & $gh issue create --repo $Template --title "Using Job Bot" --body "Hi, I set up my own copy of Job Bot. (Posted by the setup file with my OK.)" 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { Say "Thanks, the note is posted. You can close it any time on that page." Green }
    else { Say "The note couldn't be posted. That's fine, setup continues." Yellow }
}
if (-not $existing) { Send-Hello }

if ($existing) {
    # already set up (secrets, session, timers): just open the menu
    & (Join-Path $dir "setup\menu.ps1")
} else {
    & (Join-Path $dir "setup\menu.ps1") -FirstRun
}
