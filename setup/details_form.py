"""Fill in your details in a plain text form instead of answering questions
one by one, then turn the form into profile.json, naukri/naukri.json and
linkedin/linkedin.json.

  python setup/profile_wizard.py form             write my-details/MY-DETAILS.txt (pre-filled) if it isn't there
  python setup/profile_wizard.py form-read [file] check it, fix the format, save the JSON files

The form uses the same rules as the question-by-question wizard
(profile_wizard.details); this file only reads, cleans and writes the form:
numbers, dates, yes/no, notice periods, salary, phone numbers, and the
spelling of common cities and skills. Anything it can't understand is listed
with its line number and nothing is saved until it's fixed.

Your CV (PDF or Word) goes in the same my-details folder. When the form is
read, skills found in the CV that the form doesn't list are added (and total
experience, if the form leaves it empty), so jobs are matched against the CV
even if something was forgotten. Every addition is printed. The CV itself never
leaves this PC: my-details/ is in .gitignore; only the JSON files are pushed.
"""
import copy
import datetime as dt
import difflib
import re
import zipfile
from pathlib import Path

import profile_wizard as pw


class FormError(Exception):
    pass


# Question in profile_wizard.details() -> (label in the form, kind, help line)
FIELDS = {
    "Full name": ("Full name", "name", "e.g. Priya Sharma"),
    "Mobile number": ("Mobile number", "phone", "10 digits, e.g. 9876543210"),
    "Date of birth": ("Date of birth", "date", "any format, e.g. 20 May 1998 or 20/05/1998"),
    "Current city": ("Current city", "city", "e.g. Pune"),
    "LinkedIn profile URL": ("LinkedIn profile URL", "url", "e.g. linkedin.com/in/priya-sharma"),
    "Gender": ("Gender", "gender", "Male / Female, or leave empty (jobs that require it are then skipped)"),
    "Total experience in years": ("Total experience (years)", "years", "e.g. 3.5 or 3 years 6 months"),
    "Current company": ("Current company", "title", "e.g. Infosys"),
    "Current designation": ("Current designation", "title", "e.g. Senior Software Engineer"),
    "Currently employed?": ("Currently employed", "yesno", "yes / no"),
    "Highest qualification": ("Highest qualification", "degree", "e.g. B.Tech in Computer Engineering"),
    "Graduation year": ("Graduation year", "year", "e.g. 2020"),
    "Graduation percentage": ("Graduation percentage or CGPA", "percent", "e.g. 72 or 8.1"),
    "Reason for job change (one sentence)": ("Reason for job change", "sentence", "one sentence, e.g. Looking for better growth"),
    "Current CTC": ("Current CTC (lakhs per year)", "lakhs", "e.g. 9.5 (or 9,50,000)"),
    "Fixed part of current CTC": ("Fixed part of current CTC (lakhs)", "lakhs", "e.g. 8"),
    "Expected CTC": ("Expected CTC (lakhs)", "lakhs", "e.g. 14"),
    "Notice period in days": ("Notice period", "days", "e.g. 30 days, 2 months, immediate"),
    "Can you join immediately?": ("Can join immediately", "yesno", "yes / no"),
    "Serving notice? (No, or e.g. 'Yes, last working day 31/01/2027')":
        ("Serving notice now", "serving", "No, or e.g. Yes, last working day 31/01/2027"),
    "Willing to relocate?": ("Willing to relocate", "yesno", "yes / no"),
    "OK with work from office / hybrid?": ("OK with work from office / hybrid", "yesno", "yes / no"),
    "OK with contract / C2H roles?": ("OK with contract / C2H roles", "yesno", "yes / no"),
    "OK with general / day shift?": ("OK with general / day shift", "yesno", "yes / no"),
    "OK with night / rotational / US-hours shifts?": ("OK with night / rotational shifts", "yesno", "yes / no"),
    "Companies you worked at BEFORE your current job, comma separated (Enter = none)":
        ("Previous companies (before current job)", "companies", "comma separated; empty if none"),
    "All technical skills on your CV, comma separated":
        ("Skills on my CV", "skills", "comma separated, e.g. java, spring boot, sql, git"),
    "Years per skill": ("Years per skill", "skillyears", "e.g. java 3, spring boot 2, sql 3  (skills not listed count as 0)"),
    "Words a job title must contain, comma separated":
        ("Job title must contain one of", "words", "comma separated, e.g. java, backend"),
    "Words that rule a job out, comma separated": ("Skip jobs whose title has", "words", "comma separated, e.g. manager, sales"),
    "Cities you accept (add 'remote' for remote jobs)": ("Cities I accept", "cities", "comma separated; add remote for remote jobs"),
    "Companies never to apply to, comma separated": ("Companies to skip", "words", "comma separated, e.g. your current employer"),
    "Words in a job description that rule it out, comma separated":
        ("Skip jobs whose description mentions", "words", "comma separated, e.g. bond, rotational shifts, contract to hire"),
    "Naukri searches": ("Naukri searches", "nsearch", "keyword @ city, comma separated, e.g. java developer @ pune, java developer @ remote"),
    "LinkedIn city id (geoId)": ("LinkedIn city id", "geoid",
                                 "search jobs on LinkedIn in your city and paste the address (or the number after geoId=)"),
    "LinkedIn searches": ("LinkedIn searches", "lsearch", "comma separated, add @ remote for remote, e.g. java developer, java developer @ remote"),
    "Max LinkedIn applications per day": ("LinkedIn applications per day", "int15", "1 to 5"),
}
PARTS = [("naukri", "refresh_enabled", "Refresh my Naukri profile 3 times a day"),
         ("naukri", "enabled", "Apply to Naukri jobs daily"),
         ("linkedin", "enabled", "Apply to LinkedIn Easy Apply jobs daily (runs on this PC)")]

