"""Works out Yes/No screening answers from facts you have already saved:
salary, notice period, experience, age, city, relocation, degree.

    "Can you join within 30 days?"           notice 90 days        -> No
    "Is your current CTC above 20 LPA?"      current CTC 17.7      -> No
    "Our budget is 25 LPA, is that fine?"    expected CTC 22       -> Yes
    "Do you have 5+ years in PL/SQL?"        PL/SQL 5 years        -> Yes
    "Are you residing in Bangalore?"         you live in Pune      -> No
    "Do you have a Master's degree?"         B.Tech                -> No

Nothing is guessed. The facts are read by asking your own saved answers plain
questions ("What is your notice period?"), so it works for any profile. If a
fact is missing, or the question doesn't fit one of these patterns, it returns
None and the normal rules (or "unknown question") apply. Every answer comes
with a reason, printed in the run log.
"""
import datetime as dt
import re

YES_NO_START = re.compile(
    r"^\s*(are|is|do|does|did|have|has|can|could|will|would|should|shall|am|were|was)\b", re.I)
CMP = [  # (pattern, operator); more specific phrases first
    (r"\bnot more than\b|\bno more than\b|\bat most\b|\bup ?to\b|\bmax(imum)?\b|\bwithin\b|\bor less\b|<=", "<="),
    (r"\bat least\b|\bmin(imum)?\b|\bor more\b|\band above\b|\bplus\b|>=", ">="),
    (r"\bmore than\b|\babove\b|\bover\b|\bgreater than\b|\bexceed(s|ing)?\b|>", ">"),
    (r"\bless than\b|\bbelow\b|\bunder\b|\blower than\b|<", "<"),
]
NUM = r"(\d+(?:\.\d+)?)"
CITY_WORDS = r"[a-z][a-z .]{1,30}?"
# Places the location check may act on (plus your own city and accepted cities);
# anything else ("the country which you are applying") is left to your rules.
KNOWN_CITIES = {"pune", "mumbai", "navi mumbai", "thane", "bangalore", "bengaluru", "hyderabad", "chennai", "delhi",
                "new delhi", "noida", "greater noida", "gurgaon", "gurugram", "kolkata", "ahmedabad", "jaipur",
                "chandigarh", "mohali", "indore", "nagpur", "nashik", "kochi", "cochin", "coimbatore", "trivandrum",
                "thiruvananthapuram", "mysore", "mysuru", "vadodara", "surat", "lucknow", "bhubaneswar", "visakhapatnam",
                "vizag", "mangalore", "goa", "aurangabad", "kolhapur", "bhopal", "patna", "ranchi", "ncr", "delhi ncr"}
BACHELOR = r"\bb\.?\s?tech\b|\bb\.?\s?e\b\.?|\bbachelor|\bb\.?\s?sc\b|\bbca\b|\bb\.?\s?com\b|\bb\.?\s?a\b\.?|\bgraduat"
MASTER = r"\bm\.?\s?tech\b|\bm\.?\s?e\b\.?|\bmaster|\bm\.?\s?sc\b|\bmca\b|\bmba\b|\bpgdm\b|\bpost[- ]?graduat|\bm\.?\s?com\b"


def _num(text):
    m = re.search(NUM, str(text or "").replace(",", ""))
    return float(m.group(1)) if m else None


def _days(text):
    t = str(text or "").lower()
    if re.search(r"immediate|serving|^\s*0\s*$", t) and not re.search(r"\d+\s*(day|week|month)", t):
        return 0.0
    n = _num(t)
    if n is None:
        return None
    return n * 30 if "month" in t else n * 7 if "week" in t else n


def _compare(a, op, b):
    return {"<=": a <= b, ">=": a >= b, ">": a > b, "<": a < b}[op]


def _yes(v, why):
    return {"text": "Yes" if v else "No", "choose": ["Yes" if v else "No"], "_why": why}


