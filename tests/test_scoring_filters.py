"""CV-match scoring and job filters (apply_jobs)."""
import pytest

import apply_jobs as aj


def test_score_ignores_soft_skills(cfg):
    score, detail = aj.score_skills(["PL/SQL", "Oracle", "Python", "Communication", "Team player"], "")
    assert round(score, 2) == round(2 / 3, 2), detail
    assert "python" in detail


def test_score_falls_back_to_description(cfg):
    score, detail = aj.score_skills([], "We need PL/SQL and Oracle 19c; Python is a plus.")
    assert 0 < score < 1 and "python" in detail


def test_procedure_is_not_pro_c(cfg):
    score, detail = aj.score_skills([], "Write PL/SQL procedures and Oracle packages")
    assert score == 1.0, detail
    # a real Pro*C mention still counts as a technology the CV lacks
    score, detail = aj.score_skills([], "Oracle PL/SQL and Pro*C development")
    assert score < 1.0 and "pro" in detail.lower()


def test_no_skills_listed_scores_zero(cfg):
    assert aj.score_skills([], "Great team, great culture")[0] == 0.0


@pytest.mark.parametrize("title,ok", [
    ("Senior PL/SQL Developer", True),
    ("Data Engineer - SQL/ETL", True),
    ("Oracle DBA", False),
    ("PL/SQL Development Manager", False),
    ("Data Analyst (Marathi Speaker)", False),
    ("Java Developer", False),
])
def test_title_filter(cfg, title, ok):
    passes = aj.rx_any(cfg["title_include"], title) and not aj.rx_any(cfg["title_exclude"], title)
    assert passes == ok


@pytest.mark.parametrize("exp,ok", [("5-7 Yrs", True), ("3-5 Yrs", True), ("8-12 Yrs", False),
                                    ("1-3 Yrs", False), ("", True)])
def test_experience_range(cfg, exp, ok):
    assert aj.exp_ok(exp) == ok


@pytest.mark.parametrize("posted,days", [("Just now", 0), ("Today", 0), ("3 days ago", 3),
                                         ("2 weeks ago", 14), ("3+ weeks ago", 22), ("30+ Days Ago", 31)])
def test_posting_age(posted, days):
    assert aj.age_days(posted) == days


def test_naukri_search_url(cfg):
    pune = aj.search_url({"keyword": "pl sql developer", "location": "pune"})
    assert pune.startswith("https://www.naukri.com/pl-sql-developer-jobs-in-pune?")
    assert "experience=5" in pune and "jobAge" not in pune
    assert aj.search_url({"keyword": "x", "location": "pune"}, page_no=2).split("?")[0].endswith("-2")
    assert "wfhType=2" in aj.search_url({"keyword": "plsql", "remote": True})


def test_pick_prefers_exact_then_partial():
    assert aj.pick(["10-15", "15-20", "20-25"], ["17.7", "15-20"]) == 1
    assert aj.pick(["Yes, I can", "No"], ["Yes"]) == 0
    assert aj.pick(["A", "B"], ["Z"]) is None
