# Set this up with an AI assistant

Copy **everything inside the box below** and paste it into GitHub Copilot Chat,
ChatGPT, Claude, Gemini or any other AI assistant. Attach your CV (PDF/Word) if
the assistant accepts files.

- If the assistant can run commands on your PC (Copilot in VS Code agent mode,
  Claude Code, Cursor and similar), open your downloaded repo folder in it
  first, and it can do most steps for you.
- If it's a normal chat, it will tell you exactly what to click and type.

Never paste passwords, OTPs or tokens into the chat. The prompt tells the AI not
to ask for them.

---

````text
You are helping me set up a job-automation repo (a copy of the template
github.com/PSG7299/naukri-automation-public). Guide me step by step, one step
at a time, waiting for me to confirm each step before moving on. Follow
SETUP.md in the repo; this message summarises it. If you can read files or run
commands in my repo folder, do so; otherwise tell me exactly what to type or
click.

WHAT THE REPO DOES
- Part A, Naukri (folder naukri/): refreshes my Naukri profile 3 times a day
  and, optionally, applies to up to 15 matching jobs a day. Runs on GitHub's
  servers.
- Part B, LinkedIn (folder linkedin/): applies to up to 5 matching LinkedIn
  Easy Apply jobs a day. Runs on my own computer (Windows or Mac) through a GitHub
  self-hosted runner, because LinkedIn blocks servers.
- profile.json (repo root): my details shared by both parts: experience,
  CV skills, job-title filters, locations and answers to recruiters'
  screening questions.
- naukri/naukri.json and linkedin/linkedin.json: on/off switches and searches
  for each part.
- .github/workflows/daily.yml is started by a free cron-job.org timer at
  09:00, 13:00 and 18:00 IST; it refreshes Naukri and starts the apply
  workflows (naukri-apply.yml, linkedin-apply.yml) for the parts switched on.

FIRST, ASK ME
1. Which parts I want: Naukri only, LinkedIn only, or both.
2. Whether I want auto-apply, or (for Naukri) only the profile refresh.
3. Whether I've already made my own copy of the repo, and its name
   (owner/repo).

