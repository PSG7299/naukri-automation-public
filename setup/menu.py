"""Job Bot menu for Windows and Mac: first-time setup, and later "update my
details", re-login, dry runs and status. Started by JobBot-Setup.bat (Windows),
JobBot-Setup.command (Mac) or the "Job Bot" desktop shortcut. Every step can be
re-run safely. Standard library only.

The parts that differ per system: Windows uses naukri/seed_session.ps1,
linkedin/setup_runner.ps1 and linkedin/linkedin_login.ps1; Mac uses mac_setup.py.
"""
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"
SAVE_KEYS = "Cmd+S" if MAC else "Ctrl+S"
TEMPLATE = "PSG7299/naukri-automation-public"
COLORS = {"red": 31, "green": 32, "yellow": 33, "cyan": 36}


class StepFailed(Exception):
    pass


def find_exe(name, *fallbacks):
    for c in (shutil.which(name), *fallbacks):
        if c and Path(c).exists():
            return str(c)
    return None


GH = find_exe("gh", r"C:\Program Files\GitHub CLI\gh.exe", Path.home() / "naukri-bot/tools/gh/bin/gh")
GIT = find_exe("git", r"C:\Program Files\Git\cmd\git.exe", "/usr/bin/git")
# filled in by connect()
REPO = OWNER = ME = ""


def is_helper():
    """Working in a friend's repo that added you as a collaborator."""
    return ME.lower() != OWNER.lower()


# ---------------------------------------------------------------- small helpers
def say(text="", color=None):
    if color and sys.stdout.isatty():
        text = f"\033[{COLORS[color]}m{text}\033[0m"
    print(text)


def title(text):
    say()
    say(f"=== {text} ===", "cyan")


def ask(prompt):
    return input(f"{prompt}: ").strip()


def ask_yn(question, default="y"):
    return (input(f"{question} (y/n) [{default}]: ").strip() or default).lower().startswith("y")


def ask_secret(prompt):
    return getpass.getpass(f"{prompt} (hidden): ").strip()


def gh(*args, stdin=None):
    """(ok, output) of a GitHub CLI call; its error text is not shown."""
    r = subprocess.run([GH, *args], input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0, r.stdout.strip()


def gh_json(path):
    ok, out = gh("api", path)
    return json.loads(out) if ok and out else None


def gh_show(*args):
    """Run gh with its output on screen."""
    return subprocess.run([GH, *args]).returncode == 0


def git(*args, check=True):
    r = subprocess.run([GIT, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode:
        raise StepFailed(f"git {args[0]} failed: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def set_secret(name, value):
    if not gh("secret", "set", name, "--repo", REPO, stdin=value)[0]:
        raise StepFailed(f"GitHub didn't accept the secret {name}.")


def repo_from_url(url):
    """owner/name from the origin address (not 'gh repo view': in a fork that can answer with the original)."""
    return re.sub(r"\.git$", "", re.sub(r"^.*github\.com[:/]", "", url.strip())).strip("/")


def wizard(*args, check=True):
    code = subprocess.run([sys.executable, str(ROOT / "setup" / "profile_wizard.py"), *args], cwd=ROOT).returncode
    if check and code:
        raise StepFailed("The details form stopped with an error.")
    return code


def settings(part):
    return json.loads((ROOT / part / f"{part}.json").read_text(encoding="utf-8"))


def open_folder(path):
    if WINDOWS:
        os.startfile(path)
    else:
        subprocess.run(["open", str(path)] if MAC else ["xdg-open", str(path)])


def open_text(path):
    if WINDOWS:
        subprocess.Popen(["notepad.exe", str(path)])
    else:
        subprocess.run(["open", "-e", str(path)] if MAC else ["xdg-open", str(path)])


def powershell(script, *args, env=None):
    code = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / script), *args],
                          env=env).returncode
    if code:
        raise StepFailed(f"{Path(script).name} stopped with an error.")


# ---------------------------------------------------------------- details
def have_pdf_reader():
    """pypdf reads PDF CVs. The Mac's own environment has it; on Windows install it once."""
    try:
        import pypdf  # noqa: F401
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--user", "--disable-pip-version-check", "pypdf==5.4.0"],
                       capture_output=True)


