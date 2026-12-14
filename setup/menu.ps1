# Job Bot menu: first-time setup, and later "update my details", re-login,
# dry runs and status. Started by JobBot-Setup.bat (or the "Job Bot" desktop
# shortcut). Every step can be re-run safely.
param([switch]$FirstRun)
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

function Find-Exe($name, $fallback) {
    $c = Get-Command $name -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike "*WindowsApps*" } | Select-Object -First 1
    if ($c) { return $c.Source }
    if ($fallback -and (Test-Path $fallback)) { return $fallback }
    return $null
}
$gh = Find-Exe "gh" "C:\Program Files\GitHub CLI\gh.exe"
$git = Find-Exe "git" "C:\Program Files\Git\cmd\git.exe"
$py = Find-Exe "python" $null
if (-not $py) { $py = Find-Exe "py" $null }
if (-not ($gh -and $git -and $py)) { throw "Git, GitHub CLI and Python are needed. Run JobBot-Setup.bat first." }
$Repo = (& $gh repo view --json nameWithOwner -q .nameWithOwner)

function Say($text, $color = "Gray") { Write-Host $text -ForegroundColor $color }
function Title($text) { Write-Host ""; Write-Host "=== $text ===" -ForegroundColor Cyan }
function Ask-YN($q, $default = "y") {
    $a = Read-Host "$q (y/n) [$default]"
    if (-not $a) { $a = $default }
    return $a.Trim().ToLower().StartsWith("y")
}
function Plain($secure) { [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)) }
function Wizard { & $py (Join-Path $Root "setup\profile_wizard.py") @args; if ($LASTEXITCODE) { throw "The details form stopped with an error." } }
function Details-Form {
    $dir = Join-Path $Root "my-details"
    $form = Join-Path $dir "MY-DETAILS.txt"
    Wizard form | Out-Null
    if (-not (Get-ChildItem $dir -File | Where-Object { $_.Extension -in ".pdf", ".docx" })) {
        Say "Put your CV (PDF or Word) in the folder that just opened: skills in it are added for job matching," Yellow
        Say "and LinkedIn uploads it when a form asks for a resume. It stays on this PC." Yellow
        Start-Process explorer.exe $dir
    }
    while ($true) {
        Say "Your details form opens in Notepad. Fill it in (any format is fine), then Save with Ctrl+S." Yellow
        Start-Process notepad.exe -ArgumentList "`"$form`""
        Read-Host "When you've saved the form, press Enter here" | Out-Null
        if ((Get-ChildItem $dir -Filter *.pdf -File) -and -not $script:PdfReady) {
            try { & $py -m pip install -q --user --disable-pip-version-check "pypdf==5.4.0" 2>$null | Out-Null } catch {}
            $script:PdfReady = $true   # pypdf reads PDF CVs; Word files need nothing extra
        }
        & $py (Join-Path $Root "setup\profile_wizard.py") form-read
        if ($LASTEXITCODE -eq 0) { return }
        if ($LASTEXITCODE -ne 2) { throw "Reading the form failed." }
        if (-not (Ask-YN "Open the form again to fix those lines?" "y")) { throw "Details not saved." }
    }
}
function Update-Details {
    $how = Read-Host "Fill in a form in Notepad (f) or answer questions here one by one (q)? [f]"
    if ($how -match '^\s*q') { Wizard details } else { Details-Form }
}
function Config { Get-Content (Join-Path $Root "naukri\naukri.json") -Raw | ConvertFrom-Json }
function LiConfig { Get-Content (Join-Path $Root "linkedin\linkedin.json") -Raw | ConvertFrom-Json }

function Save-Config($message) {
    if (-not (& $git config user.email)) {
        $me = & $gh api user --jq '.id, .login'
        & $git config user.name $me[1]
        & $git config user.email "$($me[0])+$($me[1])@users.noreply.github.com"
    }
    & $git add profile.json naukri/naukri.json linkedin/linkedin.json
    & $git diff --cached --quiet
    if ($LASTEXITCODE -eq 0) { Say "No changes to save."; return }
    & $git commit -q -m $message
    & $git pull -q --rebase
    & $git push -q
    Say "Saved to your GitHub repo ($Repo)." Green
}

function Setup-Naukri {
    Title "Naukri login"
    Say "Your Naukri email and password are stored as encrypted GitHub secrets in YOUR repo only."
    $email = Read-Host "Naukri email"
    $pw = Plain (Read-Host "Naukri password (hidden)" -AsSecureString)
    $email | & $gh secret set NAUKRI_EMAIL --repo $Repo
    $pw | & $gh secret set NAUKRI_PASSWORD --repo $Repo
    Say "Now logging in once in a Chrome window. If Naukri asks for an OTP, type it THERE." Yellow
    $env:NAUKRI_EMAIL = $email; $env:NAUKRI_PASSWORD = $pw
    try { Push-Location; & (Join-Path $Root "naukri\seed_session.ps1") -Repo $Repo }
    finally { Pop-Location; Remove-Item Env:NAUKRI_PASSWORD -ErrorAction SilentlyContinue; $pw = $null }
}

function Setup-LinkedIn {
    Title "LinkedIn: runner on this PC"
    try { Push-Location; & (Join-Path $Root "linkedin\setup_runner.ps1") -Repo $Repo } finally { Pop-Location }
    Title "LinkedIn: sign in"
    Say "A Chrome window opens. Sign in to LinkedIn there (and finish any security check)." Yellow
    try { Push-Location; & (Join-Path $Root "linkedin\linkedin_login.ps1") } finally { Pop-Location }
}

function Enable-Workflows {
    foreach ($w in "daily.yml", "naukri-apply.yml", "linkedin-apply.yml") {
        try { & $gh workflow enable $w --repo $Repo 2>$null | Out-Null } catch {}
    }
    Say "Workflows enabled." Green
}

function New-CronJob($apiKey, $token, $title, $workflow, $hours, $minutes) {
    $job = @{ job = @{
        url = "https://api.github.com/repos/$Repo/actions/workflows/$workflow/dispatches"
        enabled = $true; title = $title; saveResponses = $false; requestMethod = 1
        schedule = @{ timezone = "Asia/Kolkata"; expiresAt = 0; hours = @($hours); minutes = @($minutes)
                      mdays = @(-1); months = @(-1); wdays = @(-1) }
        extendedData = @{
            headers = @{ Authorization = "Bearer $token"; Accept = "application/vnd.github+json"; "Content-Type" = "application/json" }
            body = '{"ref":"main","inputs":{"source":"timer"}}' }
    } }
    $r = Invoke-RestMethod -Method Put -Uri "https://api.cron-job.org/jobs" -Body ($job | ConvertTo-Json -Depth 8) `
        -Headers @{ Authorization = "Bearer $apiKey"; "Content-Type" = "application/json" }
    Say "  created cron-job.org job '$title' (id $($r.jobId))" Green
}

function Setup-Timers {
    Title "Daily timer (cron-job.org)"
    Say "GitHub's own schedule is often hours late, so a free cron-job.org timer starts everything at 9:00, 13:00 and 18:00 IST."
    Say ""
    Say "1) A GitHub token, so the timer may start your workflows. In the page that opens:" Yellow
    Say "   Token name: job-bot-timer | Expiration: up to 1 year | Repository access: Only select repositories -> $Repo"
    Say "   Repository permissions -> Actions: Read and write | Generate token | copy it"
    Start-Process "https://github.com/settings/personal-access-tokens/new"
    $token = Plain (Read-Host "Paste the GitHub token here (hidden)" -AsSecureString)
    if (-not $token) { Say "Skipped." ; return }
    try {
        Invoke-RestMethod -Method Post -Uri "https://api.github.com/repos/$Repo/actions/workflows/daily.yml/dispatches" `
            -Headers @{ Authorization = "Bearer $token"; Accept = "application/vnd.github+json" } -Body '{"ref":"main","inputs":{"source":"manual"}}' | Out-Null
        Say "  Token works (started a test run of '1 - Naukri profile refresh')." Green
    } catch { Say "  That token didn't work: $($_.Exception.Message). Check it has Actions: Read and write on $Repo." Red; return }

    Say ""
    Say "2) A cron-job.org account and API key. Sign up / sign in in the page that opens, then" Yellow
    Say "   Settings -> API -> Create API key. (Press Enter without a key to set the timer up by hand instead.)"
    Start-Process "https://console.cron-job.org/settings"
    $apiKey = Plain (Read-Host "Paste the cron-job.org API key here (hidden)" -AsSecureString)
    $apply = (Config).enabled
    if ($apiKey) {
        try {
            New-CronJob $apiKey $token "Job bot" "daily.yml" @(9, 13, 18) @(0)
            if ($apply) { New-CronJob $apiKey $token "Job bot apply" "naukri-apply.yml" @(9) @(30) }
            Say "Timers are set. Check them at https://console.cron-job.org/jobs" Green
            return
        } catch { Say "  cron-job.org didn't accept it: $($_.Exception.Message)" Red }
    }
    Say ""
    Say "Set the timer up by hand at https://console.cron-job.org (Create cronjob):" Yellow
    Say "  URL:        https://api.github.com/repos/$Repo/actions/workflows/daily.yml/dispatches"
    Say "  Schedule:   Custom, crontab 0 9,13,18 * * *   | Advanced -> Time zone: Asia/Kolkata"
    Say "  Advanced -> Request method POST; Headers: Authorization = Bearer <your token>,"
    Say "              Accept = application/vnd.github+json, Content-Type = application/json"
    Say "  Request body: {""ref"":""main"",""inputs"":{""source"":""timer""}}   -> Test run must show 204, then Create."
    if ($apply) { Say "  Optional backup: Actions -> Clone that job, URL ending /naukri-apply.yml/dispatches, every day at 9:30." }
}

function Dry-Run {
    Title "Dry run (finds jobs and fills forms, but applies to nothing)"
    if ((Config).enabled) { & $gh workflow run naukri-apply.yml --repo $Repo -f dry_run=true; Say "Started a Naukri dry run." Green }
    if ((LiConfig).enabled) { & $gh workflow run linkedin-apply.yml --repo $Repo -f dry_run=true; Say "Started a LinkedIn dry run (runs on this PC)." Green }
    Say "Results in a few minutes: https://github.com/$Repo/actions -> the run -> Summary"
    Start-Process "https://github.com/$Repo/actions"
}

function Show-Status {
    Title "Status"
    Wizard show
    foreach ($w in "daily.yml", "naukri-apply.yml", "linkedin-apply.yml") {
        Say ""; Say "Last runs of ${w}:" Cyan
        & $gh run list --repo $Repo --workflow $w --limit 3
    }
    Say ""; Say "Runners on your PC:" Cyan
    & $gh api "repos/$Repo/actions/runners" --jq '.runners[] | .name + "  " + .status'
}

function Full-Setup {
    Title "Which parts do you want?"
    $refresh = Ask-YN "Naukri: refresh my profile 3 times a day" "y"
    $napply = Ask-YN "Naukri: apply to matching jobs daily (up to 15)" "y"
    $lapply = Ask-YN "LinkedIn: apply to Easy Apply jobs daily (up to 5, runs on THIS PC)" "n"
    Wizard parts ($(if ($refresh) { "y" } else { "n" })) ($(if ($napply) { "y" } else { "n" })) ($(if ($lapply) { "y" } else { "n" }))
    if ($napply -or $lapply) { Title "Your details (used to filter jobs and answer recruiters' questions)"; Update-Details }
    Save-Config "Set up my details"
    if ($refresh -or $napply) { try { Setup-Naukri } catch { Say "Naukri login step failed: $_" Red } }
    if ($lapply) { try { Setup-LinkedIn } catch { Say "LinkedIn step failed: $_" Red } }
    Enable-Workflows
    try { Setup-Timers } catch { Say "Timer step failed: $_" Red }
    if (($napply -or $lapply) -and (Ask-YN "Start a dry run now to check everything?" "y")) { Dry-Run }
    Title "Done"
    Say "Every day: Naukri refresh at 9:00/13:00/18:00 IST; applications once a day after 9:00." Green
    Say "Reports: https://github.com/$Repo/actions -> '2 - Naukri auto-apply' / '3 - LinkedIn auto-apply' -> Summary"
    Say "To change anything later, double-click the 'Job Bot' shortcut on your desktop."
}

if ($FirstRun) { Full-Setup }
while ($true) {
    Title "Job Bot ($Repo)"
    Say " 1  First-time setup (everything)"
    Say " 2  Update my details (form in Notepad + your CV)"
    Say " 3  Add an answer for a question from the daily report"
    Say " 4  Turn parts on/off (Naukri refresh / Naukri apply / LinkedIn)"
    Say " 5  Naukri: save login again (if a run says 'Re-seed it')"
    Say " 6  LinkedIn: set up this PC / sign in again"
    Say " 7  Set up the daily timer (cron-job.org)"
    Say " 8  Dry run now"
    Say " 9  Status"
    Say " 0  Exit"
    $c = Read-Host "Choose"
    try {
        switch ($c) {
            "1" { Full-Setup }
            "2" { Update-Details; Save-Config "Update my details" }
            "3" { Wizard answer; Save-Config "Add answers from the daily report" }
            "4" { $r = Ask-YN "Naukri profile refresh on?" "y"; $a = Ask-YN "Naukri apply on?" "y"; $l = Ask-YN "LinkedIn apply on?" "n"
                  Wizard parts ($(if ($r) {"y"} else {"n"})) ($(if ($a) {"y"} else {"n"})) ($(if ($l) {"y"} else {"n"}))
                  Save-Config "Turn parts on/off"
                  $runners = [int](& $gh api "repos/$Repo/actions/runners" --jq '.total_count')
                  if ($l -and $runners -eq 0) { Say "LinkedIn needs this PC set up: choose 6." Yellow } }
            "5" { Setup-Naukri }
            "6" { Setup-LinkedIn }
            "7" { Setup-Timers }
            "8" { Dry-Run }
            "9" { Show-Status }
            "0" { return }
            default { Say "Type a number from the list." Yellow }
        }
    } catch { Say "That step failed: $_" Red }
}
