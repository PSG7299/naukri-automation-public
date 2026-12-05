# Naukri auto-refresh + auto-apply: setup guide

This runs on GitHub's servers, for free, with no PC or phone left on:

- **Profile refresh, 3 times a day (9:00, 13:00, 18:00 IST).** It re-saves your
  Resume Headline (adds or removes a full stop at the end), so Naukri shows your
  profile as recently updated and ranks it higher in recruiter searches.
- **Auto-apply, once a day (optional).** It searches Naukri for your keywords and
  applies to up to 15 "easy apply" jobs whose key skills match your CV by 60% or
  more. It answers the recruiter's questions from a file you fill in, and skips
  jobs that ask something it has no answer for.

Everything lives in **your own private copy**. Nobody else sees your password,
answers or applications, and you see nobody else's. This template repo is
public but holds only code: never put your details in it, and don't fork it.
Use **Use this template** and choose **Private**.

Setup takes about 30 minutes, once.

---

## What you need

| Thing | Notes |
|---|---|
| GitHub account | Free. Sign up at github.com. |
| Naukri account | With a **Resume Headline** already filled in on your profile. |
| Windows PC, for setup only | Used once to log in to Naukri (and again only if Naukri asks for an OTP months later). |
| Google Chrome | Installed on that PC. |
| cron-job.org account | Free. Starts the runs on time (GitHub's own timer is unreliable). |

---

## Step 1: Make your own copy

1. Open https://github.com/PSG7299/naukri-automation-public (signed in to GitHub).
2. Click the green **Use this template** button, then **Create a new repository**.
3. Owner: you. Name: anything, e.g. `naukri-bot`. Choose **Private**. Click **Create repository**.

From here on, "your repo" means this new copy.

## Step 2: Install the tools on your PC (once)

Open **PowerShell** and run:

```powershell
winget install --id Git.Git -e
winget install --id GitHub.cli -e
winget install --id Python.Python.3.12 -e
```

Close and reopen PowerShell, then sign in to GitHub:

```powershell
gh auth login
```

Choose: GitHub.com, HTTPS, Yes (authenticate Git), Login with a web browser.
Copy the code it shows, press Enter, and approve in the browser.

## Step 3: Download your repo

Replace `yourname/naukri-bot` with your repo:

```powershell
cd $HOME
gh repo clone yourname/naukri-bot
cd naukri-bot
```

## Step 4: Add your Naukri login as secrets

These are stored encrypted in **your** repo. They are never shown again, not
even to you.

```powershell
gh secret set NAUKRI_EMAIL
gh secret set NAUKRI_PASSWORD
```

Each command asks you to paste the value; paste it and press Enter.
(Or on github.com: your repo, Settings, Secrets and variables, Actions, New repository secret.)

## Step 5: Log in to Naukri once (saves the session)

Naukri sends an OTP when it sees a new device, and GitHub's servers can't read
your email. So you log in once on your PC, and the logged-in session is saved
to your repo as a secret:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\seed_session.ps1
```

- It asks for your Naukri email and password. They are not saved anywhere by this step.
- A Chrome window opens and logs in. **If Naukri asks for an OTP, type it in that window.**
- Wait for the green "Session saved to GitHub" message.

## Step 6: Test the profile refresh

1. On github.com, open your repo and go to the **Actions** tab. If asked, click **I understand my workflows, go ahead and enable them**.
2. Click **Refresh Naukri profile** on the left, then **Run workflow**, then **Run workflow**.
3. After about a minute it should turn green. Open your Naukri profile: the
   Resume Headline should have gained or lost a full stop at the end.

If it's red, see "When something goes wrong" below.

## Step 7: Set up the timer (makes it run on time)

GitHub's built-in schedule often runs hours late or skips runs, so a free
external timer starts it instead.

**7a. Create a GitHub token** (lets the timer start your workflow, nothing else):

1. Open https://github.com/settings/personal-access-tokens/new
2. Token name: `naukri-timer`. Expiration: up to 1 year (put a reminder in your calendar).
3. Repository access: **Only select repositories**, then pick your repo.
4. Permissions, Repository permissions: **Actions: Read and write**.
5. Click **Generate token** and copy it (it's shown only once).

**7b. Create the timer job** at https://console.cron-job.org (sign up, then **Create cronjob**):

| Field | Value |
|---|---|
| Title | `Naukri refresh` |
| URL | `https://api.github.com/repos/yourname/naukri-bot/actions/workflows/naukri.yml/dispatches` (put your repo in it) |
| Schedule | Custom; crontab expression `0 9,13,18 * * *` |
| Advanced: Time zone | `Asia/Kolkata` |
| Advanced: Request method | `POST` |
| Advanced: Headers | `Authorization` = `Bearer ` plus your token (one space after Bearer); `Accept` = `application/vnd.github+json`; `Content-Type` = `application/json` |
| Advanced: Request body | `{"ref":"main","inputs":{"source":"timer"}}` |

Click **Test run**. **204 No Content** means it worked. Then click **Create**.

That's it for the profile refresh. The same timer also starts auto-apply, which
stays off until you do step 8.

## Step 8 (optional): Turn on auto-apply

All of this is in **one file: `apply_config.json`**. Edit it on github.com
(open the file, click the pencil icon, then **Commit changes** when done), or
in Notepad in your downloaded folder and push it.

Fill in, top to bottom:

| Setting | What to put |
|---|---|
| `my_years`, `total_years_text` | Your total experience, e.g. `3` and `"3"` |
| `searches` | What you'd type in Naukri's search box, plus city. Add 3 to 7 searches. |
| `title_include` | Words a job title must contain, e.g. `"java"`, `"backend"` |
| `title_exclude` | Words that rule a job out, e.g. `"manager"`, `"intern"` |
| `locations_ok` | Cities you accept, lowercase, plus `"remote"` if you want remote jobs |
| `cv_skills` | **Every technical skill on your CV**, lowercase. Used for the 60% match. |
| `skill_years` | Years per skill, e.g. `"\\bjava\\b": 3`. Answers "How many years in X?" and "Do you have experience in X?". |
| `birth_date` | `"YYYY-MM-DD"`, or leave `null` |
| `answers` | Each rule has a `_fill` hint. Replace `null` in `text` (and `choose`, if it's a range question) with your answer. |

How answers work:

- `text` is typed when the question has a text box, e.g. `"text": "9.5"`.
- `choose` is the list of buttons it may click, in order of preference, e.g.
  `"choose": ["9.5", "9-10", "5-10"]`. It also matches part of a button's text.
- Anything left `null` counts as "unknown": that job is skipped and the question
  is listed in the daily report, so you can add an answer.
- Keep the quotes and commas exactly as they are. If GitHub shows a red error
  after you commit, a comma or quote is missing.

When you're done, set `"enabled": true` at the top and commit.

**Do a dry run first.** Actions, **Apply to Naukri jobs**, Run workflow, tick
**dry run**, Run workflow. It lists the jobs it *would* apply to, without
applying. Open the run, then **Summary**, to see the report.

Happy with the list? Then do a small real test: Run workflow with **max** = `1`.
After that it runs every day by itself, right after the 9:00 refresh.

**Every few days, read the report:** Actions, Apply to Naukri jobs, the latest
run, Summary. It lists:

- jobs applied to, with their CV match %
- every question it answered, and the answer it gave
- questions with no saved answer (add them to `answers`, or ask whoever shared this)
- skipped jobs and why

---

## Which files to touch

| File | Edit? |
|---|---|
| `apply_config.json` | **Yes.** Your search, CV skills and answers. |
| GitHub secrets `NAUKRI_EMAIL`, `NAUKRI_PASSWORD` | Yes, in step 4 (and again if you change your Naukri password). |
| Everything else (`*.py`, `.github/workflows/*`, `*.ps1`) | No. |

---

## When something goes wrong

| What you see | Fix |
|---|---|
| Red run with "Naukri asked for an OTP ... Re-seed it" | Your saved login expired. Run step 5 again on your PC. |
| Red run with "Access Denied" | Naukri's bot protection. Re-run once later; if it keeps happening, tell whoever shared this. |
| You changed your Naukri password | `gh secret set NAUKRI_PASSWORD` with the new one, then step 5 again. |
| cron-job.org history shows **401** | The GitHub token expired or is wrong. Make a new one (7a) and paste it into the job's Authorization header. |
| cron-job.org shows **404** | The URL has the wrong repo name, or the token doesn't have access to the repo. |
| Runs stopped after about 2 months | GitHub pauses scheduled workflows after 60 days with no repo changes. Actions tab, re-enable. (The cron-job.org timer keeps working anyway.) |
| Auto-apply applies to nothing | Read the run's Summary: it says why each job was skipped (title, CV match, unknown question, company-site job...). |
| Wrong answer given to a recruiter | Fix that rule in `apply_config.json`. Rules are checked top to bottom; the first match wins. |

**To stop everything:** disable the cron-job.org job, and in your repo's Actions tab
open each workflow, click the **...** menu, then **Disable workflow**.

---

## Costs and limits

- Free. A private repo gets 2,000 free GitHub Actions minutes a month; this uses roughly 400 to 600.
- Naukri limits how many jobs you can apply to per day. The bot stops at 15.
- Use at your own risk: automated logins and applications may go against Naukri's terms.
