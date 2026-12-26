"""LinkedIn helpers that don't need a browser."""
import pytest

import linkedin_apply as li


def test_parse_card_variants():
    c = li.parse_card("Selected, PLSQL  (Verified job)\nPLSQL\nNuSummit\nNavi Mumbai (On-site)\nPosted 3 days ago")
    assert c == {"title": "PLSQL", "company": "NuSummit", "loc": "Navi Mumbai (On-site)", "applied": False}
    c = li.parse_card("FBS Data Engineer\nCapgemini\nPune Division (Hybrid)\nApplied 2 days ago")
    assert c["title"] == "FBS Data Engineer" and c["company"] == "Capgemini" and c["applied"] is True
    assert li.parse_card("") is None


def test_search_list_one_per_city_plus_remote(cfg):
    urls = [li.search_url(s) for s in li.search_list()]
    assert len(urls) == 3                                    # 2 cities + 1 remote search
    assert "geoId=111" in urls[0] and "geoId=222" in urls[1]
    assert "f_WT=2" in urls[2] and "geoId=102713980" in urls[2]
    assert all("f_AL=true" in u for u in urls)               # Easy Apply only


@pytest.mark.parametrize("q,ans,out", [
    ("How many years of work experience do you have with SQL?", "5.5", "5"),
    ("How many years of experience?", "5", "5"),
    ("What is your expected CTC?", "22", "22"),
    ("What is your notice period in days?", "90 days", "90 days"),
])
def test_year_answers_are_whole_numbers(q, ans, out):
    assert li.year_text(q, ans) == out


@pytest.mark.parametrize("jd,years", [
    ("We need 4+ years of experience in PL/SQL", 4),
    ("Experience: 8-12 years", 8),
    ("No experience mentioned", None),
])
def test_min_years(jd, years):
    assert li.min_years(jd) == years


def test_hidden_characters_do_not_stop_a_run_on_windows():
    """A zero-width space in a job title or question once ended the whole run."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    code = ("import sys; sys.path[:0] = ['linkedin', 'naukri']; import linkedin_apply as la; "
            "la.login_mode = lambda: print('SQL\\u200b Support \\U0001F680'); sys.argv = ['x', '--login']; la.main()")
    r = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True,
                       env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"})
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert "SQL\u200b Support \U0001F680" in r.stdout.decode("utf-8")
