"""LinkedIn (3.7): 'years required' read from job descriptions, and the lock
that keeps two Chrome windows off the bot's profile."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import linkedin_apply as la

HERE = Path(la.__file__).resolve().parent


@pytest.mark.parametrize("jd,want", [
    ("We have been serving clients for 25 years. Looking for 3-5 years of experience in PL/SQL.", 3),
    ("Experience: 4 - 6 Years\nSkills: Oracle, Unix", 4),
    ("Minimum five years of experience in data engineering.", 5),
    ("8+ years of overall experience, with 3+ years in Snowflake.", 8),
    ("Required: 4+ years experience in SQL. Preferred: 10+ years in banking domain.", 4),
    ("Founded 30 years ago, we are a leader in fintech. 2+ yrs exp in ETL.", 2),
    ("5+ years of relevant experience in Informatica; Snowflake is nice to have.", 5),
    ("Great culture, 3 days work from office, 2 years warranty on laptops.", None),
    ("Must have 6 years hands-on with Oracle PL/SQL", 6),
    ("Total experience of 7 to 10 years", 7),
    ("Job for freshers and candidates with 0-2 years experience", 0),
    ("A company with 100 years of history", None),
])
def test_min_years(jd, want):
    assert la.min_years(jd) == want


@pytest.mark.parametrize("title,want", [
    ("PL/SQL Developer (8+ years experience)", 8), ("Oracle Developer - 8+ years", 8), ("Senior Developer | 8-12 Yrs", 8),
    ("PL/SQL Developer 5+ years", 5), ("SQL Developer", None), ("Developer at a firm 25 years in business", None), ("", None)])
def test_years_in_a_job_title(title, want):
    assert la.title_years(title) == want


HOLDER = """
import sys, time
sys.path[:0] = {paths!r}
import linkedin_apply as la
la.lock_profile()
print("locked", flush=True)
time.sleep(60)
"""


def test_profile_lock_blocks_a_second_user_and_frees_itself(tmp_path, monkeypatch):
    profile = tmp_path / "linkedin-profile"
    env = dict(os.environ, LINKEDIN_PROFILE_DIR=str(profile))
    paths = [str(HERE), str(HERE.parent / "naukri")]
    holder = subprocess.Popen([sys.executable, "-c", HOLDER.format(paths=paths)],
                              env=env, stdout=subprocess.PIPE, text=True, cwd=str(HERE))
    try:
        assert holder.stdout.readline().strip() == "locked"
        monkeypatch.setattr(la, "PROFILE", profile)
        monkeypatch.setattr(la, "_LOCK", None)
        with pytest.raises(la.ProfileBusy):
            la.lock_profile()
    finally:
        holder.kill()
        holder.wait()
    time.sleep(0.5)  # the OS releases the lock when the process ends (also after a crash)
    la.lock_profile()
    assert la._LOCK is not None
    la._LOCK.close()
    monkeypatch.setattr(la, "_LOCK", None)