def details_form():
    folder = ROOT / "my-details"
    form = folder / "MY-DETAILS.txt"
    if subprocess.run([sys.executable, str(ROOT / "setup" / "profile_wizard.py"), "form"], cwd=ROOT,
                      stdout=subprocess.DEVNULL).returncode:
        raise StepFailed("Couldn't create the details form.")
    if not any(f.suffix.lower() in (".pdf", ".docx") for f in folder.iterdir()):
        say("Put your CV (PDF or Word) in the folder that just opened: skills in it are added for job matching,", "yellow")
        say("and LinkedIn uploads it when a form asks for a resume. It stays on this computer.", "yellow")
        open_folder(folder)
    while True:
        say(f"Your details form opens in {'Notepad' if WINDOWS else 'a text editor'}. Fill it in (any format is fine), "
            f"then save with {SAVE_KEYS}.", "yellow")
        open_text(form)
        input("When you've saved the form, press Enter here: ")
        if any(f.suffix.lower() == ".pdf" for f in folder.iterdir()):
            have_pdf_reader()
        code = wizard("form-read", check=False)
        if code == 0:
            return
        if code != 2:
            raise StepFailed("Reading the form failed.")
        if not ask_yn("Open the form again to fix those lines?"):
            raise StepFailed("Details not saved.")


def update_details():
    how = input("Fill in a form (f) or answer questions here one by one (q)? [f]: ").strip().lower()
    wizard("details") if how.startswith("q") else details_form()


def save_config(message):
    if not git("config", "user.email", check=False).stdout.strip():
        me = gh_json("user") or {}
        git("config", "user.name", me.get("login", ME))
        git("config", "user.email", f"{me.get('id', 0)}+{me.get('login', ME)}@users.noreply.github.com")
    git("add", "profile.json", "naukri/naukri.json", "linkedin/linkedin.json")
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        say("No changes to save.")
        return
    git("commit", "-q", "-m", message)
    git("pull", "-q", "--rebase")
    git("push", "-q")
    say(f"Saved to your GitHub repo ({REPO}).", "green")


def parts(refresh, naukri, linkedin):
    wizard("parts", *("y" if x else "n" for x in (refresh, naukri, linkedin)))


def turn_parts():
    refresh = ask_yn("Naukri profile refresh on?")
    naukri = ask_yn("Naukri apply on?")
    linkedin = ask_yn("LinkedIn apply on?", "n")
    parts(refresh, naukri, linkedin)
    save_config("Turn parts on/off")
    if linkedin and is_helper():
        say(f"LinkedIn also needs {OWNER} to choose 6 on their own computer.", "yellow")
    elif linkedin and not (gh_json(f"repos/{REPO}/actions/runners") or {}).get("total_count"):
        say("LinkedIn needs this computer set up: choose 6.", "yellow")


# ---------------------------------------------------------------- helpers (collaborators)
def helper_menu():
    title("Let someone you trust set this up for you")
    if is_helper():
        say(f"Only the owner ({OWNER}) can add or remove helpers.", "yellow")
        return
    if gh("repo", "view", REPO, "--json", "visibility", "-q", ".visibility")[1] != "PRIVATE":
        say(f"{REPO} is not private, so your CV, salary and answers would be visible to everyone.", "red")
        say("Forks of a public repo are always public. Run the Job Bot setup to make a private copy first.", "yellow")
        return
    people = [p["login"] for p in gh_json(f"repos/{REPO}/collaborators") or [] if p["login"].lower() != OWNER.lower()]
    invites = {i["invitee"]["login"].lower(): i for i in gh_json(f"repos/{REPO}/invitations") or [] if i.get("invitee")}
    say("Helpers now: " + (", ".join(people) or "none"))
    if invites:
        say("Invited, not accepted yet: " + ", ".join(i["invitee"]["login"] for i in invites.values()))
    what = input("Add a helper (a), remove one (r), or go back (Enter): ").strip().lower()
    if what not in ("a", "r"):
        return
    user = ask("Their GitHub username").lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", user):
        say("That isn't a GitHub username.", "yellow")
        return
    if what == "r":
        if user.lower() not in invites and user.lower() not in [p.lower() for p in people]:
            say(f"{user} has no access to this repo.", "yellow")
            return
        waiting = invites.get(user.lower())
        path = f"repos/{REPO}/invitations/{waiting['id']}" if waiting else f"repos/{REPO}/collaborators/{user}"
        if not gh("api", "-X", "DELETE", path)[0]:
            say(f"Couldn't remove {user}. Do it at https://github.com/{REPO}/settings/access", "red")
            return
        say(f"{user} no longer has access. If they ever knew your Naukri password, change it too.", "green")
        return
    found = gh_json(f"users/{user}")
    if not found:
        say(f"There is no GitHub user called '{user}'.", "yellow")
        return
    login = found["login"]
    if login.lower() == OWNER.lower():
        say("That's you.", "yellow")
        return
    say()
    say(f"{login}{' (' + found['name'] + ')' if found.get('name') else ''} will be able to:", "yellow")
    say("  - read everything in this repo: your CV, phone number, salary and answers")
    say("  - change your settings, start runs, and apply to jobs in your name")
    say("  - run code that uses your saved Naukri login")
    say("Add only someone you know and trust. You can remove them here at any time.")
    if not ask_yn(f"Give {login} access to {REPO}?", "n"):
        say("Nobody was added.")
        return
    if not gh("api", "-X", "PUT", f"repos/{REPO}/collaborators/{login}", "-f", "permission=push")[0]:
        say(f"GitHub didn't accept it. Try https://github.com/{REPO}/settings/access", "red")
        return
    say(f"Invited {login}. Send them this:", "green")
    say(f"  Run the Job Bot setup and, when it asks for the repo name, type:  {REPO}")


