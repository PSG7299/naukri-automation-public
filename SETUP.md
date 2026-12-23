# Naukri + LinkedIn job automation: setup guide

This repo has **two independent parts**. Set up one, or both:

| Part | What it does | Runs on | Needs |
|---|---|---|---|
| **A. Naukri** (`naukri/`) | Refreshes your profile 3 times a day (so it ranks higher in recruiter searches) and, optionally, applies to up to 15 matching jobs a day | GitHub's servers: free, no PC needs to be on | Naukri login |
| **B. LinkedIn** (`linkedin/`) | Applies to up to 5 matching **Easy Apply** jobs a day | **Your own computer**, Windows or Mac (LinkedIn blocks servers) | Computer on during the day; LinkedIn login |

Both parts share one file with your details, **`profile.json`** (experience,
CV skills, salary, notice period and so on), so you fill it in once.

**Easiest: one click.** Download
[JobBot-Setup.bat](https://github.com/PSG7299/naukri-automation-public/raw/main/JobBot-Setup.bat)
(right-click, **Save link as**) and double-click it ("Windows protected your PC"
→ **More info** → **Run anyway**). It does steps 1 to 3, fills in
`profile.json` from a simple form, and sets up Part A and/or Part B.

On a **Mac**, open **Terminal** and paste this line instead; it does the same:

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/PSG7299/naukri-automation-public/main/JobBot-Setup.command)"
```

Later, the **Job Bot** desktop shortcut opens a menu to update your details, add
answers, sign in again, run a dry run or check the status. The rest of this
guide is the same thing done by hand.

**Your details: a form and your CV, no JSON.** Menu option **2** opens the
**`my-details`** folder and **`MY-DETAILS.txt`** in Notepad (TextEdit on a Mac):
- Write each answer after the colon in any format, for example `22 lakhs`,
  `3 months`, `7 feb 1999`, `y` or `puen`.
- Save, go back to the menu window and press Enter. The bot tidies everything
  up: `22`, `90` days, `1999-02-07`, `Yes`, `Pune`, and common skill spellings
  such as `pyhton` → `python` and `plsql` → `pl/sql`.
- It writes the JSON files and lists every change it made.
- If a line can't be understood, for example a 5-digit phone number, it shows
  the line number and saves nothing until you fix it.

Put your **CV** (PDF or Word) in the same folder:
- Skills in it that the form doesn't list are added automatically, so jobs are
  matched against your CV even if you forgot one. Your total experience is
  also read from it if you leave that line empty.
- LinkedIn uploads it when an Easy Apply form says a resume is missing.
- The folder stays on your PC; it is in `.gitignore` and never pushed to GitHub.

Prefer answering one question at a time? In option 2, type `q`.

**Or keep your CV in your private repo:** upload it to the **`cv/`** folder on
GitHub (**Add file → Upload files**). It's read at the start of every run for job
matching, and LinkedIn uses it for resume uploads, so updating your CV is just
uploading a new file there. Your repo must be **private**: anyone with access can
read the CV, and the Checks workflow fails if a CV is ever in a public repo. A CV
in `my-details/` stays on your PC only.

**Or let an AI guide you.** Copy the prompt in
[AI_SETUP_PROMPT.md](AI_SETUP_PROMPT.md) into GitHub Copilot, ChatGPT, Claude
or similar (attach your CV). It asks which parts you want, walks you through
each step below, and helps fill in `profile.json` from your CV.

Everything lives in **your own private copy**. Nobody else sees your
passwords, answers or applications. This template repo is public but holds only
code: never put your details in it, and don't fork it. Use
**Use this template** and choose **Private**.

> Use at your own risk. Automated logins and applications may go against
> Naukri's and LinkedIn's terms. LinkedIn in particular bans bots, so keep
> its daily limit low (default 5).

---

## Let a friend set it up for you (optional)

Someone you trust can do most of the setup in **your** private copy.

**You (the owner):**
1. Make your private copy: run the Job Bot setup (Windows or Mac), or use **Use this template** →
   **Private**. Don't fork: forks of a public repo are always public.
2. Job Bot menu → **10** → `a` → type their GitHub username → confirm. Without
   the menu: your repo → **Settings → Collaborators → Add people**.

**Your friend (the helper):** run the Job Bot setup and, when it asks for the repo
name, type `yourname/reponame`. It accepts the invitation and opens the menu for
your repo, in its own folder and with its own shortcut.

| Step | Who can do it |
|---|---|
| Details form, answers, searches, parts on/off, dry runs, status | Helper |
| Naukri password and OTP (menu 5) | You, on your own PC |
| Timer token (menu 7) | You: only the owner can make it |
| LinkedIn (menu 6) | You: it runs on your own PC |

**Add only someone you know and trust.** A helper can read everything in the repo
(CV, phone number, salary, answers), start runs that apply to jobs in your name,
and run code that uses your saved Naukri login. Nobody is ever added automatically.
Remove them at any time with menu **10** → `r`. The helper should then delete their
copy of your folder, because it holds your details.

## Everyone: steps 1 to 3

### Step 1: Make your own private copy

1. Open https://github.com/PSG7299/naukri-automation-public (signed in to GitHub).
2. Click the green **Use this template** button, then **Create a new repository**.
3. Owner: you. Name: anything, e.g. `job-bot`. Choose **Private**. Click **Create repository**.

From here on, "your repo" means this new copy.

### Step 2: Install the tools on your PC (once)

**On a Mac**, use the one line at the top of this guide: it installs the tools,
and the menu does the rest. The commands below are for Windows.

Open **PowerShell** and run:

```powershell
winget install --id Git.Git -e
winget install --id GitHub.cli -e
winget install --id Python.Python.3.12 -e
```

You also need **Google Chrome**. Close and reopen PowerShell, then:

```powershell
gh auth login
```

Choose: GitHub.com, HTTPS, Yes, Login with a web browser. Copy the code it shows,
press Enter, and approve in the browser. Then download your repo (put your own
name and repo in place of `yourname/job-bot`):

```powershell
cd $HOME
gh repo clone yourname/job-bot
cd job-bot
```

### Step 3: Set up the timer (makes everything run on time)

GitHub's built-in schedule often runs hours late, so a free external timer
starts the **1 · Naukri profile refresh** workflow at 9:00, 13:00 and 18:00 IST. Each run
refreshes Naukri (if Part A is on) and starts the day's applications (for
whichever parts are on).

**3a. Create a GitHub token** (it can only start workflows in your repo):

1. Open https://github.com/settings/personal-access-tokens/new
2. Token name: `job-bot-timer`. Expiration: up to 1 year (put a reminder in your calendar).
3. Repository access: **Only select repositories**, then pick your repo.
4. Repository permissions: **Actions: Read and write**.
5. Click **Generate token** and copy it (it's shown only once).

**3b. Create the timer job** at https://console.cron-job.org (sign up, then **Create cronjob**):

| Field | Value |
|---|---|
| Title | `Job bot` |
| URL | `https://api.github.com/repos/yourname/job-bot/actions/workflows/daily.yml/dispatches` (put your repo in it) |
| Schedule | Custom; crontab expression `0 9,13,18 * * *` |
| Advanced: Time zone | `Asia/Kolkata` |
| Advanced: Request method | `POST` |
| Advanced: Headers | `Authorization` = `Bearer ` plus your token (one space after Bearer); `Accept` = `application/vnd.github+json`; `Content-Type` = `application/json` |
| Advanced: Request body | `{"ref":"main","inputs":{"source":"timer"}}` |