HEADER = """\
# ====================================================================
#  MY DETAILS for the Job Bot
#  - Write your answer after the colon on each line. Don't change the
#    text before the colon. Lines starting with # are help.
#  - Leave an answer empty if the bot should NOT answer that question:
#    jobs that ask it are skipped and listed in the daily report.
#  - Any format is fine: "22 lakhs", "3 months", "7 feb 1999", "y".
#    The bot tidies it up and fixes common spellings of cities and skills.
#  - Save (Ctrl+S, on a Mac Cmd+S) and close the editor when you're done.
# ====================================================================
"""

# ---------------------------------------------------------------- vocabulary
CITY_ALIASES = {"bengaluru": "bangalore", "banglore": "bangalore", "bangaluru": "bangalore",
                "gurugram": "gurgaon", "bombay": "mumbai", "madras": "chennai", "poona": "pune",
                "trivandrum": "thiruvananthapuram", "vizag": "visakhapatnam", "delhi ncr": "delhi",
                "ncr": "delhi", "new delhi": "delhi", "wfh": "remote", "work from home": "remote"}
# job ads use either name: accepting one city accepts both
CITY_TWINS = {"bangalore": "bengaluru", "gurgaon": "gurugram", "thiruvananthapuram": "trivandrum"}
CITIES = sorted({"pune", "mumbai", "navi mumbai", "thane", "bangalore", "hyderabad", "chennai", "delhi",
                 "noida", "greater noida", "gurgaon", "kolkata", "ahmedabad", "jaipur", "chandigarh", "mohali",
                 "indore", "nagpur", "nashik", "kochi", "coimbatore", "thiruvananthapuram", "mysore",
                 "vadodara", "surat", "lucknow", "bhubaneswar", "visakhapatnam", "mangalore", "goa",
                 "aurangabad", "kolhapur", "bhopal", "patna", "ranchi", "remote"})
