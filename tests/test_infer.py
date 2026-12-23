"""infer.py: Yes/No answers worked out from saved facts. Uses a test profile
(notice 90 days, current CTC 17.7, expected 22, Pune, no relocation, B.Tech,
PL/SQL 5 years, total 5.5, born 1999-02-07, 82%)."""
import re

import pytest

import apply_jobs as aj
import infer

EXTRA_RULES = [
    {"match": [r"expected .*(ctc|salary)"], "text": "22", "choose": ["22"]},
    {"match": [r"current(ly)? location"], "text": "Pune", "choose": ["Pune"]},
    {"match": ["relocat"], "text": "No", "choose": ["No"]},
    {"match": [r"highest (qualification|education|degree)"], "text": "B.Tech in Electronics", "choose": ["B.Tech"]},
    {"match": [r"cgpa|percentage|marks"], "text": "82", "choose": ["82"]},
]


@pytest.fixture
def prof(cfg):
    cfg["answers"] = EXTRA_RULES + cfg["answers"]
    cfg["total_years_text"] = "5.5"
    return cfg


@pytest.mark.parametrize("q,want", [
    ("Can you join within 30 days?", "No"),
    ("Are you able to join within 3 months?", "Yes"),
    ("Is your notice period less than 60 days?", "No"),
    ("We need someone who can join within 30 days. Can you?", "No"),
    ("Is your current CTC above 20 LPA?", "No"),
    ("Is your current CTC more than 15 lakhs?", "Yes"),
    ("Is your expected CTC less than 25 LPA?", "Yes"),
    ("Our budget for this role is 25 LPA. Are you fine with it?", "Yes"),
    ("Our budget is 18 LPA, are you okay with that?", "No"),
    ("Do you have 5+ years of experience in PL/SQL?", "Yes"),
    ("Do you have 8 years of PL/SQL experience?", "No"),
    ("Do you have at least 3 years of experience in Unix?", "Yes"),
    ("Do you have 3+ years of relevant experience in Golang?", "No"),   # not in skills: 0 years
    ("Do you have more than 4 years of total experience?", "Yes"),
    ("Do you have 10+ years of overall experience?", "No"),
    ("Are you below 30 years of age?", "Yes"),
    ("Did you score more than 60% in graduation?", "Yes"),
    ("Do you have above 85% in graduation?", "No"),
    ("Are you currently residing in Pune?", "Yes"),
    ("Are you currently residing in Bangalore?", "No"),
    ("Are you currently residing in Pune or willing to relocate to Pune?", "Yes"),
    ("Are you based in Hyderabad or willing to relocate to Hyderabad?", "No"),
    ("Are you comfortable working from our Pune office?", "Yes"),
    ("Are you comfortable to work from Chennai office?", "No"),
    ("Are you willing to work from Pune or Bangalore?", "Yes"),
    ("Do you have a B.Tech degree?", "Yes"),
    ("Do you have a Master's degree?", "No"),
    ("Are you a graduate?", "Yes"),
    ("Do you have a BE/B.Tech or equivalent degree?", "Yes"),
])
def test_worked_out(prof, q, want):
    r = aj.find_answer(q)
    assert r["text"] == want and r["_why"], (q, r)


@pytest.mark.parametrize("q", [
    "What is your notice period?",                 # not a yes/no question: saved answer, no inference
    "Is your CTC 20 LPA?",                         # no comparison word
    "Do you know Spanish?",                        # no fact to work from
    "Are you willing to travel?",
])
def test_not_worked_out(prof, q):
    r = infer.infer(q, prof, aj.rule_answer)
    assert r is None


def test_missing_fact_means_no_answer(cfg):
    """Without a saved city or expected CTC nothing is worked out (never guessed)."""
    assert infer.infer("Are you currently residing in Bangalore?", cfg, aj.rule_answer) is None
    assert infer.infer("Our budget is 18 LPA, are you okay with that?", cfg, aj.rule_answer) is None


def test_saved_answer_for_this_question_wins(prof):
    prof["answers"].insert(0, {"match": [r"join\W+within\W+30\W+days"], "text": "Yes", "choose": ["Yes"],
                               "_question": "Can you join within 30 days?"})
    assert aj.find_answer("Can you join within 30 days?")["text"] == "Yes"


def test_can_be_turned_off(prof):
    prof["infer_answers"] = False
    r = aj.find_answer("Can you join within 30 days?")
    assert r is None or "_why" not in r


