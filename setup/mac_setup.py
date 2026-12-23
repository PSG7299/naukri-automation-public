"""Mac side of the Job Bot menu: Naukri login, LinkedIn runner and LinkedIn
sign-in. The Windows versions are naukri/seed_session.ps1,
linkedin/setup_runner.ps1 and linkedin/linkedin_login.ps1.
"""
import base64
import datetime
import hashlib
import os
import platform
import re
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import menu

ROOT = Path(__file__).resolve().parent.parent
BASE = Path.home() / "naukri-bot"  # the bot's Chrome profiles and runner


def bot_python():
    """Python with Playwright: the menu already runs in it (.venv made by JobBot-Setup.command)."""
    try:
        import playwright  # noqa: F401
        return sys.executable
    except ImportError:
        pass
    venv = ROOT / ".venv"
    py = venv / "bin" / "python"
    if not py.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "-q", "--only-binary=:all:", "-r", str(ROOT / "requirements.txt")], check=True)
    return str(py)


def seed_session(repo, email, password):
    """Log in to Naukri once in a visible Chrome window (you type any OTP) and store
    the session as the GitHub secret NAUKRI_STATE_SEED, so cloud runs skip the login."""
    fd, state = tempfile.mkstemp(prefix="naukri_state_", suffix=".json")  # readable by this user only
    os.close(fd)
    env = {**os.environ, "NAUKRI_EMAIL": email, "NAUKRI_PASSWORD": password, "INTERACTIVE": "1",
           "NAUKRI_STATE_IN": "", "NAUKRI_STATE_OUT": state}
    try:
        code = subprocess.run([bot_python(), "update_naukri.py"], cwd=ROOT / "naukri", env=env).returncode
        data = Path(state).read_bytes()
        if code or not data:
            raise menu.StepFailed("Login/refresh failed; session not saved.")
        seed = base64.b64encode(data).decode("ascii")
        if len(seed) > 48000:
            raise menu.StepFailed(f"Session too large for a GitHub secret ({len(seed)} characters).")
        menu.set_secret("NAUKRI_STATE_SEED", seed)
        # Key that encrypts the refreshed session in the Actions cache (made once)
        names = [line.split()[0] for line in menu.gh("secret", "list", "--repo", repo)[1].splitlines() if line.strip()]
        if "NAUKRI_STATE_KEY" not in names:
            menu.set_secret("NAUKRI_STATE_KEY", base64.b64encode(os.urandom(32)).decode("ascii"))
        # New seed version: cloud runs ignore older cached sessions
        stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        if not menu.gh("variable", "set", "NAUKRI_SEED_VERSION", "--repo", repo, "--body", stamp)[0]:
            raise menu.StepFailed("GitHub didn't accept the seed version; choose 5 again.")
        menu.say("Session saved to GitHub. Cloud runs will reuse it.", "green")
    finally:
        Path(state).unlink()


def runner_package(release, machine=None):
    """(download address, sha256 or None) of the Mac runner in a GitHub release."""
    arch = "arm64" if (machine or platform.machine()) == "arm64" else "x64"
    version = release["tag_name"].lstrip("v")
    name = f"actions-runner-osx-{arch}-{version}.tar.gz"
    m = re.search(rf"BEGIN SHA osx-{arch} -->\s*([0-9a-f]{{64}})", release.get("body") or "")
    return f"https://github.com/actions/runner/releases/download/v{version}/{name}", (m.group(1) if m else None)


def download_runner(folder):
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "config.sh").exists():
        return
    release = menu.gh_json("repos/actions/runner/releases/latest")
    if not release:
        raise menu.StepFailed("Couldn't reach GitHub to download the runner.")
    url, sha = runner_package(release)
    pack = folder / "runner.tar.gz"
    menu.say(f"Downloading GitHub Actions runner {release['tag_name']} ...")
    subprocess.run(["curl", "-fsSL", "-o", str(pack), url], check=True)
    if sha and hashlib.sha256(pack.read_bytes()).hexdigest() != sha:
        pack.unlink()
        raise menu.StepFailed("The runner download is damaged (checksum differs). Try again.")
    subprocess.run(["tar", "xzf", str(pack), "-C", str(folder)], check=True)
    pack.unlink()


def setup_runner(repo):
    """Install a GitHub Actions runner on this Mac, so LinkedIn runs here (home
    internet, real Chrome). macOS starts it at sign-in and restarts it if it stops."""
    folder = BASE / ("runner-" + repo.replace("/", "-"))
    download_runner(folder)
    if not (folder / ".runner").exists():
        menu.say(f"Registering this Mac as a runner for {repo} ...")
        ok, token = menu.gh("api", "-X", "POST", f"repos/{repo}/actions/runners/registration-token", "--jq", ".token")
        if not ok or not token:
            raise menu.StepFailed("GitHub didn't give a runner token. Only the repo's owner can do this step.")
        name = re.sub(r"[^A-Za-z0-9-]", "-", socket.gethostname().split(".")[0]) + "-linkedin"
        if subprocess.run(["./config.sh", "--unattended", "--replace", "--url", f"https://github.com/{repo}",
                           "--token", token, "--name", name, "--labels", "linkedin"], cwd=folder).returncode:
            raise menu.StepFailed("Runner registration failed.")
    if not (folder / ".service").exists():
        subprocess.run(["./svc.sh", "install"], cwd=folder, check=True)
    subprocess.run(["./svc.sh", "start"], cwd=folder, check=True)
    menu.say("Runner installed. It starts when you sign in to your Mac and keeps itself running.", "green")
    menu.say(f"To remove it later: cd '{folder}' && ./svc.sh uninstall, then delete that folder.")


def linkedin_login():
    """Chrome with the bot's own profile: you sign in, no password is saved."""
    if subprocess.run([bot_python(), "linkedin_apply.py", "--login"], cwd=ROOT / "linkedin").returncode:
        raise menu.StepFailed("LinkedIn sign-in didn't finish. Choose 6 to try again.")
