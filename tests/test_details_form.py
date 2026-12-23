"""setup/details_form.py: the MY-DETAILS.txt form, its clean-up rules, and
reading skills from a CV. Runs on a copy of the template config only."""
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "setup"))
import details_form as df  # noqa: E402
import profile_wizard as pw  # noqa: E402


@pytest.mark.parametrize("kind,raw,want", [
    ("lakhs", "22 laks", "22"),
    ("lakhs", "17,70,000", "17.7"),
    ("lakhs", "9.5 LPA", "9.5"),
    ("days", "3 months", "90"),
    ("days", "immediate", "0"),
    ("days", "2 weeks", "14"),
    ("date", "7 feb 1999", "1999-02-07"),
    ("date", "07/02/1999", "1999-02-07"),
    ("date", "February 7th, 1999", "1999-02-07"),
    ("yesno", "y", "Yes"),
    ("yesno", "Nahi", "No"),
    ("yesno", "yes fine", "Yes"),
    ("phone", "+91 98765 43210", "9876543210"),
    ("years", "4 years 6 months", "4.5"),
    ("years", "5+ yrs", "5"),
    ("name", "priya sharma", "Priya Sharma"),
    ("title", "senior analyst at tcs", "Senior Analyst At TCS"),
    ("degree", "btech in computer engineering", "B.Tech in Computer Engineering"),
    ("sentence", "looking for growth", "Looking for growth."),
    ("serving", "no", "No"),
    ("skills", "pyhton, plsql, springboot, Python", "python, pl/sql, spring boot"),
    ("skillyears", "plsql 5 yr, unix 3 yrs, iics=1", "pl/sql=5, unix=3, iics=1"),
    ("words", "Data Engineer; ETL", "data engineer, etl"),
    ("cities", "bengaluru, wfh", "bangalore, bengaluru, remote"),
    ("nsearch", "sql developer in pune, etl developer @ remote", "sql developer@pune, etl developer@remote"),
    ("lsearch", "data analyst, data analyst @ remote", "data analyst, data analyst@remote"),
    ("geoid", "https://www.linkedin.com/jobs/search/?geoId=114806696&keywords=x", "114806696"),
    ("int15", "9", "5"),
])
def test_clean(kind, raw, want):
    assert df.clean(kind, raw)[0] == want


def test_spelling_fix_is_reported():
    value, notes = df.clean("city", "puen")
    assert value == "Pune" and notes and "puen" in notes[0]


@pytest.mark.parametrize("kind,raw", [
    ("phone", "12345"), ("date", "31/02/1999"), ("yesno", "maybe"), ("lakhs", "80000 per month"),
    ("skillyears", "java"), ("geoid", "pune"), ("days", "1 year"),
])
def test_clean_rejects(kind, raw):
    with pytest.raises(df.FormError):
        df.clean(kind, raw)


@pytest.fixture
def cfg_copy(tmp_path, monkeypatch):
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
    df.write_form(pw.load(), pw.FORM_FILE)
    return tmp_path


def edit_form(path, changes):
    text = df.read_text(path)
    for label, value in changes.items():
        text, n = re.subn(rf"(?m)^{re.escape(label)}:.*$", f"{label}: {value}", text)
        assert n == 1, label
    path.write_text(text, encoding="utf-8")


def test_form_round_trip(cfg_copy):
    edit_form(pw.FORM_FILE, {
        "Apply to Naukri jobs daily": "yes",
        "Full name": "test friend", "Mobile number": "098765 43210", "Date of birth": "20 may 1998",
        "Current city": "puen", "Expected CTC (lakhs)": "22 laks", "Notice period": "3 months",
        "Willing to relocate": "nahi", "Skills on my CV": "pyhton, plsql",
        "Years per skill": "plsql 5 yrs", "Naukri searches": "plsql developer in pune",
    })
    assert df.apply_form(pw.FORM_FILE) == 0
    p = json.loads((cfg_copy / "profile.json").read_text(encoding="utf-8"))
    n = json.loads((cfg_copy / "naukri" / "naukri.json").read_text(encoding="utf-8"))
    get = lambda frag: next(r for r in p["answers"] if frag in r["match"][0] and not r.get("_ex_company"))
    assert get("name")["text"] == "Test Friend"
    assert get("phone|mobile")["text"] == "9876543210"
    assert p["birth_date"] == "1998-05-20"
    assert get("current(ly)? location")["text"] == "Pune"
    assert get("expected .*(ctc")["text"] == "22"
    assert get("notice period")["text"] == "90"
    assert get("relocat")["text"] == "No"
    assert [pw.plain(s) for s in p["cv_skills"]] == ["python", "pl/sql"]
    assert list(p["skill_years"].values()) == [5]
    assert n["enabled"] is True and n["searches"] == [{"keyword": "plsql developer", "location": "pune"}]
    # the form now shows the cleaned values
    assert "Expected CTC (lakhs): 22" in df.read_text(pw.FORM_FILE).splitlines()