Click **Test run**. **204 No Content** means it worked. Then click **Create**.

**3c. (Optional, recommended for Naukri auto-apply) A backup timer for the
applications.** The 9:00 run already starts the day's applications; this
second job starts them again at 9:30 in case the first one didn't, and they
still run only once a day. In cron-job.org open your job, then **Actions**,
**Clone** (this copies the token, so you don't paste it again). In the copy:
title `Job bot apply`, URL ending in `/naukri-apply.yml/dispatches` instead of
`/daily.yml/dispatches`, schedule **Every day at 9:30**, switch **Enable job** on,
**Save**, then **Test run** (204 = OK).

Also open your repo on github.com, go to the **Actions** tab, and if asked click
**I understand my workflows, go ahead and enable them**.

---

## Fill in `profile.json` (for auto-apply, either part)

Skip this if you only want the Naukri profile refresh.

Edit it on github.com (open the file, click the pencil icon, then **Commit
changes**), or in Notepad in your downloaded folder and push it.

| Setting | What to put |
|---|---|
| `my_years`, `total_years_text` | Your total experience, e.g. `3` and `"3"` |
| `title_include` | Words a job title must contain, e.g. `"java"`, `"backend"` |
| `title_exclude` | Words that rule a job out, e.g. `"manager"`, `"intern"` |
| `locations_ok` | Cities you accept, lowercase, plus `"remote"` if you want remote jobs |
| `company_exclude` | Companies never to apply to, e.g. your current employer |
| `jd_red_flags` | Skip a job (Naukri and LinkedIn) if its **description** mentions any of these, e.g. `bond`, a registration fee, `rotational shifts?`, `contract to hire` |
| `cv_skills` | **Every technical skill on your CV**, lowercase. A job is only applied to if 60% (`min_match`) of its skills are in this list. |

**Yes/No answers worked out from your details** (`infer.py`): the bot compares
the question with what you've saved, for questions about notice, salary,
experience, age, percentage, city/relocation and degree. For example, "Can you
join within 30 days?" with a 90-day notice gets No, and "Is your CTC above
20 LPA?" with 17.7 gets No. Each answer is printed in the run log with its
reason ("worked out: ... (your notice 90 days <= 30?)"). Questions it can't work
out are still skipped, never guessed. An answer saved for that exact question
wins, and `"infer_answers": false` turns this off.

In `naukri/naukri.json`, `rank_by_match` (default `true`) makes Naukri check every
candidate job first and then apply to the **best CV matches first**. Jobs already
applied to or ruled out are remembered in `applied-jobs/naukri-history.json`.
The workflow commits that file, so the history isn't lost when GitHub's cache expires.
| `skill_years` | Years per skill, e.g. `"\\bjava\\b": 3`. Answers "How many years in X?" and "Do you have experience in X?" (Yes if more than 0). Put more specific patterns first. |
| `birth_date` | `"YYYY-MM-DD"`, or leave `null` |
| `answers` | Each rule has a `_fill` hint. Replace `null` in `text` (and `choose`, for questions with buttons) with your answer. |

How answers work:

- `text` is typed when the question has a text box, e.g. `"text": "9.5"`.
- `choose` lists the buttons or options it may pick, in order of preference,
  e.g. `"choose": ["9.5", "9-10", "5-10"]`. It also matches part of an option's text.
- Anything left `null` counts as "unknown": that job is skipped and the question
  is listed in the daily report, so you can add an answer.
- Keep the quotes and commas exactly as they are. If GitHub shows a red error
  after you commit, a comma or quote is missing.

---

## Part A: Naukri

### A1. Add your Naukri login as secrets

In PowerShell, inside your repo folder:

```powershell
gh secret set NAUKRI_EMAIL
gh secret set NAUKRI_PASSWORD
```

Paste each value when asked. They're stored encrypted in your repo and never shown again.

### A2. Log in once (saves the session)

Naukri sends an OTP when it sees a new device, and GitHub's servers can't read
your email, so log in once on your PC:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\naukri\seed_session.ps1
```

A Chrome window opens and logs in. **If Naukri asks for an OTP, type it in that
window.** Wait for "Session saved to GitHub".

**On a Mac:** open the **Job Bot** shortcut on your desktop and choose **5** instead.

### A3. Test the profile refresh

Actions tab, **1 · Naukri profile refresh**, **Run workflow**, then **Run workflow**. After
about a minute it turns green, and your Naukri Resume Headline gains or loses a
full stop at the end. (Your profile needs a Resume Headline already.)

From now on the timer refreshes it 3 times a day. Don't want the refresh? Set
`"refresh_enabled": false` in `naukri/naukri.json`.

### A4. (Optional) Naukri auto-apply

1. Fill in `profile.json` (section above).
2. In `naukri/naukri.json`, set `searches`: what you'd type in Naukri's search
   box, plus a city, or `"remote": true`. 3 to 7 searches is good.
3. Set `"enabled": true` in `naukri/naukri.json` and commit.
4. **Dry run first:** Actions, **2 · Naukri auto-apply**, Run workflow, tick
   **dry run**. It lists the jobs it *would* apply to. Open the run, then **Summary**.
5. Small real test: Run workflow with **max** = `1`.

After that it applies by itself every day after the 9:00 timer run (up to 15 a day).

---

## Part B: LinkedIn

LinkedIn runs on **your PC**, which needs to be on and signed in at
some point each day. "PC" below means a Windows PC or a Mac. A sleeping Mac
counts as off: it carries on when you wake it.

**If your PC is off:** that day's run waits in the queue and runs as soon as
the PC is on and you're signed in (the runner starts within 15 minutes). A
run that waits more than 24 hours is cancelled by GitHub and the next day's
run takes its place. Only one ever waits, so nothing piles up. Missed days are
not made up: when the PC comes back it does one normal run (up to 5), which
is safer on LinkedIn than a burst. Jobs posted while you were away are still
found, because the search covers the past week. GitHub may email you about a
cancelled run; that's harmless. Part A (Naukri) keeps running either way.

### B1. Install the runner on your PC (once)

**On a Mac:** open the **Job Bot** shortcut on your desktop and choose **6**: it does B1 and B2.

In PowerShell, inside your repo folder:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\linkedin\setup_runner.ps1
```

It downloads GitHub's official runner, connects it to your repo, and sets it to
start when you sign in to Windows and keep itself running. It ends by printing
your runner as `online`.

### B2. Sign in to LinkedIn once

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\linkedin\linkedin_login.ps1
```

A Chrome window opens on LinkedIn's login page. Sign in, and complete any PIN
or security check. The window closes by itself once your feed loads. This uses
a separate Chrome profile just for the bot, so your normal Chrome isn't
touched, and no password is saved anywhere.

### B3. Settings

1. Fill in `profile.json` (section above). LinkedIn uses the same answers.
2. In `linkedin/linkedin.json`:
   - `geo_id`: your city's LinkedIn location id. Search jobs on LinkedIn in your
     city and copy the number after `geoId=` in the address bar. (Pune is `114806696`.)
   - `searches`: what you'd type in LinkedIn's job search. Add `"remote": true`
     to a search to look for remote jobs in India instead.
   - `max_applications`: keep it at 5 or less.
3. Set `"enabled": true` in `linkedin/linkedin.json` and commit.

### B4. Test

1. **Dry run:** Actions, **3 · LinkedIn auto-apply**, Run workflow, tick
   **dry run**. It fills in real Easy Apply forms on your PC but **discards them
   before Submit**. Check the run's **Summary** for every answer it would give.
2. Small real test: Run workflow with **max** = `1`.

After that it applies by itself once a day after the 9:00 timer run.

---

## Every job you've applied to

After each run that applies to at least one job, the bot updates the
**`applied-jobs/`** folder in your repo (open it on github.com or the GitHub
app, from anywhere):

- `applied-jobs/YYYY-MM.md`: one file per month, newest day first. For each run:
  the time (IST), Naukri or LinkedIn, and the jobs with company, CV match and link.
- `applied-jobs/all-applications.csv`: every application in one file. Opens in
  Excel or Google Sheets.

## Daily summary: did everything work?

Open **`run-logs/summary.md`** in your repo (github.com or the GitHub app). One row
per day: profile refreshes that worked, and for Naukri and LinkedIn the jobs
**found → matched → applied**, plus any problems (failures, Naukri maintenance,
unanswered questions). Every single run is in `run-logs/runs.csv`. These hold
counts and short messages only, never your answers or profile details.

**Screenshots:** failed runs keep pictures in the run's artifact to help find the
cause. They can show your profile, so by default only failure pictures are kept.
To change it: repo **Settings → Secrets and variables → Actions → Variables →
New repository variable**, name `SCREENSHOTS`, value `off` (none) or `all`
(every step).

## Read the daily report

Actions tab, then **2 · Naukri auto-apply** or **3 · LinkedIn auto-apply**, the
latest run, **Summary**. It lists:

- jobs applied to, with their CV match %
- every question it answered, and the answer given
- questions with no saved answer (add them to `profile.json`)
- skipped jobs and why

---

## Which files to touch

| File | Part | Edit? |
|---|---|---|
| `profile.json` | both | **Yes.** Your skills, filters and answers. |
| `naukri/naukri.json` | A | **Yes.** On/off switches and Naukri searches. |
| `linkedin/linkedin.json` | B | **Yes.** On/off switch, city id and LinkedIn searches. |
| Secrets `NAUKRI_EMAIL`, `NAUKRI_PASSWORD` | A | Yes, in step A1. |
| Everything else (`*.py`, `*.ps1`, `*.command`, `.github/workflows/*`) | | No. |

---

## When something goes wrong

| What you see | Fix |
|---|---|
| Naukri run red: "Naukri asked for an OTP ... Re-seed it" | Saved login expired. Run step A2 again. |
| Naukri run red: "Access Denied" | Naukri's bot protection. Try once more later; if it keeps happening, tell whoever shared this. |
| Naukri run red: "Could not find the Resume Headline edit icon" | Actions → **1 · Naukri profile refresh** → Run workflow, tick **Diagnose only**. It finds the headline and opens/closes its editor without saving; the run's **screenshots** artifact has `diagnose.json` and pictures. Send those to whoever shared this. |
| Naukri run red: "Your Resume Headline is empty" | Add a Resume Headline on your Naukri profile once. The bot only adds/removes a full stop at its end. |
| Naukri run red: "Naukri is asking for verification (OTP/CAPTCHA)" | Do step A2 again and type the code yourself. The bot never tries to get past these checks. |
| You changed your Naukri password | `gh secret set NAUKRI_PASSWORD`, then step A2 again. |
| LinkedIn run red: "LinkedIn is not signed in" | Run step B2 again. |
| LinkedIn run stuck as **Queued** | The PC or runner is off. Turn the PC on and sign in; the runner starts within 15 minutes. |
| LinkedIn shows a security check or restriction | Stop the LinkedIn part (`"enabled": false`) for a few days, sign in manually, then use a lower `max_applications`. |
| cron-job.org history shows **401** | The GitHub token expired or is wrong. Make a new one (3a) and paste it into the job's Authorization header. |
| cron-job.org shows **404** | Wrong repo name in the URL, or the token can't access your repo. |
| Nothing ran after about 2 months | GitHub pauses scheduled workflows after 60 days with no repo changes. Actions tab, re-enable. (The cron-job.org timer keeps working anyway.) |
| Auto-apply applies to nothing | Read the run's Summary: it says why each job was skipped. |
| Wrong answer given to a recruiter | Fix that rule in `profile.json`. Rules are checked top to bottom; the first match wins. |

**Turn a part off:** set `"enabled": false` (and for Naukri also
`"refresh_enabled": false`) in that part's json. **Stop everything:** disable the
cron-job.org job. **Remove the LinkedIn runner:** `Unregister-ScheduledTask` with
the task name printed at the end of B1, then delete the folder it printed.

---

## Costs and limits

- Free. A private repo gets 2,000 free GitHub Actions minutes a month; Part A
  uses roughly 400 to 600. Part B runs on your PC and uses almost none.
- The bots stop at 15 Naukri and 5 LinkedIn applications a day.
