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


# ---------- Yes/No worked out from saved facts (never guessed) ----------
YN = ["Yes", "No"]


@pytest.mark.parametrize("q,wanted,want", [
    ("exp in CP4D?", ["0", "0-1", "less than 1"], "No"),                        # 0 years -> No
    ("Do you have experience in Unix?", ["3", "3"], "Yes"),                      # 3 years -> Yes
    ("Are you currently residing in Pune or willing to relocate to Pune?", ["Pune"], "Yes"),
    ("Is Accenture your current employer?", ["Accenture"], "Yes"),
])
def test_yes_no_from_facts(q, wanted, want):
    assert YN[aj.pick(YN, wanted, q)] == want


@pytest.mark.parametrize("q,wanted", [
    ("Is your current CTC above 20 LPA?", ["17.7", "15-20", "above 15"]),       # salary numbers: no inference
    ("Can you join within 30 days?", ["90", "90 days", "3 months"]),            # notice numbers: no inference
    ("Are you currently residing in Bangalore?", ["Pune"]),                     # fact not in the question
    ("Pick your city", ["Pune"]),                                               # options aren't Yes/No
])
def test_no_inference_without_a_fact(q, wanted):
    opts = YN if q != "Pick your city" else ["Mumbai", "Delhi"]
    assert aj.pick(opts, wanted, q) is None


@pytest.mark.parametrize("wanted,opts,want", [
    ("1", ["Less than 1 year", "1-2 years", "3+ years"], "1-2 years"),       # '1' must not pick 'Less than 1'
    ("5", ["Less than 3 years", "3–5 years", "More than 5 years"], "3–5 years"),
    ("5.5", ["0-2", "3-5", "5-8", "8+"], "5-8"),
    ("9", ["0-2", "3-5", "5-8", "8+"], "8+"),
    ("0", ["Less than 1 year", "1-2 years"], "Less than 1 year"),
])
def test_years_pick_the_matching_range(wanted, opts, want):
    assert opts[aj.pick(opts, [wanted], "How many years of experience do you have in X?")] == want


@pytest.mark.parametrize("q,want", [
    ("Please select your total additional months of experience:", "6"),   # 5.5 years = 5 years + 6 months
    ("Total experience in months", "66"),
])
def test_experience_in_months(cfg, q, want):
    cfg["total_years_text"] = "5.5"
    assert aj.find_answer(q)["text"] == want


RATINGS = {"soft_skills": 8, "skills": {r"pl\s*/?\s*sql|plsql": 8}, "other_tech": 5}


@pytest.mark.parametrize("q,want", [
    ("how much you will rate communication out of 10?", "8"),
    ("Rate your analytical skills on a scale of 1-5", "4"),
    ("How much will you rate yourself in PL/SQL?", "8"),
    ("Rate yourself in PL/SQL out of 100", "80"),
    ("How would you rate your Python skills (1-10)?", "5"),
    ("Rate your proficiency in Snowflake out of 5", "3"),      # 2.5 rounded up
])
def test_self_ratings(cfg, q, want):
    cfg["self_ratings"] = RATINGS
    assert aj.find_answer(q)["text"] == want


def test_self_rating_words(cfg):
    cfg["self_ratings"] = RATINGS
    levels = ["Beginner", "Intermediate", "Advanced", "Expert"]
    for q, want in [("Rate your knowledge of Informatica", "Intermediate"), ("Rate your English communication", "Advanced")]:
        r = aj.find_answer(q)
        assert levels[aj.pick(levels, r["choose"], q)] == want


def test_no_self_ratings_set_up_means_unanswered(cfg):
    import answers
    cfg.pop("self_ratings", None)
    assert answers.rating_answer("Rate yourself in PL/SQL out of 10") is None


@pytest.mark.parametrize("wanted,opts,want", [
    ("17.7", ["Select an option"] + [str(i) for i in range(1, 41)], "17"),   # never overstated
    ("90", ["0", "15", "30", "45", "60", "90+"], "90+"),
    ("5", ["1", "5", "15"], "5"),                                            # exact, not '15'
])
def test_number_dropdowns(wanted, opts, want):
    assert opts[aj.pick(opts, [wanted], "Pick one")] == want


@pytest.mark.parametrize("question,expected", [
    # the skill stands before "experience": its own years, never the total
    ("How many years of Sales experience do you currently have?", "0"),
    ("How many years of Java experience do you currently have?", "0"),
    ("How many years of Java experience do you have in the IT industry?", "0"),
    ("How many years of Java Development do you have?", "0"),
    ("How many years of total Java experience do you have?", "0"),
    ("How many years of Oracle experience do you currently have?", "5"),
    ("How many years of Unix shell scripting experience do you have?", "3"),
    ("How many years of Oracle experience do you have in banking?", "0"),
    # still the total
    ("How many years of experience do you have?", "5.5"),
    ("How many years of work experience do you have?", "5.5"),
    ("How many years of relevant experience do you have?", "5.5"),
    ("How many years of total IT experience do you currently have?", "5.5"),
    ("How many years of full-time professional experience do you have?", "5.5"),
    ("How many years of experience do you have in total?", "5.5"),
    ("How many years of experience do you have in the IT industry?", "5.5"),
])
def test_years_when_the_skill_comes_first(cfg, question, expected):
    assert text_of(question) == expected


def test_location_city_box_is_the_current_location(cfg):
    cfg["answers"].append({"match": ["current(ly)? location"], "text": "Pune", "choose": ["Pune"]})
    assert text_of("Location (city)") == text_of("City") == "Pune"