SKILL_ALIASES = {"plsql": "pl/sql", "pl sql": "pl/sql", "pl-sql": "pl/sql", "tsql": "t-sql", "t sql": "t-sql",
                 "springboot": "spring boot", "nodejs": "node.js", "node js": "node.js", "node": "node.js",
                 "reactjs": "react", "react js": "react", "angularjs": "angular", "dotnet": ".net",
                 "dot net": ".net", "asp.net": ".net", "csharp": "c#", "c sharp": "c#", "cpp": "c++",
                 "powerbi": "power bi", "k8s": "kubernetes", "js": "javascript", "postgres": "postgresql",
                 "ms sql": "sql server", "mssql": "sql server", "ms excel": "excel", "advanced excel": "excel",
                 "ml": "machine learning", "py": "python", "golang": "go", "unix shell": "shell scripting",
                 "shell script": "shell scripting", "github": "git", "restful api": "rest api", "rest apis": "rest api",
                 "adf": "azure data factory", "gcp": "google cloud", "aws cloud": "aws"}
SKILLS = sorted({
    "python", "java", "javascript", "typescript", "sql", "pl/sql", "t-sql", "mysql", "postgresql", "oracle",
    "sql server", "mongodb", "unix", "linux", "shell scripting", "bash", "informatica", "iics", "etl",
    "power bi", "tableau", "excel", "aws", "azure", "google cloud", "docker", "kubernetes", "jenkins", "git",
    "spring boot", "spring", "hibernate", "react", "angular", "node.js", ".net", "c#", "c++", "go", "kotlin",
    "swift", "html", "css", "rest api", "microservices", "kafka", "spark", "pyspark", "hadoop", "hive",
    "snowflake", "databricks", "airflow", "data warehousing", "data modeling", "sap", "salesforce",
    "servicenow", "selenium", "jira", "agile", "devops", "terraform", "ansible", "machine learning",
    "deep learning", "pandas", "numpy", "django", "flask", "fastapi", "redis", "elasticsearch", "graphql",
    "php", "laravel", "ruby", "scala", "matlab", "ssis", "ssrs", "azure data factory", "synapse",
    "bigquery", "redshift", "dbt", "looker", "qlik", "alteryx", "sas", "oracle ebs", "oic", "mulesoft",
    "pega", "uipath", "rpa", "manual testing", "automation testing", "cucumber", "postman", "itil",
    "incident management", "vba", "power automate", "power apps", "sharepoint", "dynamics 365",
    "networking", "cyber security", "data analysis", "statistics", "control-m", "autosys", "toad",
    "sql developer", "data migration", "performance tuning", "unix scripting", "perl", "cobol"})
ACRONYMS = {"tcs", "ibm", "hcl", "ey", "pwc", "kpmg", "ltts", "sap", "it", "hr", "qa", "bi", "ui", "ux",
            "ai", "ml", "sde", "cgi", "dxc", "ntt", "lti", "bny", "ubs", "hsbc", "jp", "uk", "us", "llp",
            "etl", "sql", "dba", "erp", "crm", "mis", "gcc", "ii", "iii", "iv"}
DEGREES = [(r"\bb\.?\s?tech\b", "B.Tech"), (r"\bm\.?\s?tech\b", "M.Tech"), (r"\bb\.?\s?e\b\.?", "B.E."),
           (r"\bm\.?\s?e\b\.?", "M.E."), (r"\bb\.?\s?sc\b", "B.Sc"), (r"\bm\.?\s?sc\b", "M.Sc"),
           (r"\bb\.?\s?com\b", "B.Com"), (r"\bm\.?\s?com\b", "M.Com"), (r"\bbca\b", "BCA"), (r"\bmca\b", "MCA"),
           (r"\bmba\b", "MBA"), (r"\bpgdm\b", "PGDM"), (r"\bb\.?\s?a\b\.?", "B.A."), (r"\bph\.?\s?d\b", "PhD")]
YES = {"y", "yes", "yeah", "yep", "ya", "yup", "ok", "okay", "sure", "fine", "true", "haan", "ha", "han", "1"}
NO = {"n", "no", "nope", "nah", "false", "nahi", "na", "not", "0"}
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def tidy(s):
    return re.sub(r"\s+", " ", str(s)).strip(" \t,;")


def split_list(s):
    out, seen = [], set()
    for part in re.split(r"[,;\n]+", s):
        part = tidy(part)
        if part and part.lower() not in seen:
            seen.add(part.lower())
            out.append(part)
    return out