class Facts:
    """Your saved answers, read through the normal rules (never inference)."""

    def __init__(self, cfg, rule_answer):
        self.cfg, self._ask = cfg, rule_answer

    def text(self, question):
        r = self._ask(question)
        return str(r["text"]).strip() if r and r.get("text") not in (None, "") else None

    def current_ctc(self):
        return _num(self.text("What is your current CTC?"))

    def expected_ctc(self):
        return _num(self.text("What is your expected CTC?"))

    def notice_days(self):
        return _days(self.text("What is your notice period?"))

    def city(self):
        c = self.text("What is your current location?")
        return c.lower() if c else None

    def relocate(self):
        t = (self.text("Are you willing to relocate?") or "").lower()
        return True if t.startswith("yes") else False if t.startswith("no") else None

    def qualification(self):
        return (self.text("What is your highest qualification?") or "").lower() or None

    def total_years(self):
        return _num(self.cfg.get("total_years_text"))

    def skill_years(self, skill_text):
        for pat, yrs in self.cfg.get("skill_years", {}).items():
            if re.search(pat, skill_text, re.I):
                return float(yrs)
        return None

    def age(self):
        b = self.cfg.get("birth_date")
        if not b:
            return None
        y, m, d = map(int, b.split("-"))
        t = dt.date.today()
        return t.year - y - ((t.month, t.day) < (m, d))

    def percentage(self):
        return _num(self.text("What is your graduation percentage?"))

    def school_marks(self, which):  # "10th" or "12th"
        return _num(self.text(f"{which} percentage"))

    def is_place(self, city):
        ok = [c.lower() for c in self.cfg.get("locations_ok", [])]
        here = self.city() or ""
        return city in KNOWN_CITIES or (here and (city == here or here in city)) or any(re.fullmatch(p, city) for p in ok)

    def accepted_city(self, city):
        ok = [c.lower() for c in self.cfg.get("locations_ok", [])]
        return any(re.search(p, city) for p in ok) if ok else None


def _operator(q):
    for rx, op in CMP:
        if re.search(rx, q):
            return op
    return None


def _threshold(q, unit_rx):
    """(operator, number) for 'more than 20 LPA', '5+ years', 'within 30 days'."""
    m = re.search(NUM + r"\s*(\+)?\s*(?:" + unit_rx + r")", q)
    if not m:
        return None
    n = float(m.group(1))
    op = ">=" if m.group(2) else _operator(q)
    if not op and re.search(r"\b(do|does) you (have|possess)|\bhave you got\b|\bare you having\b", q):
        op = ">="  # "Do you have 5 years of X?" = at least 5
    return (op, n) if op else None


def ctc_answer(q, f):
    if not re.search(r"\bctc\b|salary|package|compensation|\blpa\b|lakh|\blacs?\b|budget", q):
        return None
    unit = r"lpa|lakhs?|lacs?|l\b|lpa\b"
    m = re.search(NUM + r"\s*(?:" + unit + r")", q)
    if not m:
        return None
    n = float(m.group(1))
    if "budget" in q or re.search(r"\b(fine|ok|okay|comfortable|agree|acceptable)\b", q) and "expect" not in q:
        mine = f.expected_ctc()
        return None if mine is None else _yes(mine <= n, f"budget {n:g} LPA vs your expected CTC {mine:g}")
    op = _operator(q)
    if not op:
        return None
    mine, which = (f.expected_ctc(), "expected") if "expect" in q else (f.current_ctc(), "current")
    return None if mine is None else _yes(_compare(mine, op, n), f"your {which} CTC {mine:g} {op} {n:g}?")


def notice_answer(q, f):
    if not re.search(r"\bjoin|notice|joining|\bstart\b", q):
        return None
    m = re.search(NUM + r"\s*(days?|weeks?|months?)", q)
    if not m:
        return None
    n = _days(m.group(0))
    op = _operator(q) or ("<=" if re.search(r"\bin\b|\bby\b", q) else None)
    mine = f.notice_days()
    if not op or mine is None:
        return None
    return _yes(_compare(mine, op, n), f"your notice {mine:g} days {op} {n:g}?")


def experience_answer(q, f):
    if not re.search(r"experience|\bexp\b|\byears?\b|\byrs\b", q) or re.search(r"\bage\b|\bold\b", q):
        return None
    th = _threshold(q, r"years?|yrs?")
    if not th:
        return None
    op, n = th
    # the skill: after 'in/with/on' ('5 years in PL/SQL'), else after 'of' ('5 years of PL/SQL experience')
    skill = (re.search(r"\b(?:in|with|on)\s+(?!total|overall|it\b|the industry)(.+)", q)
             or re.search(r"\bof\s+(?!total|overall|it\b|relevant|work|experience|professional)(.+)", q))
    mine, what = None, "total experience"
    if skill:
        mine = f.skill_years(skill.group(1))
        what = f"experience in '{skill.group(1).strip(' ?.')[:30]}'"
        generic = re.search(r"\b(total|overall)\b", q)  # 'relevant experience in X' is about X
        if mine is None and not generic and f.cfg.get("default_skill_years") is not None:
            mine = float(f.cfg["default_skill_years"])  # skills not listed count as this (usually 0)
            what += " (not in your skills list)"
    if mine is None and (not skill or re.search(r"\b(total|overall)\b", q)):
        mine, what = f.total_years(), "total experience"
    return None if mine is None else _yes(_compare(mine, op, n), f"your {what} {mine:g} years {op} {n:g}?")


