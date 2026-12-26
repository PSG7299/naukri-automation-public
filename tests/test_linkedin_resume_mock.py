"""LinkedIn Easy Apply: when a form says a resume is missing, the CV from
my-details/ is uploaded and the form continues. Offline, against a local mock
dialog; nothing is sent anywhere. Needs Google Chrome (or BROWSER_CHANNEL=)."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "linkedin"):
    if (p / "linkedin_apply.py").is_file():
        sys.path.insert(0, str(p))
        break

from playwright.sync_api import sync_playwright  # noqa: E402

import linkedin_apply as la  # noqa: E402

# Page 1 needs a resume: Next shows an error until a file is attached. Page 2 submits.
MOCK = """<html><body><dialog open id="d"><div id="step">
<h3>Resume</h3>
  <div><label for="up">Upload resume</label>
  <input id="up" type="file" accept=".pdf,.docx" style="position:absolute;opacity:0;width:1px;height:1px"
         onchange="document.getElementById('nm').textContent=this.files[0].name"></div>
  <span id="nm"></span><div id="err"></div>
  <button onclick="nextPage()">Next</button></div>
</dialog><script>
function nextPage(){
  if (!document.getElementById('up').files.length) {
    document.getElementById('err').innerHTML = '<div role="alert">Please upload a resume</div>'; return; }
  // like LinkedIn: only the current step is in the page
  document.getElementById('step').innerHTML = '<p>Review your application</p>' +
    '<button onclick="document.body.insertAdjacentHTML(\\'beforeend\\',\\'<p>Your application was sent</p>\\')">Submit application</button>';
}</script></body></html>"""


@pytest.fixture(scope="module")
def browser():
    channel = os.environ.get("BROWSER_CHANNEL", "chrome") or None
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, channel=channel)
        yield b
        b.close()


@pytest.fixture
def cv(tmp_path, monkeypatch):
    folder = tmp_path / "my-details"
    folder.mkdir()
    f = folder / "Test CV.pdf"
    f.write_bytes(b"%PDF-1.4 test")
    monkeypatch.delenv("CV_FILE", raising=False)
    monkeypatch.setattr(la, "_here", tmp_path)
    monkeypatch.setattr(la, "pause", lambda *a: None)
    monkeypatch.setattr(la, "shot", lambda *a, **k: None)
    return f


def test_cv_file_finds_newest_in_my_details(cv, tmp_path, monkeypatch):
    assert la.cv_file() == cv
    (cv.parent / "~$lock.docx").write_bytes(b"x")  # Word lock files are ignored
    assert la.cv_file() == cv
    other = tmp_path / "elsewhere.pdf"
    other.write_bytes(b"%PDF")
    monkeypatch.setenv("CV_FILE", str(other))
    assert la.cv_file() == other


def test_uploads_cv_when_resume_missing(browser, cv, monkeypatch):
    monkeypatch.setattr(la, "DRY_RUN", False)
    page = browser.new_page()
    page.set_content(MOCK)
    la.QA_LOG.clear()
    la.run_form(page, "t1")
    assert "Your application was sent" in page.inner_text("body")
    assert ("t1", "Resume (LinkedIn said it was missing)", "uploaded Test CV.pdf") in la.QA_LOG
    page.close()


def test_no_cv_means_skip_not_crash(browser, cv, monkeypatch):
    monkeypatch.setattr(la, "DRY_RUN", False)
    cv.unlink()
    page = browser.new_page()
    page.set_content(MOCK)
    with pytest.raises(la.Skip, match="resume"):
        la.run_form(page, "t2")
    page.close()


def test_dry_run_does_not_upload(browser, cv, monkeypatch):
    monkeypatch.setattr(la, "DRY_RUN", True)
    page = browser.new_page()
    page.set_content(MOCK)
    with pytest.raises(la.Skip, match="would upload Test CV.pdf"):
        la.run_form(page, "t3")
    assert page.eval_on_selector("#up", "e => e.files.length") == 0  # nothing attached
    page.close()


def test_cv_folder_is_used_before_my_details(tmp_path, monkeypatch):
    monkeypatch.delenv("CV_FILE", raising=False)
    monkeypatch.setattr(la, "_here", tmp_path / "linkedin")
    (tmp_path / "linkedin").mkdir()
    (tmp_path / "my-details").mkdir()
    (tmp_path / "cv").mkdir()
    (tmp_path / "my-details" / "old.pdf").write_bytes(b"%PDF")
    (tmp_path / "cv" / "Resume.pdf").write_bytes(b"%PDF")
    assert la.cv_file() == tmp_path / "cv" / "Resume.pdf"


# Built like LinkedIn's real form (checked Dec 2026): the box has no label of its own, and
# "Next" only works after a suggestion was clicked. The error has no error markup.
CITY = """<html><body><dialog open><div id="step"><h3>Contact info</h3>
<div><label for="fn">First name*</label><div><input id="fn" required value="Test"></div></div>
<div><div><p>Location (city)*</p></div><div><input id="c" type="text" aria-autocomplete="list" placeholder="Enter city"></div>
<div id="list" role="listbox"></div><p id="msg"></p></div><button onclick="go()">Next</button></div></dialog><script>
let chosen = false; const c = document.getElementById('c');
c.addEventListener('input', () => { chosen = false; setTimeout(() => { const l = document.getElementById('list'); l.innerHTML = '';
  for (const t of ['Greater Pune Area', 'Pune District, Maharashtra, India', 'Pune City, Maharashtra, India'])
    { const o = document.createElement('div'); o.setAttribute('role', 'option'); o.textContent = t;
      o.onclick = () => { c.value = t; chosen = true; l.innerHTML = ''; }; l.append(o); } }, 300); });
function go() { if (!chosen) { document.getElementById('msg').textContent = 'This field is required'; return; }
  document.getElementById('step').innerHTML = '<p>Review</p><button>Submit application</button>'; }
</script></body></html>"""


def city_form(browser, monkeypatch, saved):
    monkeypatch.setattr(la, "DRY_RUN", True)
    monkeypatch.setattr(la, "answer_of", lambda q: {"text": saved, "choose": [saved]} if q == "Location (city)" and saved else None)
    la.QA_LOG.clear()
    page = browser.new_page()
    page.set_content(CITY)
    try:
        with pytest.raises(la.Skip) as e:
            la.run_form(page, "c1")
        return str(e.value)
    finally:
        page.close()


def test_city_is_chosen_from_the_suggestions(browser, cv, monkeypatch):
    assert city_form(browser, monkeypatch, "Pune").startswith("dry run: form filled")
    assert ("c1", "Location (city)", "Pune District, Maharashtra, India") in la.QA_LOG


def test_city_without_answer_or_suggestion_is_skipped(browser, cv, monkeypatch):
    assert city_form(browser, monkeypatch, None) == "unknown question: Location (city)"
    monkeypatch.setattr(la, "choose_suggestion", lambda *a: None)
    assert "no matching suggestion" in city_form(browser, monkeypatch, "Pune")