def number(s, what):
    m = re.search(r"\d+(?:\.\d+)?", s.replace(",", ""))
    if not m:
        raise FormError(f"write {what} as a number")
    return float(m.group())


def fmt(x):
    return f"{round(x, 2):g}"


def closest(word, vocab, aliases, cutoff):
    """(fixed word, note). Exact or alias hits are silent; spelling fixes get a note."""
    w = tidy(word).lower()
    if w in aliases:
        return aliases[w], None
    if w in vocab:
        return w, None
    if len(w) >= 4:
        known = list(vocab) + list(aliases)
        # swapped letters ('puen', 'pyhton') score low in difflib, so check those first
        hit = [k for k in known if len(k) == len(w) and sorted(k) == sorted(w)
               and sum(a != b for a, b in zip(k, w)) == 2]
        hit = hit or difflib.get_close_matches(w, known, n=1, cutoff=cutoff)
        if hit:
            fixed = aliases.get(hit[0], hit[0])
            return fixed, f"'{word.strip()}' -> '{fixed}'"
    return w, None


def nice_case(s):
    """Title-case text typed all in lower or upper case; keep TCS, IBM, SQL... in capitals."""
    if s != s.lower() and s != s.upper():
        return s
    return " ".join(w.upper() if w.lower() in ACRONYMS else w[:1].upper() + w[1:].lower() for w in s.split(" "))