def age_answer(q, f):
    if not re.search(r"\bage\b|years old|\baged\b", q):
        return None
    th = _threshold(q, r"years?|yrs?") or (lambda m: (_operator(q), float(m.group(1))) if m and _operator(q) else None)(
        re.search(r"\bage\b\D{0,20}" + NUM, q))
    a = f.age()
    if not th or a is None:
        return None
    op, n = th
    return _yes(_compare(a, op, n), f"your age {a} {op} {n:g}?")


# school, diploma and master's marks are not your graduation marks
TENTH = re.compile(r"\b(10|x)(th|std)?\b(?=.{0,20}(%|percent|marks|board|std|standard))|\bclass (10|x)\b|\b(10th|ssc|sslc|tenth|matric\w*)\b", re.I)
TWELFTH = re.compile(r"\b(12|xii)(th|std)?\b(?=.{0,20}(%|percent|marks|board|std|standard))|\bclass (12|xii)\b|\b(12th|hsc|puc|twelfth|intermediate)\b", re.I)
SCHOOL = re.compile(r"\bschool\w*\b", re.I)
HIGHER = re.compile(r"\b(diploma|masters?|pgdm|mba|mca)\b|\bpost[- ]?grad|\bm\.?\s?tech\b|all (your )?semesters", re.I)
ALL_THROUGH = re.compile(r"through ?out|all (your )?academics|academic career", re.I)
GRADUATION = re.compile(r"(?<!post )(?<!post-)graduat|\bb\.?\s?tech\b|\bb\.?\s?e\b|bachelor|\bdegree\b|engineering", re.I)
MARKS = re.compile(r"%|percent|marks|aggregate|\bc?gpa\b", re.I)


# "60% throughout 10th, 12th and graduation?", "Graduation marks above 70%?"
SHORT_MARKS = re.compile(r"^\W*((min(imum)?|at least|above|more than|over) )?\d+(\.\d+)?\s*(%|percent).*(through ?out|\?\s*$)"
                         r"|(marks|percentage|%) (is |are )?(above|more than|over|at least) \d+(\.\d+)?\s*(%|percent)\s*\?\s*$", re.I)


def other_marks(q):
    """Does the question ask for marks other than (or besides) graduation?"""
    return bool(MARKS.search(q) and any(rx.search(q) for rx in (TENTH, TWELFTH, SCHOOL, HIGHER, ALL_THROUGH)))


def percentage_answer(q, f):
    """'60% in 10th, 12th and graduation?': every mark the question names must
    pass. One that isn't saved: unanswered, never guessed from another."""
    if not re.search(r"%|percent|marks|aggregate", q):
        return None
    q = re.sub(r"(/|\bor\b)\s*diploma|\bdiploma\s*(/|\bor\b)(?=\s*(12|xii|hsc|puc))", " ", q)  # "12th/diploma": either will do
    if HIGHER.search(q):
        return None
    names = [n for n, rx in (("10th", TENTH), ("12th", TWELFTH), ("graduation", GRADUATION)) if rx.search(q)]
    if SCHOOL.search(q):
        names = ["10th", "12th"] + [n for n in names if n == "graduation"]
    if ALL_THROUGH.search(q) and set(names) <= {"graduation"}:
        names = ["10th", "12th", "graduation"]
    names = names or ["graduation"]
    th = _threshold(q, r"%|percent(age)?")
    if not th:  # "60% throughout?" means at least 60
        m = re.search(NUM + r"\s*(?:%|percent)", q) if ALL_THROUGH.search(q) else None
        th = (">=", float(m.group(1))) if m else None
    mine = [f.percentage() if n == "graduation" else f.school_marks(n) for n in names] if th else []
    if not mine or any(v is None or v <= 10 for v in mine):
        return None
    op, n = th
    passed = [_compare(v, op, n) for v in mine]
    if len(set(passed)) > 1 and re.search(r"\bor\b(?! (above|more|less|higher|below))", q):
        return None  # "in 10th or 12th?" with one above and one below
    return _yes(all(passed), "your " + ", ".join(f"{name} {v:g}%" for name, v in zip(names, mine)) + f" {op} {n:g}%?")


