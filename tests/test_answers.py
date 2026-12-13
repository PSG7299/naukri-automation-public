"""Screening-question answers (apply_jobs.find_answer): never invent, follow
the configured rules, years per skill and total experience."""
import time

import pytest

import apply_jobs as aj


def text_of(q):
    r = aj.find_answer(q)
    return None if r is None else r.get("text")


@pytest.mark.parametrize("question,expected", [
    ("How many years of experience do you have in PL/SQL?", "5"),
    ("How many years of work experience do you have with SQL?", "5"),
    ("How many years of work experience do you have with Oracle Database?", "5"),
    ("How many years of experience in Unix shell scripting?", "3"),
    # specific products outside the stack: 0, even though they contain 'Oracle'/'SQL'
    ("How many years of work experience do you have with Oracle E-Business Suite?", "0"),
    ("How many years of work experience do you have with Transact-SQL (T-SQL)?", "0"),
    # unknown skills: default_skill_years (0), never the total
    ("How many years of work experience do you have with Azure Databricks?", "0"),
    ("How many years of experience do you have in Python?", "0"),
])
def test_years_per_skill(cfg, question, expected):
    assert text_of(question) == expected


@pytest.mark.parametrize("question", [
    "What is your total experience?",
    "How many years of experience do you have?",
    "How many years of experience do you have in the IT industry?",
    "How many years of total work experience do you have?",
])
def test_total_experience(cfg, question):
    assert text_of(question) == "5.5"


def test_rules_first_match_wins(cfg):
    assert text_of("Are you currently serving your notice?") == "No, not serving notice"
    assert text_of("What is your notice period?") == "90"
    assert text_of("What is your Official NP? or If serving what is LWD?") == "90"
    assert text_of("What is your current CTC?") == "17.7"


def test_unanswered_rule_returns_no_text(cfg):
    r = aj.find_answer("What is your gender?")
    assert r is not None and r["text"] is None  # caller skips the job


def test_unknown_question_returns_none(cfg):
    assert aj.find_answer("Please describe your favourite project in detail") is None


def test_age_is_computed_from_birth_date(cfg):
    t = time.localtime()
    expected = t.tm_year - 1999 - ((t.tm_mon, t.tm_mday) < (2, 7))
    assert text_of("What is your age?") == str(expected)
    assert text_of("Are you 18 years of age or older?") == "Yes"


def test_age_without_birth_date_is_unknown(cfg):
    cfg["birth_date"] = None
    assert text_of("What is your age?") is None


def test_yes_no_experience_rules(cfg):
    assert text_of("Have you worked with Oracle PL/SQL?") == "Yes"
    assert text_of("Do you have experience in Snowflake?") == "No"


def test_auto_yes_no_from_skill_years(cfg):
    cfg["auto_yes_no_from_skills"] = True
    assert text_of("Do you have hands-on experience with Unix?") == "Yes"
    assert text_of("Do you have experience with T-SQL?") == "No"
    assert text_of("Do you have experience in Kubernetes?") == "No"