# ---------------------------------------------------------------- cleaners
def clean(kind, raw_value):
    """Returns (value for the wizard, [notes]). Raises FormError if it can't be understood."""
    s = tidy(raw_value)
    notes = []
    if kind == "yesno":
        w = re.findall(r"[a-z0-9]+", s.lower())
        if w and w[0] in YES:
            return "Yes", notes
        if w and w[0] in NO:
            return "No", notes
        raise FormError("write yes or no")
    if kind == "gender":
        w = s.lower().strip(" .")
        if w in ("m", "male", "man", "boy"):
            return "Male", notes
        if w in ("f", "female", "woman", "girl"):
            return "Female", notes
        return nice_case(s), notes
    if kind == "name":
        v = nice_case(s)
        if re.search(r"\d", v):
            raise FormError("a name shouldn't contain numbers")
        return v, notes
    if kind == "title":
        return nice_case(s), notes
    if kind == "phone":
        d = re.sub(r"\D", "", s)
        if len(d) == 12 and d.startswith("91"):
            d = d[2:]
        elif len(d) == 11 and d.startswith("0"):
            d = d[1:]
        if not re.fullmatch(r"[6-9]\d{9}", d):
            raise FormError("write a 10-digit Indian mobile number")
        return d, notes
    if kind == "date":
        return parse_date(s), notes
    if kind == "city":
        v, note = closest(s, CITIES, CITY_ALIASES, 0.8)
        return nice_case(v), [note] if note else notes
    if kind == "url":
        v = s.split()[0]
        if not v.lower().startswith("http"):
            v = "https://" + (v if v.lower().startswith("www.") else "www." + v)
        if "linkedin.com/in/" not in v.lower():
            notes.append("doesn't look like a LinkedIn profile link (linkedin.com/in/...)")
        return v, notes
    if kind == "years":
        return fmt(parse_years(s)), notes
    if kind == "lakhs":
        return fmt(parse_lakhs(s, notes)), notes
    if kind == "days":
        return str(parse_days(s, notes)), notes
    if kind == "year":
        m = re.search(r"\b(19[89]\d|20[0-3]\d)\b", s)
        if not m:
            raise FormError("write a 4-digit year, e.g. 2020")
        return m.group(1), notes
    if kind == "percent":
        x = number(s, "the percentage")
        if x > 100:
            raise FormError("a percentage can't be over 100")
        if x <= 10:
            notes.append(f"{fmt(x)} looks like a CGPA out of 10; kept as is")
        return fmt(x), notes
    if kind == "degree":
        v = s
        for rx, rep in DEGREES:
            v = re.sub(rx, rep, v, flags=re.I)
        v = " ".join(w if w in [r for _, r in DEGREES] else (w if w != w.lower() else w.capitalize() if w not in ("in", "of", "and") else w)
                     for w in v.split(" "))
        return v, notes
    if kind == "sentence":
        v = s[:1].upper() + s[1:]
        return (v if v.endswith((".", "!", "?")) else v + "."), notes
    if kind == "serving":
        w = s.lower().split()
        if w and w[0].strip(".,") in NO:
            return "No", notes
        if w and w[0].strip(".,") in YES:
            rest = s[re.match(r"\s*\w+", s).end():].strip()
            return "Yes" + (", " + rest.lstrip(",;:- ") if rest.lstrip(",;:- ") else ""), notes
        return s[:1].upper() + s[1:], notes
    if kind == "companies":
        return ", ".join(nice_case(c) for c in split_list(s)), notes
    if kind == "skills":
        out = []
        for item in split_list(s):
            v, note = closest(item, SKILLS, SKILL_ALIASES, 0.85)
            if note:
                notes.append(note)
            if v not in out:
                out.append(v)
        return ", ".join(out), notes
    if kind == "skillyears":
        out = []
        for item in split_list(s):
            m = re.fullmatch(r"(.+?)\s*[:=\-]?\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:y|yr|yrs|year|years)?\.?", item, re.I)
            if not m:
                raise FormError(f"'{item}': write skill and years, e.g. java 3")
            v, note = closest(m.group(1), SKILLS, SKILL_ALIASES, 0.85)
            if note:
                notes.append(note)
            out.append(f"{v}={fmt(float(m.group(2)))}")
        return ", ".join(out), notes
    if kind == "words":
        return ", ".join(w.lower() for w in split_list(s)), notes
    if kind == "cities":
        out = []
        for item in split_list(s):
            v, note = closest(item, CITIES, CITY_ALIASES, 0.8)
            if note:
                notes.append(note)
            for c in (v, CITY_TWINS.get(v)):
                if c and c not in out:
                    out.append(c)
        return ", ".join(out), notes
    if kind == "nsearch":
        out = []
        for item in split_list(s):
            kw, city = split_search(item)
            if not city:
                notes.append(f"'{item}' has no city, so it searches remote jobs (add @ city for a city)")
                city = "remote"
            v, note = closest(city, CITIES, CITY_ALIASES, 0.8)
            if note:
                notes.append(note)
            out.append(f"{kw}@{v}")
        return ", ".join(out), notes
    if kind == "lsearch":
        out = []
        for item in split_list(s):
            kw, city = split_search(item)
            if city and closest(city, CITIES, CITY_ALIASES, 0.8)[0] == "remote":
                out.append(f"{kw}@remote")
            else:
                if city:
                    notes.append(f"'{item}': LinkedIn searches the city in 'LinkedIn city id', so the city was dropped")
                out.append(kw)
        return ", ".join(out), notes
    if kind == "geoid":  # one city id, or several separated by commas
        ids = re.findall(r"geoid=(\d+)", s, re.I) or re.findall(r"\b(\d{5,})\b", s)
        if not ids:
            raise FormError("paste the number after geoId= (or the whole LinkedIn jobs address)")
        return ",".join(dict.fromkeys(ids)), notes
    if kind == "int15":
        x = int(number(s, "a number from 1 to 5"))
        if not 1 <= x <= 5:
            notes.append(f"{x} changed to {max(1, min(5, x))} (LinkedIn bans bots that apply a lot)")
        return str(max(1, min(5, x))), notes
    return s, notes  # plain text


def split_search(item):
    """'java developer @ pune' / 'java developer in pune' / 'java developer - remote' -> (keyword, city)."""
    if "@" in item:
        kw, _, city = item.partition("@")
        return tidy(kw).lower(), tidy(city).lower()
    m = re.fullmatch(r"(.+?)\s+(?:in|at|-|\()\s*([a-z ]+?)\)?", item, re.I)
    if m and closest(m.group(2), CITIES, CITY_ALIASES, 0.8)[0] in CITIES:
        return tidy(m.group(1)).lower(), m.group(2).lower()
    return tidy(item).lower(), ""


