"""Personal values (phone, email, date of birth, age, salary) never reach the
Actions log, the run Summary or report.md. The bots still type the real
answers: only what is printed is hidden."""
import pytest

import answers
import apply_jobs as aj


@pytest.mark.parametrize("question,answer", [
    ("Mobile number", "9876543210"),
    ("What is your phone number?", "+91 9876543210"),
    ("Contact number", "9876543210"),
    ("Email address", "someone@example.com"),
    ("Date of birth", "1999-02-07"),
    ("What is your age?", "27"),
    ("What is your current CTC?", "17.7"),
    ("Expected salary (LPA)", "22"),
    ("Minimum acceptable package", "20"),
    ("Is 15 LPA acceptable?", "No"),
    ("Is a 20 lakh budget fine?", "Yes"),
    # the answer itself looks personal, whatever the question says
    ("Anything else we should know?", "Call me on 9876543210"),
    ("Reference", "write to someone@example.com"),
    ("When can you join?", "07-02-1999"),
])
def test_personal_values_hidden(question, answer):
    assert answers.shown(question, answer) == answers.HIDDEN


@pytest.mark.parametrize("question,answer", [
    ("What is your notice period?", "90"),
    ("How many years of experience do you have in PL/SQL?", "5"),
    ("Are you willing to relocate to Pune?", "Yes"),
    ("City", "Pune"),
    ("Rate your communication skills out of 10", "8"),
])
def test_ordinary_answers_shown(question, answer):
    assert answers.shown(question, answer) == answer


def test_report_hides_personal_answers(cfg, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(aj, "DRY_RUN", True)
    monkeypatch.setattr(aj, "QA_LOG", [("Job A", "Mobile number", "9876543210"),
                                      ("Job A", "What is your current CTC?", "17.7"),
                                      ("Job A", "Date of birth", "1999-02-07"),
                                      ("Job A", "Notice period", "90")])
    aj.write_report([], [], set())
    for text in ((tmp_path / "report.md").read_text(encoding="utf-8"),
                 summary.read_text(encoding="utf-8"), capsys.readouterr().out):
        assert "9876543210" not in text
        assert "17.7" not in text
        assert "1999-02-07" not in text
        assert "Mobile number -> **(hidden)**" in text
        assert "Notice period -> **90**" in text


def test_worked_out_age_is_hidden_in_log(cfg, capsys):
    q = "Is your age less than 35 years?"
    answers.INFERRED.discard(q)
    r = answers.find_answer(q)
    out = capsys.readouterr().out
    assert r["text"] == "Yes"  # the bot still answers
    assert "worked out" in out and "(hidden)" in out
    assert "27" not in out  # the reason (with the age) isn't printed either
