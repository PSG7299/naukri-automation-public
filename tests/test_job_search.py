"""Job search (3.6): red flags, best-match-first order, search page retry,
and the job history kept in the repo. Offline: the search page is a local mock."""
import json
import os

import pytest
from playwright.sync_api import sync_playwright

import apply_jobs as aj
import update_naukri as un


def test_red_flag(cfg):
    assert aj.red_flag("Candidates must sign a 2 year service bond.") == "bond"
    assert aj.red_flag("Work in Rotational Shifts (UK/US)") == "Rotational Shifts"
    assert aj.red_flag("Bonding with stakeholders; general shift") is None
    cfg["jd_red_flags"] = []
    assert aj.red_flag("service bond") is None  # nothing configured: nothing skipped


def test_rank_jobs_best_first_and_stable():
    jobs = [{"id": "a", "match": 0.6}, {"id": "b", "match": 0.9}, {"id": "c", "match": 0.6}, {"id": "d", "match": 1.0}]
    assert [j["id"] for j in aj.rank_jobs(jobs)] == ["d", "b", "a", "c"]


def test_old_history_entries_get_dates():
    assert aj.dated("applied 2026-12-12", "2026-12-16") == "2026-12-12 applied"
    assert aj.dated("low CV match 40% < 60%", "2026-12-16") == "2026-12-16 low CV match 40% < 60%"
    assert aj.dated("2026-12-01 already applied", "2026-12-16") == "2026-12-01 already applied"


def test_merge_history_union_applied_wins_and_prunes():
    repo = {"1": "2026-12-10 applied", "2": "2026-12-01 low CV match", "3": "2026-01-01 company-site apply",
            "4": "2025-11-01 applied", "5": "2026-06-01 applied"}
    run = {"1": "2026-12-15 low CV match", "2": "2026-12-15 red flag in description: 'bond'", "6": "applied 2026-12-15"}
    out = aj.merge_history(repo, run, today="2026-12-16")
    assert out["1"] == "2026-12-10 applied"                   # applied beats a later skip
    assert out["2"] == "2026-12-15 red flag in description: 'bond'"  # newer skip replaces older
    assert "3" not in out                                     # skips are kept 120 days
    assert "4" not in out and out["5"] == "2026-06-01 applied"  # applications 365 days
    assert out["6"] == "2026-12-15 applied"
    assert list(out) == sorted(out)                           # stable order: small diffs in git


def test_save_history_to_repo(tmp_path, monkeypatch):
    repo_file = tmp_path / "applied-jobs" / "naukri-history.json"
    monkeypatch.setattr(aj, "HISTORY_REPO", repo_file)
    run = tmp_path / "history.json"
    run.write_text(json.dumps({"9": "applied 2026-12-15"}), encoding="utf-8")
    aj.save_history_to_repo(run)
    run.write_text(json.dumps({"8": "low CV match"}), encoding="utf-8")
    aj.save_history_to_repo(run)  # second run adds to it
    saved = json.loads(repo_file.read_text(encoding="utf-8"))
    assert set(saved) == {"8", "9"} and saved["9"] == "2026-12-15 applied"


CARD = """<div class="srp-jobtuple-wrapper" data-job-id="{id}"><a class="title" href="https://www.naukri.com/job-{id}">{title}</a>
<span class="comp-name">Acme</span><span class="expwdth">4-8 Yrs</span><span class="locWdth">Pune</span>
<span class="job-post-day">3 days ago</span></div>"""
EMPTY = "<html><body><div>Loading...</div></body></html>"
RESULTS = "<html><body>" + CARD.format(id="1", title="PL/SQL Developer") + CARD.format(id="2", title="Java Developer") + "</body></html>"


@pytest.fixture(scope="module")
def browser():
    channel = os.environ.get("BROWSER_CHANNEL", "chrome") or None
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, channel=channel)
        yield b
        b.close()


def test_search_page_is_reloaded_once_when_results_dont_render(browser, cfg, monkeypatch):
    cfg["searches"] = [{"keyword": "pl sql developer", "location": "pune"}]
    cfg["pages_per_search"] = 1
    monkeypatch.setattr(aj, "pause", lambda *a: None)
    page = browser.new_page()
    served = []

    def handle(route):
        served.append(route.request.url)
        route.fulfill(status=200, content_type="text/html", body=EMPTY if len(served) == 1 else RESULTS)
    page.route("https://www.naukri.com/**", handle)
    before = un.RETRIES
    jobs = aj.collect_jobs(page, history={})
    assert len(served) == 2 and un.RETRIES == before + 1      # loaded, then one reload
    assert [j["id"] for j in jobs] == ["1"]                   # Java title filtered out as before
    page.close()