def parse_date(s):
    t = s.lower().replace(",", " ")
    t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", t)
    y = m = d = None
    if re.fullmatch(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", t.strip()):
        y, m, d = map(int, re.split(r"[-/.]", t.strip()))
    elif re.fullmatch(r"\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}", t.strip()):
        d, m, y = map(int, re.split(r"[-/.]", t.strip()))  # Indian order: day first
    else:
        mon = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", t)
        nums = re.findall(r"\d+", t)
        if mon and len(nums) == 2:
            m = MONTHS[mon.group(1)]
            a, b = nums
            d, y = (int(a), int(b)) if len(b) == 4 or int(b) > 31 else (int(b), int(a))
    if y is None:
        raise FormError("write the date like 20 May 1998 or 20/05/1998")
    if y < 100:
        y += 1900 if y > 30 else 2000
    try:
        day = dt.date(y, m, d)
    except ValueError:
        raise FormError("that date doesn't exist; write it like 20/05/1998 (day/month/year)")
    if not 1950 <= y <= dt.date.today().year - 16:
        raise FormError(f"check the year ({y})")
    return day.isoformat()


def parse_years(s):
    t = s.lower()
    ym = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:y|yr|yrs|year|years)\b", t)
    mm = re.search(r"(\d+)\s*(?:m|mo|mon|month|months)\b", t)
    if ym or mm:
        x = (float(ym.group(1)) if ym else 0) + (int(mm.group(1)) / 12 if mm else 0)
    else:
        x = number(t, "the years")
    if x > 45:
        raise FormError("that's more than 45 years")
    return round(x, 1)


def parse_lakhs(s, notes):
    t = s.lower()
    if re.search(r"month|pm\b|per m", t):
        raise FormError("write the yearly CTC in lakhs, e.g. 9.5")
    nums = re.findall(r"\d[\d,]*(?:\.\d+)?", t)
    if not nums:
        raise FormError("write the amount in lakhs, e.g. 9.5")
    if len(nums) > 1:
        notes.append(f"used the first amount ({nums[0]})")
    x = float(nums[0].replace(",", ""))
    if re.search(r"\b(cr|crore)", t):
        x *= 100
    elif x >= 1000:  # written in rupees: 9,50,000
        x = x / 100000
    if not 0.5 <= x <= 500:
        raise FormError("write the amount in lakhs per year, e.g. 9.5")
    return round(x, 2)


def parse_days(s, notes):
    t = s.lower()
    if re.search(r"immediate|serving|^0$|none|no notice", t) and not re.search(r"\d+\s*(day|week|month)", t):
        return 0
    if "year" in t:
        raise FormError("write the notice period in days or months, e.g. 90 days")
    x = number(t, "the notice period")
    if "month" in t:
        days = round(x * 30)
        notes.append(f"{tidy(s)} = {days} days")
    elif "week" in t:
        days = round(x * 7)
        notes.append(f"{tidy(s)} = {days} days")
    else:
        days = round(x)
    if days > 180:
        raise FormError("notice period over 180 days? write it in days, e.g. 90")
    return days


# ---------------------------------------------------------------- form I/O
def show_value(v):
    if v in (None, "", []):
        return ""
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v)


class Collector:
    """Runs the wizard without changing anything, to list its questions and current answers."""
    def __init__(self):
        self.items = []

    def section(self, title):
        self.items.append(("section", title, None))

    def answer(self, prompt, current):
        self.items.append(("field", prompt, show_value(current)))
        return current

    def raw(self, label, current):
        self.items.append(("field", label, show_value(current)))
        return ""


def collect(cfg):
    col = Collector()
    pw.SOURCE = col
    try:
        pw.details(copy.deepcopy(cfg))
    finally:
        pw.SOURCE = None
    return col.items


def shown_parts(cfg):
    """On/off switches the config has (the one-file layout switches parts in its workflows instead)."""
    return [(part, key, label) for part, key, label in PARTS if key in cfg[part]]


