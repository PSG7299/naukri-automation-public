"""setup/profile_wizard.py: patterns it writes, and a full scripted 'details'
pass on a copy of the template config (never the real files)."""
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "setup"))
import profile_wizard as pw  # noqa: E402


@pytest.mark.parametrize("name,should_match,should_not", [
    ("java", "senior java developer", "javascript"),
    ("sql", "sql developer", "mysql"),
    ("c#", "c# developer", "c developer"),
    ("pl/sql", "plsql and pl sql", "postgresql"),
    ("spring boot", "springboot apps", "spring"),
])
def test_skill_pattern(name, should_match, should_not):
    p = pw.skill_pattern(name)
    assert re.search(p, should_match, re.I), p
    assert not re.search(p, should_not, re.I), p
    assert pw.plain(p).replace(" ", "") in name.replace(" ", "").replace("/", "/")


def test_lakh_choices_include_value_and_ranges():
    ch = pw.lakh_choices(17.7)
    assert ch[0] == "17.7" and "17-18" in ch and "15-20" in ch


@pytest.fixture
def copy_cfg(tmp_path, monkeypatch):
    for rel in ("profile.json", "naukri/naukri.json", "linkedin/linkedin.json"):
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, dst)
    monkeypatch.setattr(pw, "FILES", {"profile": tmp_path / "profile.json",
                                      "naukri": tmp_path / "naukri" / "naukri.json",
                                      "linkedin": tmp_path / "linkedin" / "linkedin.json"})
    monkeypatch.setattr(pw, "ROOT", tmp_path)  # a real CV in cv/ must not change the results
    monkeypatch.setattr(pw, "MY_DIR", tmp_path / "my-details")
    monkeypatch.setattr(pw, "FORM_FILE", tmp_path / "my-details" / "MY-DETAILS.txt")
    return tmp_path


ANSWERS = ["Test Friend", "9876543210", "1998-05-20", "Pune", "", "", "3.5", "Infosys", "Software Engineer", "y",
           "B.E.", "2020", "72", "", "9.5", "8", "14", "60", "", "No", "n", "y", "n", "y", "n",
           "TCS, Tech Mahindra", "java, spring boot, sql, c#", "java=3.5, c#=1", "java", "manager",
           "pune, remote", "", "", "java developer@pune"]


def feed(monkeypatch, answers):
    it = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(it, ""))


def test_details_pass_writes_valid_config(copy_cfg, monkeypatch):
    cfg = pw.load()
    cfg["naukri"]["refresh_enabled"] = True
    pw.save(cfg)
    feed(monkeypatch, ANSWERS)
    cfg = pw.load()
    pw.details(cfg)
    pw.save(cfg)
    p = json.loads((copy_cfg / "profile.json").read_text(encoding="utf-8"))
    get = lambda frag: next(r for r in p["answers"] if frag in r["match"][0] and not r.get("_ex_company"))
    assert get("name")["text"] == "Test Friend"
    assert get("current(ly)? .*(ctc")["text"] == "9.5"
    assert get("notice period")["text"] == "60"
    assert p["birth_date"] == "1998-05-20" and p["my_years"] == 3.5
    assert [r["_ex_company"] for r in p["answers"] if r.get("_ex_company")] == ["TCS", "Tech Mahindra"]
    for r in p["answers"]:  # every pattern still compiles
        for m in r["match"]:
            re.compile(m)
    n = json.loads((copy_cfg / "naukri" / "naukri.json").read_text(encoding="utf-8"))
    assert n["searches"] == [{"keyword": "java developer", "location": "pune"}]


def test_enter_only_pass_changes_nothing(copy_cfg, monkeypatch):
    feed(monkeypatch, ANSWERS)
    cfg = pw.load()
    pw.details(cfg)
    pw.save(cfg)
    before = (copy_cfg / "profile.json").read_text(encoding="utf-8")
    feed(monkeypatch, [])  # every question answered with Enter
    cfg = pw.load()
    pw.details(cfg)
    pw.save(cfg)
    assert (copy_cfg / "profile.json").read_text(encoding="utf-8") == before


def test_add_answer_from_report(copy_cfg, monkeypatch):
    feed(monkeypatch, ["Are you comfortable working on Saturdays as per client needs?", "No", ""])
    cfg = pw.load()
    assert pw.add_answer(cfg)
    rule = cfg["profile"]["answers"][0]
    assert rule["text"] == "No" and re.search(rule["match"][0], "are you comfortable working on saturdays as per client")
