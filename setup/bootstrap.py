"""Mac first run, started by JobBot-Setup.command once the tools are there: makes
(or finds) your private repo, downloads it, adds the desktop shortcut and opens
the menu. Windows does the same inside JobBot-Setup.bat.

    python3 bootstrap.py <path to gh>
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

TEMPLATE = "PSG7299/naukri-automation-public"


def parse_repo(answer, me):
    """(owner, name) from 'job-bot', 'friend/job-bot' or a GitHub address."""
    text = re.sub(r"\.git$", "", re.sub(r"^.*github\.com/", "", answer.strip())).strip("/") or "job-bot"
    if "/" in text:
        owner, name = text.split("/")[:2]
        return owner, name
    return me, text


def places(owner, name, me):
    """(folder name, shortcut name): friends' copies are kept apart from your own."""
    if owner.lower() == me.lower():
        return name, "Job Bot"
    return f"{owner}-{name}", f"Job Bot - {owner}"


def say_hello(gh, me):
    """Optional, asked once for a new copy: only a yes posts anything."""
    if me.lower() == TEMPLATE.split("/")[0].lower():
        return
    print("\nLet the author know you're using Job Bot? (optional)")
    print(f"This posts a short PUBLIC note from your GitHub account ({me}) on github.com/{TEMPLATE}.")
    print("Anyone can see your username there. Nothing else is shared: no name, CV, repo or settings.")
    if not input("Post the note? (y/n) [n]: ").strip().lower().startswith("y"):
        print("Nothing was posted.")
        return
    ok, _ = gh("issue", "create", "--repo", TEMPLATE, "--title", "Using Job Bot",
               "--body", "Hi, I set up my own copy of Job Bot. (Posted by the setup file with my OK.)")
    print("Thanks, the note is posted. You can close it any time on that page." if ok
          else "The note couldn't be posted. That's fine, setup continues.")


def main(gh_path):
    def gh(*args):
        r = subprocess.run([gh_path, *args], capture_output=True, text=True)
        return r.returncode == 0, r.stdout.strip()

    ok, me = gh("api", "user", "--jq", ".login")
    if not ok:
        sys.exit("GitHub sign-in did not finish. Run the setup again.")
    print("Helping a friend who added you to their repo? Type it as  theirname/reponame")
    owner, name = parse_repo(input("Name for your private repo (if you already have one, type its name) [job-bot]: "), me)
    repo, helping = f"{owner}/{name}", owner.lower() != me.lower()
    if helping:
        ok, out = gh("api", "user/repository_invitations")
        for inv in json.loads(out) if ok and out else []:
            if inv["repository"]["full_name"].lower() == repo.lower():
                if input(f"{owner} invited you to {repo}. Accept? (y/n) [y]: ").strip().lower().startswith("n"):
                    sys.exit("Invitation not accepted; nothing was changed.")
                gh("api", "-X", "PATCH", f"user/repository_invitations/{inv['id']}")
    existing, access = gh("repo", "view", repo, "--json", "viewerPermission", "-q", ".viewerPermission")
    if helping and access not in ("WRITE", "MAINTAIN", "ADMIN"):
        sys.exit(f"You have no write access to {repo} yet. Ask {owner} to choose 10 in their Job Bot menu and add '{me}'.")
    if existing:
        print(f"Found your existing repo {repo}, downloading it to this Mac (nothing on GitHub changes).")
    else:
        print(f"Creating your private repo {repo} from the template ...")
        if not gh("repo", "create", repo, "--template", TEMPLATE, "--private")[0]:
            sys.exit(f"GitHub couldn't create {repo}.")
        time.sleep(5)
    folder, label = places(owner, name, me)
    target = Path.home() / folder
    start = target / "JobBot-Setup.command"
    for _ in range(6):  # a new repo needs a few seconds before it can be downloaded
        if start.exists():
            break
        if target.exists() and any(target.iterdir()):
            sys.exit(f"{target} exists but has no Mac setup. If it's your Job Bot folder, run: git -C '{target}' pull")
        gh("repo", "clone", repo, str(target))
        if not start.exists() and not target.exists():
            time.sleep(5)
    if not start.exists():
        sys.exit(f"Could not download {repo} (or it is an older copy without Mac support).")
    print(f"Your repo is in {target}")
    shortcut = Path.home() / "Desktop" / f"{label}.command"
    try:
        shortcut.write_text(f"#!/bin/bash\nexec /bin/bash '{start}'\n", encoding="utf-8")
        shortcut.chmod(0o755)
        print(f"Added '{label}' to your desktop for later changes.")
    except OSError as e:
        print(f"Couldn't add a desktop shortcut ({e.strerror}). Later, open {start}")
    if not existing:
        say_hello(gh, me)
    # a repo that is already set up goes straight to the menu
    sys.exit(subprocess.run(["/bin/bash", str(start), *([] if existing else ["--first-run"])]).returncode)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (KeyboardInterrupt, EOFError):
        print()