def form_text(cfg):
    lines = [HEADER]
    parts = shown_parts(cfg)
    if parts:
        lines += ["== Which parts to use ==", "# yes / no"]
    for part, key, label in parts:
        lines.append(f"{label}: {'yes' if cfg[part].get(key) else 'no'}")
    for typ, prompt, value in collect(cfg):
        if typ == "section":
            lines += ["", f"== {prompt} =="]
            continue
        label, _, hint = FIELDS.get(prompt, (prompt, "text", ""))
        if hint:
            lines.append(f"# {hint}")
        lines.append(f"{label}: {value}")
    return "\n".join(lines) + "\n"


FOLDER_README = """\
This folder is yours and stays on this PC (it is never pushed to GitHub).

  MY-DETAILS.txt   your answers for the job bot. Edit it in Notepad (Mac: TextEdit), or
                   use the Job Bot menu -> 2, which opens it and saves it for you.
  your CV          put your CV here as a PDF or Word (.docx) file, any name.
                   - Skills in the CV that MY-DETAILS.txt doesn't list are added
                     automatically, so jobs are matched against your CV.
                   - LinkedIn uploads it when an Easy Apply form asks for a resume.
                   If there are several CVs, the newest file is used.
"""


def write_form(cfg, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    readme = path.parent / "README.txt"
    if not readme.exists():
        readme.write_text(FOLDER_README, encoding="utf-8")
    path.write_text(form_text(cfg), encoding="utf-8-sig")  # BOM: Notepad keeps it UTF-8


# ---------------------------------------------------------------- the CV
def find_cv(folder):
    """Newest PDF/Word file in the folder (Word's ~$ lock files ignored)."""
    folder = Path(folder)
    if not folder.is_dir():
        return None
    files = [f for f in folder.iterdir() if f.suffix.lower() in (".pdf", ".docx") and not f.name.startswith("~$")]
    return max(files, key=lambda f: f.stat().st_mtime) if files else None


def cv_text(path):
    path = Path(path)
    if path.suffix.lower() == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
        xml = re.sub(r"</w:p>|<w:br/>|<w:tab/>", "\n", xml)
        return re.sub(r"<[^>]+>", "", xml).replace("&amp;", "&")
    from pypdf import PdfReader  # in requirements.txt
    return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)


# words that are also ordinary English in a CV, so they aren't taken as skills
CV_SKIP = {"go", "networking", "statistics", "spring", "agile", "testing"}


def cv_skills(text):
    t = " " + re.sub(r"\s+", " ", text.lower()) + " "
    found = []
    for name in list(SKILLS) + list(SKILL_ALIASES):
        skill = SKILL_ALIASES.get(name, name)
        if name in CV_SKIP or skill in found:
            continue
        edge_l = r"(?<![a-z0-9])" if name[:1].isalnum() else ""
        edge_r = r"(?![a-z0-9#+])" if name[-1:].isalnum() else ""
        if re.search(edge_l + re.escape(name).replace(r"\ ", r"\s*") + edge_r, t):
            found.append(skill)
    return found


def cv_years(text):
    m = re.search(r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years|yrs)\.?\s+(?:of\s+)?(?:[a-z/&-]+\s+){0,3}?experience",
                  text.lower())
    return fmt(float(m.group(1))) if m and float(m.group(1)) <= 45 else None


def from_cv(answers, values, prefill, notes):
    """Add CV skills the form doesn't list; total experience if the form has none."""
    cv = find_cv(pw.ROOT / "cv") or find_cv(pw.MY_DIR)
    if not cv:
        return
    try:
        text = cv_text(cv)
    except Exception as e:
        notes.append(f"couldn't read {cv.name} ({type(e).__name__}); save it as PDF or .docx")
        return
    if len(text.strip()) < 200:
        notes.append(f"{cv.name} has almost no text (a scanned image?), so skills weren't read from it")
        return
    sk = "All technical skills on your CV, comma separated"
    listed = answers.get(sk, prefill.get(sk, "")) or ""
    have = {closest(x, SKILLS, SKILL_ALIASES, 0.85)[0] for x in split_list(listed)}
    extra = [s for s in cv_skills(text) if s not in have]
    if extra:
        answers[sk] = ", ".join(split_list(listed) + extra)
        notes.append(f"from your CV ({cv.name}), added skills: {', '.join(extra)}")
    ty = "Total experience in years"
    if not answers.get(ty, prefill.get(ty)) and cv_years(text):
        answers[ty] = cv_years(text)
        notes.append(f"from your CV, total experience: {answers[ty]} years")


