"""setup/menu.py, bootstrap.py and mac_setup.py with a fake GitHub: nothing is sent."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "setup"))
import bootstrap  # noqa: E402
import mac_setup  # noqa: E402
import menu  # noqa: E402


class FakeGh:
    def __init__(self):
        self.calls, self.visibility, self.stdin = [], "PRIVATE", {}

    def __call__(self, *a, stdin=None):
        line = " ".join(a)
        self.calls.append(line)
        if stdin is not None:
            self.stdin[a[2]] = stdin
        if line.startswith("repo view"):
            return True, self.visibility
        if line.endswith("/collaborators"):
            return True, '[{"login":"friend"},{"login":"OldHelper"}]'
        if line.endswith("/invitations"):
            return True, '[{"id":77,"invitee":{"login":"Waiting1"}}]'
        if line == "api users/PSG7299":
            return True, '{"login":"PSG7299","name":null}'
        if line.startswith("api users/"):
            return False, '{"message":"Not Found"}'
        return True, ""

    def writes(self):
        return [c for c in self.calls if " -X " in c]


@pytest.fixture
def gh(monkeypatch):
    fake = FakeGh()
    monkeypatch.setattr(menu, "gh", fake)
    for name, value in (("REPO", "friend/job-bot"), ("OWNER", "friend"), ("ME", "Friend")):
        monkeypatch.setattr(menu, name, value)
    monkeypatch.setattr(menu.webbrowser, "open", lambda url: None)
    return fake


def answers(monkeypatch, *values):
    it = iter(values)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(it))
    monkeypatch.setattr(menu.getpass, "getpass", lambda prompt="": next(it))


ADD = "api -X PUT repos/friend/job-bot/collaborators/PSG7299 -f permission=push"


@pytest.mark.parametrize("typed,text,writes", [
    (["a", "@PSG7299", "y"], "Invited PSG7299", [ADD]),
    (["a", "PSG7299", ""], "Nobody was added", []),
    (["a", "nosuchuser"], "no GitHub user", []),
    (["a", "x/../y"], "isn't a GitHub username", []),
    (["a", "FRIEND"], "no GitHub user", []),
    (["r", "oldhelper"], "no longer has access", ["api -X DELETE repos/friend/job-bot/collaborators/oldhelper"]),
    (["r", "waiting1"], "no longer has access", ["api -X DELETE repos/friend/job-bot/invitations/77"]),
    (["r", "stranger"], "has no access", []),
])
def test_helper_menu(gh, monkeypatch, capsys, typed, text, writes):
    answers(monkeypatch, *typed)
    menu.helper_menu()
    assert text in capsys.readouterr().out and gh.writes() == writes


@pytest.mark.parametrize("visibility", ["PUBLIC", ""])
def test_no_helper_unless_private(gh, monkeypatch, capsys, visibility):
    gh.visibility = visibility
    answers(monkeypatch, "a", "PSG7299", "y")
    menu.helper_menu()
    assert "is not private" in capsys.readouterr().out and not gh.writes()


def test_a_helper_cannot_do_the_owners_steps(gh, monkeypatch, capsys):
    monkeypatch.setattr(menu, "ME", "someone")
    answers(monkeypatch, "n")
    for step in (menu.helper_menu, menu.setup_linkedin, menu.setup_timers, menu.setup_naukri):
        step()
    out = capsys.readouterr().out
    assert all(t in out for t in ("Only the owner", "choose 6 there", "choose 7", "choose 5")) and not gh.calls


def test_naukri_login_stores_secrets_and_hands_over(gh, monkeypatch):
    seen = []
    monkeypatch.setattr(menu, "WINDOWS", False)
    monkeypatch.setattr(mac_setup, "seed_session", lambda *a: seen.append(a))
    answers(monkeypatch, "me@example.com", "test-pass")
    menu.setup_naukri()
    assert gh.stdin == {"NAUKRI_EMAIL": "me@example.com", "NAUKRI_PASSWORD": "test-pass"}
    assert not any("test-pass" in c for c in gh.calls)  # never on a command line
    assert seen == [("friend/job-bot", "me@example.com", "test-pass")]


def test_timers_are_the_right_cron_jobs(gh, monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(menu, "http", lambda m, url, token, body: sent.append((m, url, token, json.loads(body))) or '{"jobId": 5}')
    monkeypatch.setattr(menu, "settings", lambda part: {"enabled": True})
    answers(monkeypatch, "gh-token", "cron-key")
    menu.setup_timers()
    assert [s[2] for s in sent] == ["gh-token", "cron-key", "cron-key"]
    daily, backup = sent[1][3]["job"], sent[2][3]["job"]
    assert daily["schedule"]["hours"] == [9, 13, 18] and daily["schedule"]["timezone"] == "Asia/Kolkata"
    assert daily["url"].endswith("/friend/job-bot/actions/workflows/daily.yml/dispatches")
    assert backup["schedule"]["minutes"] == [30] and backup["url"].endswith("naukri-apply.yml/dispatches")
    out = capsys.readouterr().out
    assert "gh-token" not in out and "cron-key" not in out


def test_one_failed_step_keeps_the_menu_open(gh, monkeypatch, capsys):
    def broken():
        raise menu.StepFailed("no internet")
    monkeypatch.setattr(menu, "connect", lambda: None)
    monkeypatch.setattr(menu, "CHOICES", [("1", "Broken", broken)])
    monkeypatch.setattr(menu.sys, "argv", ["menu.py"])
    monkeypatch.chdir(ROOT)
    answers(monkeypatch, "1", "x", "0")
    menu.main()
    out = capsys.readouterr().out
    assert "That step failed: no internet" in out and "Type a number" in out


@pytest.mark.parametrize("url", ["https://github.com/me/job-bot.git", "git@github.com:me/job-bot.git", "https://x@github.com/me/job-bot\n"])
def test_repo_from_url(url):
    assert menu.repo_from_url(url) == "me/job-bot"


@pytest.mark.parametrize("typed,want", [
    ("", ("me", "job-bot")), ("my-bot", ("me", "my-bot")), ("pal/bot", ("pal", "bot")),
    ("https://github.com/pal/bot.git", ("pal", "bot")), (" https://github.com/pal/bot/ ", ("pal", "bot"))])
def test_bootstrap_repo_names(typed, want):
    assert bootstrap.parse_repo(typed, "me") == want


@pytest.mark.parametrize("typed,owner,me,have,posts", [
    ("", "friend", "Friend", "[]", 1), ("n", "friend", "Friend", "[]", 0), ("", "friend", "Friend", '[{"number":3}]', 0),
    ("", "PSG7299", "PSG7299", "[]", 0), ("", "friend", "helper", "[]", 0)])
def test_note_to_the_author(monkeypatch, capsys, tmp_path, typed, owner, me, have, posts):
    calls = []
    (tmp_path / ".git").mkdir()
    for name, value in (("ROOT", tmp_path), ("OWNER", owner), ("ME", me), ("REPO", owner + "/bot")):
        monkeypatch.setattr(menu, name, value)
    monkeypatch.setattr(menu, "gh", lambda *a, **k: calls.append(a) or (True, have if a[1] == "list" else ""))
    prompts = []
    monkeypatch.setattr("builtins.input", lambda p="": prompts.append(capsys.readouterr().out + p) or typed)
    menu.tell_the_author()
    menu.tell_the_author()                                    # never asked or posted twice
    assert sum(c[1] == "create" for c in calls) == posts
    if owner == "friend" and me == "Friend":
        assert len(prompts) == 1 and "PUBLIC note" in prompts[0] and "type n to skip" in prompts[0]  # told before posting
    else:
        assert not prompts                                    # the author, or a helper in a friend's repo


def test_a_failed_note_does_not_stop_the_setup(monkeypatch, tmp_path):
    (tmp_path / ".git").mkdir()
    for name, value in (("ROOT", tmp_path), ("OWNER", "friend"), ("ME", "friend")):
        monkeypatch.setattr(menu, name, value)
    monkeypatch.setattr(menu, "gh", lambda *a, **k: (False, ""))
    monkeypatch.setattr("builtins.input", lambda p="": "")
    menu.tell_the_author()
    assert not (tmp_path / ".git" / "job-bot-note").exists()


def test_friends_copies_are_kept_apart():
    assert bootstrap.places("me", "bot", "Me") == ("bot", "Job Bot")
    assert bootstrap.places("pal", "bot", "me") == ("pal-bot", "Job Bot - pal")


def test_mac_runner_download_address_and_checksum():
    rel = {"tag_name": "v2.330.0", "body": f"<!-- BEGIN SHA osx-arm64 -->{'a' * 64}<!-- END SHA osx-arm64 -->"
                                          f"<!-- BEGIN SHA osx-x64 -->{'b' * 64}<!-- END SHA osx-x64 -->"}
    url, sha = mac_setup.runner_package(rel, "arm64")
    assert url.endswith("/v2.330.0/actions-runner-osx-arm64-2.330.0.tar.gz") and sha == "a" * 64
    assert mac_setup.runner_package(rel, "x86_64")[1] == "b" * 64


class Done:
    def __init__(self, code):
        self.returncode = code


def test_mac_seed_saves_session_and_cleans_up(gh, monkeypatch):
    files = []

    def fake_run(cmd, cwd=None, env=None, **k):
        files.append(Path(env["NAUKRI_STATE_OUT"]))
        files[0].write_text('{"cookies": []}')
        return Done(0)
    monkeypatch.setattr(mac_setup, "bot_python", lambda: "python")
    monkeypatch.setattr(mac_setup.subprocess, "run", fake_run)
    mac_setup.seed_session("friend/job-bot", "e", "p")
    assert set(gh.stdin) == {"NAUKRI_STATE_SEED", "NAUKRI_STATE_KEY"}
    assert any(c.startswith("variable set NAUKRI_SEED_VERSION") for c in gh.calls) and not files[0].exists()


def test_mac_seed_failure_saves_nothing(gh, monkeypatch):
    monkeypatch.setattr(mac_setup, "bot_python", lambda: "python")
    monkeypatch.setattr(mac_setup.subprocess, "run", lambda *a, **k: Done(1))
    with pytest.raises(menu.StepFailed):
        mac_setup.seed_session("friend/job-bot", "e", "p")
    assert not gh.stdin