def location_answer(q, f):
    """'residing in X', 'relocate to X', 'work from X office' (several joined by 'or')."""
    here = f.city()
    parts = []
    for m in re.finditer(r"\b(?:resid(?:e|ing)|based|located|living|live|staying|stay)\s+(?:in|at|out of|out in|out at|from)\s+(" + CITY_WORDS + r")(?=\s*(?:\?|,|\bor\b|\band\b|$|\.))", q):
        parts.append(("in", m.group(1).strip()))
    for m in re.finditer(r"\brelocat\w*\s+(?:to|in)\s+(" + CITY_WORDS + r")(?=\s*(?:\?|,|\bor\b|\band\b|$|\.))", q):
        parts.append(("relocate", m.group(1).strip()))
    for m in re.finditer(r"\bwork(?:ing)?\s+(?:from|in|at|out of)\s+(?:our\s+|the\s+)?(" + CITY_WORDS + r")\s*(?:office|location)?(?=\s*(?:\?|,|\bor\b|$|\.))", q):
        city = re.sub(r"\s*(office|location)$", "", m.group(1).strip())
        if city not in ("home", "office", "the office", "site", "client site"):
            parts.append(("work", city))
    parts = [(kind, city) for kind, city in parts if f.is_place(city)]  # real place names only
    if not parts or not here:
        return None
    answers, why = [], []
    for kind, city in parts:
        same = city == here or here in city or city in here
        if kind == "in":
            answers.append(same)
            why.append(f"you live in {here.title()}")
        elif same:
            answers.append(True)
            why.append(f"{city.title()} is where you live")
        else:
            ok = f.accepted_city(city) if kind == "work" else None
            rel = f.relocate()
            v = ok if ok else rel
            if v is None:
                return None
            answers.append(v)
            why.append(f"relocate to {city.title()}: {'yes' if v else 'no'}")
    return _yes(any(answers), "; ".join(dict.fromkeys(why)))


def degree_answer(q, f):
    if not re.search(r"\b(degree|graduat|qualification|b\.?\s?tech|b\.?\s?e\b|bachelor|master|m\.?\s?tech|mba|mca|post ?graduat)", q):
        return None
    if not re.search(r"\b(do|did|have|has|are|is)\b", q) or re.search(r"\b(year|percentage|%|cgpa|marks|which|what)\b", q):
        return None
    mine = f.qualification()
    if not mine:
        return None
    has_master = bool(re.search(MASTER, mine))
    has_bachelor = has_master or bool(re.search(BACHELOR, mine))
    if re.search(MASTER, q):
        return _yes(has_master, f"your highest qualification: {mine}")
    if re.search(BACHELOR, q) or re.search(r"\bdegree\b", q):
        specific = re.findall(r"\bb\.?\s?tech\b|\bb\.?\s?e\b|\bb\.?\s?sc\b|\bbca\b|\bb\.?\s?com\b", q)
        if specific and not re.search(r"\bor\b|/|equivalent|any", q):
            norm = lambda s: re.sub(r"[.\s]", "", s)
            return _yes(any(norm(s) in norm(mine) for s in specific), f"your highest qualification: {mine}")
        return _yes(has_bachelor, f"your highest qualification: {mine}")
    return None


def resigned_answer(q, f):
    """'Have you resigned?' follows your 'serving notice' answer."""
    if not re.search(r"\bresign(ed)?\b|\bput (in|down) (your )?papers\b", q):
        return None
    t = (f.text("Are you currently serving notice?") or "").lower()
    if t.startswith("no"):
        return _yes(False, "you are not serving notice")
    if t.startswith("yes"):
        return _yes(True, "you are serving notice")
    return None


def skill_answer(q, f):
    """'Have you built/worked on/used X?' -> Yes if your saved years for X are above 0, else No.
    Only for skills in your years-per-skill list; certifications and numbers are left alone."""
    if re.search(r"certif|\d", q) or not re.search(
            r"\bhave you\b.*\b(built|developed|implemented|designed|worked|used|handled|managed|configured|created)\b"
            r"|\b(do|did) you (have|possess)\b.*\b(experience|exposure|knowledge|hands[- ]on)\b"
            r"|\bhave you (got )?(any )?(experience|exposure|hands[- ]on)\b", q):
        return None
    for pat, yrs in f.cfg.get("skill_years", {}).items():
        m = re.search(pat, q, re.I)
        if m:
            return _yes(float(yrs) > 0, f"your experience in '{m.group(0)}': {float(yrs):g} years")
    return None


CHECKS = (ctc_answer, notice_answer, age_answer, percentage_answer, experience_answer, location_answer, degree_answer,
          resigned_answer, skill_answer)


def infer(question, cfg, rule_answer):
    """{'text': 'Yes'/'No', 'choose': [...], '_why': reason} or None."""
    q = re.sub(r"\s+", " ", question or "").strip().lower()
    # a yes/no question, possibly after an intro: "Our budget is 25 LPA. Are you fine with it?"
    f = Facts(cfg, rule_answer)
    if not any(YES_NO_START.search(part) for part in re.split(r"(?<=[.?!:,])\s+", q)):
        return percentage_answer(q, f) if SHORT_MARKS.search(q) else None
    for check in CHECKS:
        try:
            r = check(q, f)
        except Exception:
            r = None
        if r:
            return r
    return None