def norm_label(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def parse_form(text, labels):
    """{label: (line number, value)} and a list of problems. A line without
    'label:' continues the previous answer (long lists over several lines)."""
    by_norm = {norm_label(l): l for l in labels}
    values, problems, last = {}, [], None
    for n, line in enumerate(text.splitlines(), 1):
        st = line.strip()
        if not st or st.startswith("#") or (st.startswith("==") and st.endswith("==")):
            continue
        head, colon, rest = st.partition(":")
        key = by_norm.get(norm_label(head)) if colon else None
        if key:
            values[key] = [n, rest.strip()]
            last = key
            continue
        if colon and len(head) < 60 and not head.lower().startswith(("http", "www")):
            guess = difflib.get_close_matches(norm_label(head), list(by_norm), n=1, cutoff=0.6)
            if guess:
                problems.append(f"line {n}: '{head.strip()}' isn't a known line. Did you mean '{by_norm[guess[0]]}'?")
                continue
        if last:
            values[last][1] = (values[last][1] + ", " + st).strip(", ")
        else:
            problems.append(f"line {n}: not sure what this is: '{st[:60]}'")
    return {k: tuple(v) for k, v in values.items()}, problems


class Applier:
    """Gives the wizard the cleaned form answers; anything not changed keeps its current value."""
    def __init__(self, answers):
        self.answers = answers

    def section(self, title):
        pass

    def answer(self, prompt, current):
        if prompt not in self.answers:
            return current
        v = self.answers[prompt]
        return v if v != "" else None

    def raw(self, label, current):
        return self.answers.get(label, "")


def read_text(path):
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = data.decode(enc)
            if "\x00" not in text:
                return text
        except UnicodeDecodeError:
            pass
    raise FormError("can't read the file; save it as plain text (UTF-8)")


def apply_form(path):
    """0 = saved, 2 = the form has lines to fix (nothing saved)."""
    cfg = pw.load()
    items = collect(cfg)
    prefill = {p: v for t, p, v in items if t == "field"}
    label_of = {p: FIELDS.get(p, (p, "text", ""))[0] for p in prefill}
    prompt_of = {l: p for p, l in label_of.items()}
    part_labels = {label: (part, key) for part, key, label in shown_parts(cfg)}
    values, problems = parse_form(read_text(path), list(prompt_of) + list(part_labels))

    answers, fixes = {}, []
    for label, (n, raw_value) in values.items():
        if label in part_labels:
            part, key = part_labels[label]
            try:
                cfg[part][key] = clean("yesno", raw_value) == ("Yes", []) if raw_value else False
            except FormError as e:
                problems.append(f"line {n} ({label}): {e}")
            continue
        prompt = prompt_of[label]
        if tidy(raw_value) == tidy(prefill[prompt]):
            continue  # unchanged: keep exactly what's in the JSON
        if raw_value == "":
            answers[prompt] = ""
            continue
        try:
            value, notes = clean(FIELDS.get(prompt, (prompt, "text", ""))[1], raw_value)
        except FormError as e:
            problems.append(f"line {n} ({label}): {e}")
            continue
        answers[prompt] = value
        fixes += [f"line {n} ({label}): {x}" for x in notes]

    if not problems:
        from_cv(answers, values, prefill, fixes)
    if problems:
        print("\nPlease fix these lines in the form (nothing was saved yet):")
        for p in problems:
            print("  -", p)
        return 2
    pw.SOURCE = Applier(answers)
    try:
        pw.details(cfg)
    finally:
        pw.SOURCE = None
    pw.save(cfg)
    if Path(path).resolve() != pw.FORM_FILE.resolve():
        write_form(cfg, pw.FORM_FILE)
    if fixes:
        print("\nTidied up:")
        for f in fixes:
            print("  -", f)
    print(f"\n{len(answers)} answer(s) changed. The form now shows the cleaned values.")
    return 0