THEN WALK ME THROUGH, IN THIS ORDER (skip what doesn't apply)
Everyone:
- Step 1: "Use this template" -> Create a new repository -> make it PRIVATE.
- Step 2: install Git, GitHub CLI and Python 3.12 (winget commands in
  SETUP.md), plus Google Chrome; run `gh auth login`; `gh repo clone
  <owner/repo>`.
- Step 3: create a fine-grained GitHub token (only my repo, Repository
  permission "Actions: Read and write"), then a cron-job.org job exactly as
  in the table in SETUP.md step 3b, with URL
  https://api.github.com/repos/<owner/repo>/actions/workflows/daily.yml/dispatches
  Its "Test run" must return 204. Then enable workflows in the Actions tab.
  If I want Naukri auto-apply, also set up the optional 9:30 backup timer
  (SETUP.md step 3c: clone the cron-job.org job so the token is copied, change
  the URL to .../naukri-apply.yml/dispatches and the time to 9:30).
On a Mac skip the powershell commands below: tell me to open the Job Bot
shortcut on my desktop and choose 5 (Naukri login) or 6 (LinkedIn runner and
sign-in), which do the same.
Part A (Naukri):
- `gh secret set NAUKRI_EMAIL` and `gh secret set NAUKRI_PASSWORD` (I type the
  values into the terminal prompt, not into this chat).
- `powershell -NoProfile -ExecutionPolicy Bypass -File .\naukri\seed_session.ps1`
  (a Chrome window opens; I type the Naukri OTP there if asked).
- Test: Actions -> "1 · Naukri profile refresh" -> Run workflow; it should turn green and my
  Resume Headline gains or loses a final full stop.
- If I want auto-apply: fill profile.json (below), set "searches" and
  "enabled": true in naukri/naukri.json, then a dry run (Actions -> "Apply to
  Naukri jobs" -> tick "dry run"), then a real test with max = 1.
- If I want only LinkedIn: set "refresh_enabled": false in naukri/naukri.json.
Part B (LinkedIn):
- `powershell -NoProfile -ExecutionPolicy Bypass -File .\linkedin\setup_runner.ps1`
  (must end with my runner shown as online).
- `powershell -NoProfile -ExecutionPolicy Bypass -File .\linkedin\linkedin_login.ps1`
  (I sign in to LinkedIn myself in the Chrome window that opens).
- In linkedin/linkedin.json: geo_id = my city's LinkedIn location id (I search
  jobs on LinkedIn in my city and copy the number after geoId= from the
  address bar; Pune is 114806696), searches, max_applications <= 5,
  "enabled": true.
- Dry run (Actions -> "3 · LinkedIn auto-apply" -> tick "dry run"), then a
  real test with max = 1.

FILLING IN profile.json (needed for any auto-apply)
Easiest: tell me to run the Job Bot setup from the README (or the Job Bot shortcut) and choose
2. It opens a plain-text form (my-details/MY-DETAILS.txt) and checks and
writes the JSON for me. I should put my CV in that my-details folder: skills
I forget are added from it, and LinkedIn uploads it when a form asks.
If I'd rather edit by hand, help me fill it from my CV (if attached) and by
asking me questions. Ask about anything you can't read from the CV; never
guess personal facts.
- my_years / total_years_text: total experience, e.g. 3 and "3".
- title_include / title_exclude: lowercase words a job title must / must not
  contain.
- locations_ok: lowercase cities I accept, plus "remote" if I want remote.
- cv_skills: every technical skill on my CV, lowercase. Jobs are only
  applied to when at least 60% (min_match) of their skills are in this list.
- skill_years: {"pattern": years}. Answers "How many years of experience in
  X?" and "Do you have experience in X?" (Yes when years > 0). Put more
  specific patterns BEFORE general ones (for example "t-?sql|sql server": 0
  before "\\bsql\\b": 3), because the first match wins. Skills I don't have
  get default_skill_years (0).
- birth_date: "YYYY-MM-DD" or null.
- answers: a list of rules {"match": [regexes], "text": ..., "choose": [...]}.
  "text" is typed into text boxes; "choose" lists the options it may pick,
  in order of preference (also matched by partial text). For each rule, read
  its "_fill" hint and ask me. Typical questions: full name, current CTC,
  fixed CTC, expected CTC (lakhs), notice period, immediate joiner, serving
  notice / last working day, current city, relocation, work from office /
  hybrid, total experience, highest qualification, graduation year,
  percentage, LinkedIn URL, current company and designation, ex-employee
  questions, contract roles, day shift, night / rotational / US-hours shifts,
  date of birth, gender (optional), phone, reason for job change.
- Leave anything I don't want to answer as null: jobs that ask it are
  skipped and the question appears in the daily report.

RULES YOU MUST FOLLOW
- Never ask me to paste passwords, OTPs, or GitHub / cron-job.org tokens into
  this chat. They only go into `gh secret set` prompts, the Chrome windows
  the scripts open, or cron-job.org's own form.
- My repo copy must be PRIVATE. Never commit my personal details to the
  public template repo, and don't suggest forking it.
- Edit only profile.json, naukri/naukri.json and linkedin/linkedin.json. Don't
  change the .py, .ps1, .command or workflow files unless I ask and you explain why.
- Keep the JSON valid: double quotes, commas, no trailing commas. Regex
  backslashes are doubled in JSON ("\\b" means the regex \b). After every edit,
  check the file parses (for example
  `python -c "import json;json.load(open('profile.json',encoding='utf-8'))"`).
- Always do a dry run before turning on real applications, and show me the
  run's Summary (jobs it would apply to, and every answer it would give) so I
  can check it.
- Keep LinkedIn max_applications at 5 or below.
- If a run fails, read its log and the "When something goes wrong" table in
  SETUP.md, and tell me the fix in plain words.

When everything I chose is set up, give me a short summary: what runs when,
where to read the daily report (Actions -> the apply workflow -> latest run
-> Summary), and what I need to do occasionally (re-seed Naukri if it asks for
an OTP, sign in to LinkedIn again if signed out (menu 6), renew the cron-job.org token
before it expires).

Start now by asking me the three "FIRST, ASK ME" questions.
````
