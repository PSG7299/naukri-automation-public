"""Config loading (both layouts), validity of the real config, and the
applied-jobs log."""
import csv
import datetime as dt
import json
import re

import apply_jobs as aj


def test_load_flat_layout(tmp_path):
    (tmp_path / "apply_config.json").write_text(json.dumps({"max_applications": 3}))
    assert aj.load_config(tmp_path)["max_applications"] == 3


def test_load_split_layout(tmp_path):
    (tmp_path / "profile.json").write_text(json.dumps({"min_match": 0.6, "answers": []}))
    (tmp_path / "naukri").mkdir()
    (tmp_path / "naukri" / "naukri.json").write_text(json.dumps({"enabled": True, "searches": []}))
    (tmp_path / "linkedin").mkdir()
    (tmp_path / "linkedin" / "linkedin.json").write_text(json.dumps({"enabled": False}))
    c = aj.load_config(tmp_path / "naukri")
    assert c["min_match"] == 0.6 and c["enabled"] is True and c["linkedin"] == {"enabled": False}


def _all_patterns(c):
    pats = []
    for key in ("title_include", "title_exclude", "company_exclude", "locations_ok",
                "cv_skills", "neutral_skills", "other_tech"):
        pats += c.get(key, [])
    pats += list(c.get("skill_years", {}))
    for r in c.get("answers", []):
        pats += r["match"]
    return pats


def test_real_config_is_valid():
    """The repo's own config (personal or template): required keys, every regex
    compiles, and no invisible control characters (e.g. a backspace where '\\b'
    was meant)."""
    c = aj.load_config()
    for key in ("cv_skills", "skill_years", "answers", "title_include", "min_match"):
        assert key in c, f"missing {key}"
    for p in _all_patterns(c):
        assert not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", p), f"control character in pattern {p!r}"
        re.compile(p)
    for r in c["answers"]:
        assert set(r) >= {"match", "text", "choose"}, r


def test_log_newest_day_and_run_first(tmp_path, monkeypatch):
    monkeypatch.setattr(aj, "LOG_DIR", tmp_path)
    d1 = dt.datetime(2026, 12, 5, 19, 30, tzinfo=aj.IST)
    d2 = dt.datetime(2026, 12, 6, 9, 5, tzinfo=aj.IST)
    d3 = dt.datetime(2026, 12, 6, 18, 0, tzinfo=aj.IST)
    aj.log_applications("Naukri", [{"title": "PL/SQL | Dev", "company": "A", "match": 1.0, "url": "u1"}], d1, "r1")
    aj.log_applications("LinkedIn", [{"title": "Data Engineer", "company": "B", "url": "u2"}], d2, None)
    aj.log_applications("Naukri", [{"title": "ETL Dev", "company": "C", "match": 0.75, "url": "u3"}], d3, "r3")
    md = (tmp_path / "2026-12.md").read_text(encoding="utf-8")
    assert md.index("2026-12-06") < md.index("2026-12-05")            # newest day first
    assert md.index("run at 18:00") < md.index("run at 09:05")         # newest run first within a day
    assert "PL/SQL / Dev" in md                                        # '|' can't break the table
    rows = list(csv.reader(open(tmp_path / "all-applications.csv", encoding="utf-8")))
    assert rows[0][0] == "date" and len(rows) == 4
    assert rows[3][:3] == ["2026-12-06", "18:00", "Naukri"] and rows[3][6] == "75%"


def test_log_from_run_file(tmp_path, monkeypatch):
    monkeypatch.setattr(aj, "LOG_DIR", tmp_path / "log")
    run = tmp_path / "applied-run.json"
    run.write_text(json.dumps({"platform": "Naukri", "when": "2026-12-07T09:03:00+05:30", "run_url": None,
                               "jobs": [{"title": "PL/SQL Dev", "company": "X", "match": 0.8, "url": "u"}]}))
    aj.log_from_file(run)
    assert "PL/SQL Dev" in (tmp_path / "log" / "2026-12.md").read_text(encoding="utf-8")
    aj.log_from_file(tmp_path / "missing.json")  # no file -> nothing to log, no error