def test_untouched_form_changes_nothing(cfg_copy):
    assert df.apply_form(pw.FORM_FILE) == 0  # first save normalises the template once
    before = {f: (cfg_copy / f).read_bytes() for f in ("profile.json", "naukri/naukri.json", "linkedin/linkedin.json")}
    assert df.apply_form(pw.FORM_FILE) == 0
    assert all((cfg_copy / f).read_bytes() == b for f, b in before.items())


def test_bad_line_saves_nothing(cfg_copy, capsys):
    before = (cfg_copy / "profile.json").read_bytes()
    text = df.read_text(pw.FORM_FILE).replace("Full name:", "Ful name:")
    pw.FORM_FILE.write_text(text, encoding="utf-8")
    edit_form(pw.FORM_FILE, {"Mobile number": "12345"})
    assert df.apply_form(pw.FORM_FILE) == 2
    out = capsys.readouterr().out
    assert "Did you mean 'Full name'" in out and "Mobile number" in out
    assert (cfg_copy / "profile.json").read_bytes() == before


CV = ("Priya Sharma - Data Engineer. 4.5 years of IT experience in PL/SQL, Informatica IICS and "
      "Unix shell scripting. Built ETL pipelines on Snowflake and AWS; reports in Power BI. "
      "Tools: Git, Jira, Control-M. Let's go live with agile teams.") * 2


def make_docx(path, text):
    xml = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)


def make_pdf(path, text):
    """A one-page PDF with the text, built by hand (no extra libraries)."""
    words, lines, line = text.split(), [], ""
    for w in words:
        if len(line) + len(w) > 80:
            lines.append(line)
            line = ""
        line += w + " "
    lines.append(line)
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = "BT /F1 10 Tf 40 800 Td 14 TL " + " ".join(f"({esc(l)}) Tj T*" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    Path(path).write_bytes(out.encode("latin-1"))


@pytest.mark.parametrize("maker,name", [(make_docx, "My CV.docx"), (make_pdf, "My CV.pdf")])
def test_cv_skills_and_years(tmp_path, maker, name):
    maker(tmp_path / name, CV)
    cv = df.find_cv(tmp_path)
    assert cv.name == name
    text = df.cv_text(cv)
    found = df.cv_skills(text)
    for s in ("pl/sql", "informatica", "iics", "unix", "shell scripting", "etl", "snowflake", "aws",
              "power bi", "git", "jira", "control-m"):
        assert s in found, s
    assert "go" not in found and "agile" not in found  # ordinary words in a CV
    assert df.cv_years(text) == "4.5"


def test_form_adds_forgotten_skills_from_cv(cfg_copy, capsys):
    make_docx(pw.MY_DIR / "cv.docx", CV)
    edit_form(pw.FORM_FILE, {"Skills on my CV": "plsql", "Total experience (years)": ""})
    assert df.apply_form(pw.FORM_FILE) == 0
    p = json.loads((cfg_copy / "profile.json").read_text(encoding="utf-8"))
    skills = [pw.plain(s) for s in p["cv_skills"]]
    assert skills[0] == "pl/sql" and "snowflake" in skills and "power bi" in skills
    assert p["my_years"] == 4.5
    assert "added skills" in capsys.readouterr().out
    # the CV stays local: my-details/ is ignored by git
    assert "my-details/" in (ROOT / ".gitignore").read_text(encoding="utf-8")
