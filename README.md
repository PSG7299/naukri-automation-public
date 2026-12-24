# Naukri + LinkedIn job automation (template)

Two independent parts. Use one or both:

| Folder | What it does |
|---|---|
| `naukri/` | Refreshes your Naukri profile 3 times a day and, optionally, applies to matching jobs (runs on GitHub's servers) |
| `linkedin/` | Applies to matching LinkedIn Easy Apply jobs, up to 5 a day (runs on your own Windows PC or Mac) |

Shared settings and answers: `profile.json`. Each part has its own on/off
switch in `naukri/naukri.json` and `linkedin/linkedin.json`.

## One-click setup (Windows)

1. Download **[JobBot-Setup.bat](https://github.com/PSG7299/naukri-automation-public/raw/main/JobBot-Setup.bat)**
   (right-click the link, then **Save link as**).
2. Double-click it. If Windows shows "Windows protected your PC", click
   **More info**, then **Run anyway**.

## One-line setup (Mac)

1. Open **Terminal** (press Cmd+Space, type `Terminal`, press Enter).
2. Paste this line and press Enter:

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/PSG7299/naukri-automation-public/main/JobBot-Setup.command)"
```

On a phone or tablet the bot can't run, but once it's set up you can start runs
and read the reports in the GitHub app.

## What the setup does

It installs what's needed, makes your own **private** copy of this repo on
GitHub, and asks you everything step by step (which parts you want, your
details, logins, the daily timer). It also puts a **Job Bot** shortcut on your
desktop: double-click it any time to update your details, add an answer for a
question from the daily report, sign in again, run a test or see the status.

## Privacy

The first-time setup posts a short **public** note from your GitHub account on this
repo, so the author knows who uses Job Bot. Your username is visible there, nothing
else: no name, CV, repo or settings. The setup tells you before it posts; type `n` to
skip it, and everything works the same. You can close the note at any time.

## Want a friend to set it up for you?

In the Job Bot menu choose **10** and add their GitHub username. They get access to
your private copy only if you add them, and you can remove them the same way. See
[SETUP.md](SETUP.md#let-a-friend-set-it-up-for-you-optional) for who does what, and
what a helper can see.

## Need help with the setup? ₹100, one time

Job Bot is free. If you would like help, the author sets it up with you on **one call** for
**₹100**, ending with a test run you can see working. Write to **prasadgojare.aws@gmail.com**
(subject: `Job Bot setup`).

It covers the setup only: no support afterwards, and no promise of interviews or a job. LinkedIn's
rules don't allow bots, so the risk to your account is yours. Please read the
**[terms](SETUP-HELP.md)** before you pay. Never send anyone your password or OTP.

## Manual setup

**[SETUP.md](SETUP.md)** explains every step.

Prefer to be guided by an AI? Paste [AI_SETUP_PROMPT.md](AI_SETUP_PROMPT.md)
into GitHub Copilot, ChatGPT, Claude or similar, and it will walk you through
everything and help fill in `profile.json` from your CV.

No JSON editing needed: the Job Bot menu (option 2) opens a plain-text form,
`my-details/MY-DETAILS.txt`, in Notepad (TextEdit on a Mac). Put your CV (PDF or Word) in the same
folder. The bot cleans up the answers and fills in skills you forgot from the
CV. LinkedIn uploads the CV when a form asks for one. The folder never leaves
your computer.

Click **Use this template** to make your own **private** copy. This template
contains no one's personal data or passwords; you add your own in your copy.