def test_jobs_in_history_are_not_collected_again(browser, cfg, monkeypatch):
    cfg["searches"] = [{"keyword": "pl sql developer", "location": "pune"}]
    cfg["pages_per_search"] = 1
    monkeypatch.setattr(aj, "pause", lambda *a: None)
    page = browser.new_page()
    page.route("https://www.naukri.com/**", lambda r: r.fulfill(status=200, content_type="text/html", body=RESULTS))
    assert aj.collect_jobs(page, history={"1": "2026-12-15 applied"}) == []
    page.close()


DRAWER_TEXT_WITH_SKIP = """<div class="chatbot_DrawerContentWrapper"><ul><li class="botItem">What is your current CTC in Lacs per annum?</li></ul>
<input type="radio" id="s1" name="x"><label for="s1">Skip this question</label>
<div contenteditable="true" style="width:200px;height:20px"></div></div>"""
DRAWER_RADIOS_AND_SKIP = """<div class="chatbot_DrawerContentWrapper"><ul><li class="botItem">Are you open to relocate?</li></ul>
<input type="radio" id="a" name="x"><label for="a">Yes</label><input type="radio" id="b" name="x"><label for="b">No</label>
<input type="radio" id="c" name="x"><label for="c">Skip this question</label></div>"""


def test_text_question_with_only_a_skip_radio_is_a_text_question(browser):
    page = browser.new_page()
    page.set_content(DRAWER_TEXT_WITH_SKIP)
    assert aj.drawer_state(page)["kind"] == "text"
    page.set_content(DRAWER_RADIOS_AND_SKIP)  # real choices keep their order (Skip stays last)
    st = aj.drawer_state(page)
    assert st["kind"] == "radio" and st["options"] == ["Yes", "No", "Skip this question"]
    page.close()


def _docx(path, text):
    import zipfile
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                                        f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>")


def test_cv_in_cv_folder_adds_skills_for_matching(cfg, tmp_path, monkeypatch):
    (tmp_path / "cv").mkdir()
    _docx(tmp_path / "cv" / "My CV.docx", "Data engineer with 5 years of experience in PL/SQL, Oracle, Unix and "
          "Snowflake. Built ETL pipelines with Informatica IICS and reports in Power BI. " * 3)
    monkeypatch.setattr(aj, "REPO_ROOT", tmp_path)
    before = list(cfg["cv_skills"])
    added = aj.add_cv_skills(cfg)
    assert "snowflake" in added and "power bi" in added and "pl/sql" not in added   # pl/sql was already covered
    assert cfg["cv_skills"][:len(before)] == before                                  # settings kept, CV skills added
    score, _ = aj.score_skills(["Snowflake", "Power BI", "PL/SQL"], "")
    assert score == 1.0                                                              # now matched against the CV


def test_cv_skills_can_be_turned_off_and_no_cv_is_fine(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(aj, "REPO_ROOT", tmp_path)
    assert aj.add_cv_skills(cfg) == []                  # no cv/ folder: nothing happens
    (tmp_path / "cv").mkdir()
    _docx(tmp_path / "cv" / "cv.docx", "Snowflake and Power BI expert. " * 20)
    cfg["cv_skills_from_cv"] = False
    assert aj.add_cv_skills(cfg) == []


def test_low_match_jobs_are_rechecked_when_skills_change(cfg):
    tag = aj.skills_tag(cfg)
    h = {"1": "2026-12-15 applied", "2": f"2026-12-15 low CV match 40% < 60% (2/5) [skills {tag}]",
         "3": "2026-12-15 low CV match 40% < 60% (2/5)", "4": "2026-12-15 company-site apply", "5": "low CV match 0%"}
    assert set(aj.still_final(h, tag)) == {"1", "2", "4"}      # untagged (older) rejections: check again
    cfg["cv_skills"] = cfg["cv_skills"] + ["snowflake"]
    assert aj.skills_tag(cfg) != tag
    assert set(aj.still_final(h, aj.skills_tag(cfg))) == {"1", "4"}


def test_same_day_recheck_replaces_the_old_entry():
    old, new = {"1": "2026-12-16 low CV match 40%"}, {"1": "2026-12-16 low CV match 45% [skills abc]"}
    assert aj.merge_history(old, new, today="2026-12-16") == new
    assert aj.merge_history({"1": "2026-12-16 applied"}, new, today="2026-12-16")["1"] == "2026-12-16 applied"
