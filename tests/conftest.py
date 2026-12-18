"""Shared test setup. Works in both layouts: flat (this repo) and split
(template: naukri/, linkedin/). Tests use a fixed TEST_CFG, never the user's
personal answers, and never touch the network."""
import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for sub in ("", "naukri", "linkedin"):
    p = ROOT / sub if sub else ROOT
    if p.is_dir() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

TEST_CFG = {
    "my_years": 5,
    "exp_slack": 1,
    "total_years_text": "5.5",
    "max_age_days": 30,
    "min_match": 0.6,
    "title_include": [r"pl\s*/?\s*sql", "data engineer", r"\betl\b"],
    "title_exclude": [r"\bdba\b", "manager", "speaker"],
    "company_exclude": [],
    "jd_red_flags": [r"\bbond\b", "rotational shifts?"],
    "locations_ok": ["pune", "remote"],
    "cv_skills": [r"pl\s*/?\s*sql", r"\bsql\b", "oracle", "unix", "procedure"],
    "neutral_skills": ["communication", "team", "management$"],
    "other_tech": ["python", r"\bjava\b", r"\bpro\s*\*\s*c\b", "snowflake"],
    "skill_years": {
        r"e-business|\bebs\b": 0,
        r"pl\s*/?\s*sql|plsql": 5,
        "oracle": 5,
        r"t-?sql|sql server": 0,
        r"\bsql\b": 5,
        "unix|shell": 3,
    },
    "default_skill_years": 0,
    "auto_yes_no_from_skills": False,
    "birth_date": "1999-02-07",
    "answers": [
        {"match": [r"^\s*(are|is) you\b.*\bserving\b"], "text": "No, not serving notice", "choose": ["No"]},
        {"match": ["notice period", r"\bnp\b"], "text": "90", "choose": ["90 days", "3 months"]},
        {"match": [r"current(ly)? .*(ctc|salary)"], "text": "17.7", "choose": ["17.7", "15-20"]},
        {"match": ["18 years of age"], "text": "Yes", "choose": ["Yes"]},
        {"match": [r"\bage\b|how old"], "text": "{age}", "choose": ["{age}"]},
        {"match": ["gender"], "text": None, "choose": None},
        {"match": [r"(do you have|worked (on|with)|experience (in|with)) .*(pl\s*/?\s*sql|oracle|\bsql\b)"],
         "text": "Yes", "choose": ["Yes"]},
        {"match": [r"(do you have|worked (on|with)|experience (in|with))"], "text": "No", "choose": ["No"]},
    ],
    "linkedin": {"geo_id": "111, 222", "max_applications": 5, "date_posted": "r604800",
                 "searches": [{"keywords": "pl sql developer"}, {"keywords": "etl developer", "remote": True}]},
    "searches": [{"keyword": "pl sql developer", "location": "pune"}, {"keyword": "plsql", "remote": True}],
}


@pytest.fixture
def cfg(monkeypatch):
    """apply_jobs (and linkedin_apply) running on TEST_CFG instead of the real config."""
    import apply_jobs
    c = copy.deepcopy(TEST_CFG)
    monkeypatch.setattr(apply_jobs, "CFG", c)
    import answers
    monkeypatch.setattr(answers, "CFG", c)
    try:
        import linkedin_apply
        monkeypatch.setattr(linkedin_apply, "CFG", c)
        monkeypatch.setattr(linkedin_apply, "LI", c["linkedin"])
    except Exception:
        pass
    return c
