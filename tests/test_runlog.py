"""Run records + daily summary (runlog.py), maintenance detection, screenshot
privacy modes and the skip-reason summary."""
import csv
import json
import os

import pytest

import apply_jobs as aj
import runlog
import update_naukri as un


@pytest.fixture
def logdir(tmp_path, monkeypatch):
    monkeypatch.setattr(runlog, "LOG_DIR", tmp_path / "run-logs")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def add(workflow, status, date, time_ist, **fields):
    rec = runlog.write_record(workflow, status, **fields)
    rec.update(date=date, time_ist=time_ist)
    with open("run-record.json", "w", encoding="utf-8") as f:
        json.dump(rec, f)
    runlog.add_record("run-record.json")


def test_record_has_counts_not_personal_data(logdir):
    rec = runlog.write_record("naukri-apply", "ok", session="reused", found=40, matched=6, applied=3,
                              skipped=3, unknown_questions=1, retries=0, detail="low CV match ×2")
    saved = json.loads((logdir / "run-record.json").read_text(encoding="utf-8"))
    assert saved == rec and saved["applied"] == 3 and saved["duration_s"] >= 0
    assert set(saved) <= set(runlog.FIELDS)


def test_summary_rows_per_day(logdir):
    add("refresh", "ok", "2026-12-14", "09:00")
    add("refresh", "skipped", "2026-12-14", "13:00", detail="Naukri is down for maintenance")
    add("naukri-apply", "ok", "2026-12-14", "09:01", found=120, matched=9, applied=4, skipped=5)
    add("linkedin-apply", "ok", "2026-12-14", "09:02", found=60, matched=5, applied=3, skipped=2,
        unknown_questions=1)
    add("naukri-apply", "dry-run", "2026-12-14", "11:00", found=99, matched=99, applied=0,
        unknown_questions=3)  # dry runs don't count
    add("refresh", "failed", "2026-12-13", "18:00", detail="Could not find the Resume Headline edit icon")
    rows = list(csv.DictReader(open(logdir / "run-logs" / "runs.csv", encoding="utf-8")))
    assert len(rows) == 6
    md = (logdir / "run-logs" / "summary.md").read_text(encoding="utf-8")
    assert md.index("2026-12-14") < md.index("2026-12-13")          # newest day first
    day = next(l for l in md.splitlines() if l.startswith("| 2026-12-14"))
    assert "1/2 ok" in day and "120 → 9 → **4**" in day and "60 → 5 → **3**" in day
    assert "maintenance" in day and "1 unanswered question" in day
    assert "edit icon" in next(l for l in md.splitlines() if l.startswith("| 2026-12-13"))


def test_add_without_record_is_harmless(logdir):
    runlog.add_record("missing.json")
    assert not (logdir / "run-logs" / "runs.csv").exists()


def test_skip_summary():
    skipped = [({}, "low CV match 45% < 60% (...)"), ({}, "low CV match 50% < 60% (...)"),
               ({}, "company-site apply"), ({}, "unknown question: What is your NP?")]
    assert aj.skip_summary(skipped) == "low CV match ×2, company-site apply ×1, unknown question ×1"
    long = [({}, "no matching option for 'Is your current Employer a Partner of Avaloq? Here is the list'")]
    assert aj.skip_summary(long) == "no matching option for ×1"


def test_duration_counts_from_script_start(logdir, monkeypatch):
    monkeypatch.setattr(runlog, "STARTED", runlog.time.time() - 42)
    assert runlog.write_record("refresh", "ok")["duration_s"] >= 42


@pytest.fixture(scope="module")
def page():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, channel=os.environ.get("BROWSER_CHANNEL", "chrome") or None)
        yield b.new_page()
        b.close()


def test_maintenance_page_is_recognised(page):
    page.set_content("<h1>We’ll be back soon!</h1><p>We’re upgrading our systems. Stay tuned.</p>")
    with pytest.raises(un.Maintenance):
        un.check_maintenance(page)
    page.set_content("<h1>Profile</h1><span>Resume headline</span>")
    un.check_maintenance(page)  # normal page: no exception


@pytest.mark.parametrize("mode,name,saved", [
    ("errors", "3_profile", False), ("errors", "job01_applied", False), ("errors", "error", True),
    ("errors", "job03_question", True), ("all", "3_profile", True), ("off", "error", False),
])
def test_screenshot_modes(page, tmp_path, monkeypatch, mode, name, saved):
    monkeypatch.setattr(un, "SHOTS", tmp_path)
    monkeypatch.setattr(un, "SCREENSHOT_MODE", mode)
    page.set_content("<p>x</p>")
    un.shot(page, name)
    assert (tmp_path / f"{name}.png").exists() == saved