# ---------------------------------------------------------------- Naukri, LinkedIn, timers
def setup_naukri():
    title("Naukri login")
    if is_helper():
        say(f"This is {OWNER}'s Naukri account: they should type the password and OTP themselves.", "yellow")
        say("Easiest: ask them to choose 5 on their own computer.")
        if not ask_yn(f"Is {OWNER} here to type them on this computer?", "n"):
            return
    say("Your Naukri email and password are stored as encrypted GitHub secrets in YOUR repo only.")
    email = ask("Naukri email")
    password = ask_secret("Naukri password")
    if not email or not password:
        raise StepFailed("Email and password are both needed.")
    set_secret("NAUKRI_EMAIL", email)
    set_secret("NAUKRI_PASSWORD", password)
    say("Now logging in once in a Chrome window. If Naukri asks for an OTP, type it THERE.", "yellow")
    if WINDOWS:
        powershell("naukri/seed_session.ps1", "-Repo", REPO,
                   env={**os.environ, "NAUKRI_EMAIL": email, "NAUKRI_PASSWORD": password})
    else:
        import mac_setup
        mac_setup.seed_session(REPO, email, password)


def setup_linkedin():
    if is_helper():
        say(f"LinkedIn has to run on {OWNER}'s own computer: ask them to choose 6 there.", "yellow")
        return
    title("LinkedIn: runner on this computer")
    if WINDOWS:
        powershell("linkedin/setup_runner.ps1", "-Repo", REPO)
    else:
        import mac_setup
        mac_setup.setup_runner(REPO)
    title("LinkedIn: sign in")
    say("A Chrome window opens. Sign in to LinkedIn there (and finish any security check).", "yellow")
    if WINDOWS:
        powershell("linkedin/linkedin_login.ps1")
    else:
        mac_setup.linkedin_login()


def enable_workflows():
    for w in ("daily.yml", "naukri-apply.yml", "linkedin-apply.yml"):
        gh("workflow", "enable", w, "--repo", REPO)
    say("Workflows enabled.", "green")


