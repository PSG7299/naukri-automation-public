"""Offline tests for the Resume Headline flow in update_naukri.py, against
local mock pages that imitate Naukri's two known profile layouts. No network,
no credentials. Needs Google Chrome (or set BROWSER_CHANNEL= for Playwright's
bundled Chromium).

    python -m pytest tests/test_headline_mock.py -q
"""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "naukri"):
    if (p / "update_naukri.py").is_file():
        sys.path.insert(0, str(p))
        break

from playwright.sync_api import sync_playwright  # noqa: E402

import update_naukri as un  # noqa: E402

QUICK_LINKS = """<div class="quickLinks"><ul>
  <li class="collection-item"><span class="text">Resume headline</span></li>
  <li class="collection-item"><span class="text">Key skills</span></li></ul></div>"""

# The editor: clicking the pencil shows a form; Save writes the value into the card.
SCRIPT = """<script>
function openEd(){ document.getElementById('ed').style.display='block';
  document.getElementById('ta').value = document.getElementById('hl').textContent; }
function saveEd(ev){ ev.preventDefault(); document.getElementById('hl').textContent =
  document.getElementById('ta').value; document.getElementById('ed').style.display='none'; }
function cancelEd(){ document.getElementById('ed').style.display='none'; }
</script>"""

CLASSIC = f"""<html><body>{QUICK_LINKS}
<div id="lazyResumeHead" class="card"><div class="widgetHead">
  <span class="widgetTitle typ-16Bold">Resume headline</span>
  <span class="edit icon" onclick="openEd()">Edit</span></div>
  <div class="widgetCont"><span id="hl">Senior Oracle PL/SQL Developer | Oracle 19c</span></div>
</div>
<div class="card"><span class="widgetTitle">Key skills</span><span class="edit icon">Edit</span></div>
<form id="ed" name="resumeHeadlineForm" style="display:none" onsubmit="saveEd(event)">
  <textarea id="resumeHeadlineTxt"></textarea>
  <button type="button" onclick="cancelEd()">Cancel</button><button type="submit">Save</button>
</form>{SCRIPT.replace("'ta'", "'resumeHeadlineTxt'")}</body></html>"""

NEWER = f"""<html><body>{QUICK_LINKS}
<section class="profile-card"><div class="row"><h2 class="title">Resume headline</h2>
  <span class="new-pencil" onclick="openEd()"><svg width="10" height="10"></svg></span></div>
  <p id="hl">Seasoned professional with 3 years of experience. Expert in ITIL, ITSM Modules</p>
</section>
<section class="profile-card"><div class="row"><h2 class="title">Key skills</h2>
  <span class="new-pencil"><svg width="10" height="10"></svg></span></div><p>ITIL</p></section>
<div id="ed" role="dialog" style="display:none"><form onsubmit="saveEd(event)">
  <label>Resume headline</label>
  <textarea id="ta2" placeholder="Enter your resume headline..."></textarea>
  <button type="button" onclick="cancelEd()">Cancel</button><button type="submit">Save</button>
</form></div>{SCRIPT.replace("'ta'", "'ta2'")}</body></html>"""

NO_HEADLINE = f"<html><body>{QUICK_LINKS}<section><h2>Key skills</h2></section></body></html>"


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    un.SHOTS = tmp_path_factory.mktemp("shots")
    channel = os.environ.get("BROWSER_CHANNEL", "chrome") or None
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel=channel)
        yield browser.new_page()
        browser.close()


def run_flow(page, html):
    """update_headline() without the network: same steps after open_profile()."""
    page.set_content(html)
    un.open_profile = lambda pg: None
    un.update_headline(page)
    return json.loads((un.SHOTS / "refresh-state.json").read_text())


@pytest.mark.parametrize("html,strategy", [(CLASSIC, "classic"), (NEWER, "card")])
def test_toggle_adds_then_removes_dot(page, html, strategy):
    state = run_flow(page, html)
    assert state["result"] == "ok" and state["strategy"] == strategy
    assert page.text_content("#hl").endswith(".")
    # second run on the saved page removes it again (idempotent toggle)
    un.update_headline(page)
    assert not page.text_content("#hl").endswith(".")


def test_never_uses_quick_links_or_other_cards(page):
    page.set_content(NEWER)
    assert page.evaluate(un.LOCATE_JS) == "card"
    card = page.locator("[data-nk=headline-card]")
    assert "Resume headline" in card.inner_text() and "Key skills" not in card.inner_text()


def test_missing_headline_fails_cleanly(page):
    page.set_content(NO_HEADLINE)
    assert un.locate_headline(page) is None


def test_empty_headline_is_not_modified(page):
    page.set_content(CLASSIC.replace("Senior Oracle PL/SQL Developer | Oracle 19c", ""))
    un.open_profile = lambda pg: None
    with pytest.raises(RuntimeError, match="empty"):
        un.update_headline(page)
    assert page.text_content("#hl") == ""


# ---------- CAPTCHA / verification check ----------
LOGIN_WITH_PLACEHOLDER = """<html><body><form><input id="usernameField"><input id="passwordField" type="password">
<div class="g-recaptcha"></div><button type="submit">Login</button></form></body></html>"""
VISIBLE_CAPTCHA = """<html><body><div id="c" class="captcha-box" style="width:300px;height:80px">
I'm not a robot</div></body></html>"""


def test_hidden_recaptcha_placeholder_is_not_a_captcha(page, monkeypatch):
    """Naukri's login page always has an empty 0-px <div class="g-recaptcha">."""
    monkeypatch.setattr(un, "INTERACTIVE", False)
    page.set_content(LOGIN_WITH_PLACEHOLDER)
    un.check_verification(page)  # must not raise


def test_visible_captcha_stops_unattended_runs(page, monkeypatch):
    monkeypatch.setattr(un, "INTERACTIVE", False)
    page.set_content(VISIBLE_CAPTCHA)
    with pytest.raises(RuntimeError, match="CAPTCHA"):
        un.check_verification(page)


def test_visible_window_waits_for_the_person(page, monkeypatch):
    """INTERACTIVE=1: the person solves it in the window; the bot only waits."""
    monkeypatch.setattr(un, "INTERACTIVE", True)
    page.set_content(VISIBLE_CAPTCHA)
    page.evaluate("setTimeout(() => document.getElementById('c').remove(), 1500)")  # 'solved'
    un.check_verification(page)  # returns once it's gone
    assert un.needs_verification(page) is None