def test_only_real_places_count_as_locations(prof):
    """'work in the country which you are applying' is not a city: left to the saved rules."""
    for q in ["Are you legally authorized to work in the country which you are applying?",
              "Are you willing to work in the UK?"]:
        assert infer.infer(q, prof, aj.rule_answer) is None


def test_resigned_follows_serving_notice(prof):
    assert aj.find_answer("NOTICE PERIOD? have you resigned")["text"] == "No"   # test profile: not serving


@pytest.mark.parametrize("q,want", [
    ("Have you worked on Oracle PL/SQL?", "Yes"),                     # 5 years
    ("Have you personally built integrations on Oracle EBS?", "No"),  # e-business: 0 years
    ("Have you used Unix?", "Yes"),
])
def test_have_you_worked_with_a_listed_skill(prof, q, want):
    assert aj.find_answer(q)["text"] == want


def test_unlisted_skill_or_certification_is_not_worked_out(prof):
    for q in ["Have you worked on Kubernetes?", "Have you done an Oracle certification?"]:
        assert infer.infer(q, prof, aj.rule_answer) is None


@pytest.mark.parametrize("q,want", [("Are you currently based out in Pune?", "Yes"), ("Are you based out of Bangalore?", "No")])
def test_based_out_in(prof, q, want):
    assert aj.find_answer(q)["text"] == want


@pytest.mark.parametrize("q", ["City", "Current city", "Location"])
def test_bare_city_box_is_current_location(prof, q):
    assert aj.find_answer(q)["text"] == "Pune"


def _marks(tenth, twelfth, grad=82.0):
    return type("F", (), {"percentage": lambda self: grad, "school_marks": lambda self, w: {"10th": tenth, "12th": twelfth}[w]})()


def test_marks_questions_use_the_marks_they_ask_for():
    import infer
    f = _marks(86.0, 70.0)
    ask = lambda q, who=f: (infer.percentage_answer(q, who) or {}).get("text")
    assert ask("do you have more than 60% in graduation?") == "Yes" and ask("do you have more than 85% in b.tech?") == "No"
    assert ask("do you have above 80% in 10th?") == "Yes" and ask("is your hsc percentage above 80%?") == "No"
    assert ask("do you have 60% or above throughout academics?") == "Yes"
    assert ask("60% throughout 10th, 12th and graduation?") == "Yes" and ask("75% throughout 10th, 12th and graduation?") == "No"
    assert ask("do you have above 60% in 10th, 12th/diploma and graduation?") == "Yes"
    assert ask("do you have above 80% in 10th or 12th?") is None              # one passes, one doesn't
    for q in ("do you have above 60% in diploma?", "above 60% in post graduation?", "above 60% in all semesters?"):
        assert ask(q) is None, q


def test_short_marks_questions(cfg):
    import infer
    facts = {"graduation": "82", "10th": "86", "12th": "70"}
    rules = lambda q: next(({"text": v} for k, v in facts.items() if k in q), None)
    ask = lambda q: (infer.infer(q, cfg, rules) or {}).get("text")
    assert ask("60% throughout 10th, 12th and graduation?") == "Yes" and ask("Minimum 75% throughout academics") == "No"
    assert ask("Graduation marks above 70%?") == "Yes"
    assert ask("What is your 10th percentage?") is None and ask("10th percentage (above 60% only)") is None


def test_missing_school_marks_are_never_guessed_from_graduation():
    import infer
    f = _marks(None, None)
    for q in ("do you have above 60% in 10th?", "do you have above 60% in 10th and 12th?", "do you have 60% or above throughout academics?",
              "do you have above 60% marks in class 12?"):
        assert infer.percentage_answer(q, f) is None, q


def test_a_general_marks_rule_answers_only_for_graduation(cfg):
    import answers
    cfg["answers"].append({"match": ["cgpa|percentage|marks"], "text": "75"})   # as in the template
    assert answers.find_answer("Graduation percentage")["text"] == "75"
    assert answers.find_answer("10th percentage") is None and answers.find_answer("Diploma marks") is None
    cfg["answers"].insert(0, {"match": ["10th.*percentage"], "text": "90"})
    assert answers.find_answer("10th percentage")["text"] == "90"


def test_cgpa_out_of_ten_is_not_a_self_rating(cfg):
    import answers
    cfg["self_ratings"] = {"soft_skills": 8, "skills": {}, "other_tech": 5}
    assert answers.rating_answer("CGPA out of 10") is None
    assert answers.rating_answer("Rate your Python skills out of 10")["text"] == "5"