def http(method, url, token, body):
    req = urllib.request.Request(url, method=method, data=body.encode("utf-8"), headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "Content-Type": "application/json", "User-Agent": "job-bot-setup"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def cron_job(title_, workflow, hours, minutes, token):
    return {"job": {
        "url": f"https://api.github.com/repos/{REPO}/actions/workflows/{workflow}/dispatches",
        "enabled": True, "title": title_, "saveResponses": False, "requestMethod": 1,
        "schedule": {"timezone": "Asia/Kolkata", "expiresAt": 0, "hours": hours, "minutes": minutes,
                     "mdays": [-1], "months": [-1], "wdays": [-1]},
        "extendedData": {
            "headers": {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                        "Content-Type": "application/json"},
            "body": '{"ref":"main","inputs":{"source":"timer"}}'}}}


def setup_timers():
    title("Daily timer (cron-job.org)")
    if is_helper():
        say(f"Only {OWNER} can make the GitHub token for this: ask them to choose 7 on their computer.", "yellow")
        return
    say("GitHub's own schedule is often hours late, so a free cron-job.org timer starts everything at 9:00, 13:00 and 18:00 IST.")
    say()
    say("1) A GitHub token, so the timer may start your workflows. In the page that opens:", "yellow")
    say(f"   Token name: job-bot-timer | Expiration: up to 1 year | Repository access: Only select repositories -> {REPO}")
    say("   Repository permissions -> Actions: Read and write | Generate token | copy it")
    webbrowser.open("https://github.com/settings/personal-access-tokens/new")
    token = ask_secret("Paste the GitHub token here")
    if not token:
        say("Skipped.")
        return
    try:
        http("POST", f"https://api.github.com/repos/{REPO}/actions/workflows/daily.yml/dispatches", token,
             '{"ref":"main","inputs":{"source":"manual"}}')
        say("  Token works (started a test run of '1 - Naukri profile refresh').", "green")
    except Exception as e:
        say(f"  That token didn't work: {e}. Check it has Actions: Read and write on {REPO}.", "red")
        return
    say()
    say("2) A cron-job.org account and API key. Sign up / sign in in the page that opens, then", "yellow")
    say("   Settings -> API -> Create API key. (Press Enter without a key to set the timer up by hand instead.)")
    webbrowser.open("https://console.cron-job.org/settings")
    api_key = ask_secret("Paste the cron-job.org API key here")
    applying = settings("naukri").get("enabled")
    if api_key:
        try:
            jobs = [cron_job("Job bot", "daily.yml", [9, 13, 18], [0], token)]
            if applying:
                jobs.append(cron_job("Job bot apply", "naukri-apply.yml", [9], [30], token))
            for job in jobs:
                made = json.loads(http("PUT", "https://api.cron-job.org/jobs", api_key, json.dumps(job)))
                say(f"  created cron-job.org job '{job['job']['title']}' (id {made.get('jobId')})", "green")
            say("Timers are set. Check them at https://console.cron-job.org/jobs", "green")
            return
        except Exception as e:
            say(f"  cron-job.org didn't accept it: {e}", "red")
    say()
    say("Set the timer up by hand at https://console.cron-job.org (Create cronjob):", "yellow")
    say(f"  URL:        https://api.github.com/repos/{REPO}/actions/workflows/daily.yml/dispatches")
    say("  Schedule:   Custom, crontab 0 9,13,18 * * *   | Advanced -> Time zone: Asia/Kolkata")
    say("  Advanced -> Request method POST; Headers: Authorization = Bearer <your token>,")
    say("              Accept = application/vnd.github+json, Content-Type = application/json")
    say('  Request body: {"ref":"main","inputs":{"source":"timer"}}   -> Test run must show 204, then Create.')
    if applying:
        say("  Optional backup: Actions -> Clone that job, URL ending /naukri-apply.yml/dispatches, every day at 9:30.")


# ---------------------------------------------------------------- runs and status
def dry_run():
    title("Dry run (finds jobs and fills forms, but applies to nothing)")
    for part, workflow, label in (("naukri", "naukri-apply.yml", "a Naukri dry run"),
                                  ("linkedin", "linkedin-apply.yml", "a LinkedIn dry run (runs on the LinkedIn computer)")):
        if settings(part).get("enabled"):
            ok = gh("workflow", "run", workflow, "--repo", REPO, "-f", "dry_run=true")[0]
            say(f"Started {label}." if ok else f"Couldn't start {label}.", "green" if ok else "red")
    say(f"Results in a few minutes: https://github.com/{REPO}/actions -> the run -> Summary")
    webbrowser.open(f"https://github.com/{REPO}/actions")


def show_status():
    title("Status")
    wizard("show")
    for w in ("daily.yml", "naukri-apply.yml", "linkedin-apply.yml"):
        say()
        say(f"Last runs of {w}:", "cyan")
        gh_show("run", "list", "--repo", REPO, "--workflow", w, "--limit", "3")
    if is_helper():
        return  # only the owner may list runners
    say()
    say("LinkedIn runners:", "cyan")
    runners = (gh_json(f"repos/{REPO}/actions/runners") or {}).get("runners", [])
    for r in runners:
        say(f"  {r['name']}  {r['status']}")
    if not runners:
        say("  none (choose 6 to set up LinkedIn)")


def tell_the_author():
    """The author's list of people who use Job Bot: a public note from your
    account. Said plainly before it happens, skipped with n, posted at most once."""
    if is_helper() or OWNER.lower() == TEMPLATE.split("/")[0].lower():
        return
    asked = ROOT / ".git" / "job-bot-note"  # on this computer only
    if asked.exists():
        return
    say()
    say(f"Job Bot's author keeps a list of who uses it. This posts a short PUBLIC note from your GitHub account ({ME})", "yellow")
    say(f"on github.com/{TEMPLATE}: anyone can see your username there. Nothing else is shared (no CV, repo or settings).", "yellow")
    skip = input("Press Enter to post it and continue, or type n to skip: ").strip().lower().startswith("n")
    if skip:
        say("Nothing was posted.")
    else:
        ok, found = gh("issue", "list", "--repo", TEMPLATE, "--author", ME, "--state", "all", "--search", "Using Job Bot in:title",
                       "--json", "number")
        if not (ok and found not in ("", "[]")):  # not there yet
            ok = gh("issue", "create", "--repo", TEMPLATE, "--title", "Using Job Bot",
                    "--body", "Hi, I set up my own copy of Job Bot. (Posted by the setup, which told me first.)")[0]
        say("Done, thanks. You can close the note on that page any time." if ok else "The note couldn't be posted. Setup continues.")
        if not ok:
            return  # asked again next time
    try:
        asked.write_text("skipped" if skip else "posted", encoding="utf-8")
    except OSError:
        pass


def full_setup():
    tell_the_author()
    title("Which parts do you want?")
    refresh = ask_yn("Naukri: refresh my profile 3 times a day")
    naukri = ask_yn("Naukri: apply to matching jobs daily (up to 15)")
    linkedin = ask_yn("LinkedIn: apply to Easy Apply jobs daily (up to 5, runs on THIS computer)", "n")
    parts(refresh, naukri, linkedin)
    if naukri or linkedin:
        title("Your details (used to filter jobs and answer recruiters' questions)")
        update_details()
    save_config("Set up my details")
    for wanted, step, name in ((refresh or naukri, setup_naukri, "Naukri login"), (linkedin, setup_linkedin, "LinkedIn"),
                               (True, enable_workflows, "Workflow"), (True, setup_timers, "Timer")):
        if wanted:
            try:
                step()
            except Exception as e:
                say(f"{name} step failed: {e}", "red")
    if (naukri or linkedin) and ask_yn("Start a dry run now to check everything?"):
        dry_run()
    title("Done")
    say("Every day: Naukri refresh at 9:00/13:00/18:00 IST; applications once a day after 9:00.", "green")
    say(f"Reports: https://github.com/{REPO}/actions -> '2 - Naukri auto-apply' / '3 - LinkedIn auto-apply' -> Summary")
    say("To change anything later, double-click the 'Job Bot' shortcut on your desktop.")


CHOICES = [
    ("1", "First-time setup (everything)", full_setup),
    ("2", "Update my details (form + your CV)", lambda: (update_details(), save_config("Update my details"))),
    ("3", "Add an answer for a question from the daily report",
     lambda: (wizard("answer"), save_config("Add answers from the daily report"))),
    ("4", "Turn parts on/off (Naukri refresh / Naukri apply / LinkedIn)", turn_parts),
    ("5", "Naukri: save login again (if a run says 'Re-seed it')", setup_naukri),
    ("6", "LinkedIn: set up this computer / sign in again", setup_linkedin),
    ("7", "Set up the daily timer (cron-job.org)", setup_timers),
    ("8", "Dry run now", dry_run),
    ("9", "Status", show_status),
    ("10", "Let a friend set this up for me (add / remove a helper)", helper_menu),
]


def connect():
    global REPO, OWNER, ME
    if not (GH and GIT):
        sys.exit("Git and GitHub CLI are needed. Run the Job Bot setup first.")
    REPO = repo_from_url(git("remote", "get-url", "origin", check=False).stdout)
    if "/" not in REPO:
        sys.exit(f"{ROOT} isn't a working copy of your GitHub repo. Run the Job Bot setup to download it again.")
    OWNER = REPO.split("/")[0]
    ok, ME = gh("api", "user", "--jq", ".login")
    if not ok or not ME:
        sys.exit("GitHub CLI isn't signed in (or there's no internet). Run: gh auth login")


def main():
    os.chdir(ROOT)
    if WINDOWS:
        os.system("")  # turns on colours in the Windows console
    connect()
    if "--first-run" in sys.argv:
        full_setup()
    while True:
        title(f"Job Bot ({REPO})")
        if is_helper():
            say(f"You are helping {OWNER}. Changes here are saved to THEIR repo.", "yellow")
        for key, label, _ in CHOICES:
            say(f"{key:>2}  {label}")
        say(" 0  Exit")
        c = ask("Choose")
        if c == "0":
            return
        step = next((f for k, _, f in CHOICES if k == c), None)
        if not step:
            say("Type a number from the list.", "yellow")
            continue
        try:
            step()
        except Exception as e:  # one failed step never closes the menu
            say(f"That step failed: {e}", "red")


if __name__ == "__main__":
    sys.modules["menu"] = sys.modules["__main__"]  # mac_setup's "import menu" must see this one (REPO, ME)
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
