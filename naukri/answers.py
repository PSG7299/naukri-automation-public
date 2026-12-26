"""Answering screening questions, shared by the Naukri and LinkedIn bots.

  find_answer(question)   your saved answer; Yes/No questions about salary,
                          notice, experience, age, city or degree are worked
                          out from your saved facts first (infer.py)
  rule_answer(question)   your saved rules only
  pick(options, wanted)   which option to choose (exact, years-in-range,
                          contains, or Yes/No worked out from a saved fact)

Nothing here is guessed: a question with no saved or worked-out answer
returns None and the job is skipped. CFG is set by apply_jobs.py when it
loads the config.
"""
import json  # noqa: F401
import re
import time  # noqa: F401

import infer

CFG = {}


def rx_any(patterns, text):
    return any(re.search(p, text, re.I) for p in patterns)


INFERRED = set()  # questions already reported as worked out (printed once)

# Personal values never reach the Actions log, the run Summary or report.md:
# the bots still type the real answer, only what is printed is hidden.
PRIVATE_Q_RX = re.compile(
    r"phone|mobile|contact (number|no)|whatsapp|e-?mail|date of birth|\bdob\b|birth ?date|\bage\b|how old"
    r"|\bctc\b|salary|package|compensation|remuneration|\blpa\b|lakh|\blacs?\b|budget|\bpay\b|stipend", re.I)
PRIVATE_A_RX = re.compile(
    r"(\+?91[\s-]?)?\b[6-9]\d{9}\b|\b(19|20)\d\d-\d\d-\d\d\b|\b\d\d[/-]\d\d[/-](19|20)\d\d\b|[\w.+-]+@[\w-]+\.[\w.]+")
HIDDEN = "(hidden)"


def shown(question, answer):
    """The answer as it may be printed: '(hidden)' for phone, email, date of
    birth, age and salary questions, or an answer that looks like one."""
    if PRIVATE_Q_RX.search(str(question or "")) or PRIVATE_A_RX.search(str(answer or "")):
        return HIDDEN
    return answer


def find_answer(question):
    """Your saved answer for a question. Yes/No questions about salary, notice,
    experience, age, city or degree are worked out from your saved facts first
    (infer.py; 'infer_answers': false turns that off). An answer saved for this
    exact question from a daily report always wins."""
    q = question.lower()
    for rule in CFG["answers"]:
        if rule.get("_question") and rx_any(rule["match"], q):
            return fill_age(rule)
    r = rating_answer(question)
    if r:
        return r
    if CFG.get("infer_answers", True):
        r = infer.infer(question, CFG, rule_answer)
        if r:
            if question not in INFERRED:
                INFERRED.add(question)
                a = shown(question, r["text"])
                print(f"  worked out: {question[:90]!r} -> {a}" + ("" if a == HIDDEN else f" ({r['_why']})"))
            return r
    return rule_answer(question)


RATE_RX = re.compile(r"\b(rate|rating|scale of|out of \d+|on a scale|score yourself|grade yourself|/\s*(5|10|100)\b)", re.I)
SOFT_RX = re.compile(r"communicat|analytic|problem[- ]?solving|logical|leadership|team ?(work|player)|interpersonal|presentation"
                     r"|english|soft skills?|attitude|learning|time management|stakeholder|written|verbal|confidence|adaptab", re.I)


def rating_scale(q):
    """The top of the scale a question uses: 5, 10 (default) or 100."""
    m = re.search(r"out of (\d+)|/\s*(\d+)\b|\b\d+\s*(?:-|to)\s*(\d+)\b|scale of (?:\d+\s*(?:-|to)\s*)?(\d+)|(\d+)[- ]?(?:point|star)", q)
    top = next((int(g) for g in (m.groups() if m else ()) if g), 10)
    return top if top in (5, 10, 100) else 10


def rating_answer(question):
    """'Rate yourself ...' from 'self_ratings' (on a 1-10 scale, converted to the
    question's scale): soft skills -> soft_skills, a skill listed in 'skills' -> its
    number, any other technology -> other_tech. Not set up: None (unanswered)."""
    sr = CFG.get("self_ratings")
    q = question.lower()
    if not sr or not RATE_RX.search(q) or re.search(r"\bc?gpa\b|\bmarks\b|percentage", q):  # "CGPA out of 10" is no self-rating
        return None
    if SOFT_RX.search(q):
        v10, what = sr.get("soft_skills"), "soft skill"
    else:
        v10, what = None, None
        for pat, n in sr.get("skills", {}).items():
            m = re.search(pat, q, re.I)
            if m:
                v10, what = n, m.group(0)
                break
        if v10 is None:
            v10, what = sr.get("other_tech"), "other technology"
    if v10 is None:
        return None
    top = rating_scale(q)
    v = int(float(v10) * top / 10 + 0.5)  # 8/10 -> 4/5 -> 80/100; 5/10 -> 3/5 (rounded up)
    f = float(v10) / 10
    words = (["Expert", "Excellent", "Outstanding"] if f >= 0.9 else
             ["Advanced", "Very good", "Proficient", "Good", "Strong"] if f >= 0.7 else
             ["Intermediate", "Average", "Moderate", "Good", "Fair"] if f >= 0.5 else
             ["Beginner", "Basic", "Fair", "Novice"])
    return {"text": str(v), "choose": [str(v), f"{v}/{top}", f"{v} / {top}"] + words,
            "_why": f"self-rating for {what}: {v10}/10 -> {v}/{top}"}


GENERIC_FIELD = re.compile(r"\s*(total|overall|the it industry|it industry|it\b|software|the industry|this (field|domain|role)"
                           r"|your career|professional|work\b|all)")
# "years of <these words> experience" asks for the total, not for one skill
GENERIC_EXPERIENCE = set("a an the your total overall cumulative relevant relevent work working professional prior previous full time"
                         " post qualification it industry industrial corporate job employment career experience hands on".split())


def rule_answer(question):
    """Your saved rules only (no inference)."""
    q = question.lower()
    # a bare "City" / "Current city" box = your current location
    if re.fullmatch(r"\s*(current |your |present )?(city|location)( of residence|\s*\(city\))?\s*\??\s*\*?\s*", q):
        return rule_answer("What is your current location?")
    # LinkedIn splits experience into years + "additional months": 5.5 years -> 6 months
    if re.search(r"additional months|months of (total |overall )?experience|experience in months", q) \
            and not re.search(r"\bin\b (?!months)\w", q.split("experience", 1)[-1]) and CFG.get("total_years_text"):
        t = float(CFG["total_years_text"])
        m = round((t - int(t)) * 12) if "additional" in q else round(t * 12)
        return {"text": str(m), "choose": [str(m)]}
    # "How many years of experience (in X)?" -> a number, before the yes/no rules.
    if re.search(r"how many years|years of (work |relevant |professional )?experience|no\.? of years|\byrs\b|experience in years"
                 r"|\b(total|overall) (work |professional |it )?experience\b|\bexp\.? (in|with|on)\b", q):
        skill_part = re.search(r"\b(in|with|on|using|of working)\b (?!years)(.+)", q)
        skill = skill_part.group(2) if skill_part else ""
        # "years of Sales experience": the skill stands before the word "experience"
        before = re.search(r"\byears?'? of (.+?)(?= experience\b| exp\b| (?:do|have|did) you\b| you have\b|\s*[?:*(]|$)", q)
        if before and not (set(re.findall(r"[a-z]+", before.group(1))) <= GENERIC_EXPERIENCE) \
                and (not skill_part or GENERIC_FIELD.match(skill)):
            skill_part, skill = before, before.group(1)
        if skill_part:
            for pat, yrs in CFG["skill_years"].items():
                if re.search(pat, skill, re.I):
                    return {"text": str(yrs), "choose": [str(yrs), str(int(yrs))]}
        # Total experience only when no specific skill is named ("... in total",
        # "... in the IT industry"); LinkedIn's "years of work experience do you
        # have with X" is about X, not the total.
        generic = skill_part is not before and GENERIC_FIELD.match(skill) if skill_part else True
        if generic or skill_part is not before and re.search(r"\btotal\b|\boverall\b", q):
            t = CFG["total_years_text"]
            return {"text": t, "choose": [t, str(int(float(t)))]}
        if CFG.get("default_skill_years") is not None:
            d = str(CFG["default_skill_years"])
            return {"text": d, "choose": [d, "0-1", "less than 1", "no experience", "none"]}
        return None
    # Optional: "Do you have experience in X?" -> Yes/No from skill_years.
    yes_no = CFG.get("auto_yes_no_from_skills") and re.search(YES_NO_RX, q) and "certif" not in q
    if yes_no:
        for pat, yrs in CFG["skill_years"].items():
            if re.search(pat, q, re.I):
                return {"text": "Yes" if yrs > 0 else "No", "choose": ["Yes" if yrs > 0 else "No"]}
    school = infer.other_marks(q)
    for rule in CFG["answers"]:
        if rx_any(rule["match"], q):
            if school and graduation_only(rule):
                continue  # "10th percentage" must not get your graduation marks
            return fill_age(rule)
    if yes_no:
        return {"text": "No", "choose": ["No"]}
    return None


YES_NO_RX = (r"hands[- ]on|worked (on|with)|experience (in|with|on)|familiar(ity)? with|knowledge (of|in)"
             r"|proficien|do you have .*(experience|knowledge|exposure)")


def graduation_only(rule):
    """A marks rule that names no school, diploma or master's marks."""
    pats = " ".join(rule["match"]) if isinstance(rule["match"], list) else rule["match"]
    return bool(re.search(r"cgpa|percent|marks", pats)
                and not re.search(r"10|12|ssc|hsc|puc|xii|tenth|twelfth|school|diploma|master|mba|pgdm|post|through", pats))


def fill_age(rule):
    """Replace {age} with the current age computed from birth_date."""
    if "{age}" not in json.dumps(rule):
        return rule
    if not CFG.get("birth_date"):
        return {"text": None, "choose": None}
    y, m, d = map(int, CFG["birth_date"].split("-"))
    t = time.localtime()
    age = str(t.tm_year - y - ((t.tm_mon, t.tm_mday) < (m, d)))
    return json.loads(json.dumps(rule).replace("{age}", age))


def pick(options, wanted, question=""):
    for w in wanted:
        for i, o in enumerate(options):
            if o.strip().lower() == w.lower():
                return i
    # years vs ranges before the loose match: '1' must not pick 'Less than 1 year'
    i = range_pick(options, wanted, question)
    if i is None:
        i = number_pick(options, wanted)
    if i is not None:
        return i
    for w in wanted:
        for i, o in enumerate(options):
            if w.lower() in o.lower():
                return i
    return yes_no_from_facts(options, wanted, question)


def number_pick(options, wanted):
    """A dropdown of plain numbers ('1', '2' ... '30', '90+') and a saved number
    not among them (current salary 17.7): the largest option not above it (17),
    so a value is never overstated. 'N+' counts from N (notice 90 -> '90+')."""
    first = str(wanted[0]).strip() if wanted else ""
    if not re.fullmatch(r"\d+(\.\d+)?", first):
        return None
    nums = []
    for i, o in enumerate(options):
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(\+)?\s*", o)
        if m:
            nums.append((i, float(m.group(1))))
    if len(nums) < max(2, len(options) // 2):
        return None
    v = float(first)
    fits = [p for p in nums if p[1] <= v]
    return max(fits, key=lambda p: p[1])[0] if fits else None


def range_pick(options, wanted, question=""):
    """Years of experience vs range options ('Less than 3 years', '3-5 years',
    'More than 5 years', '5+'): the option whose range holds your number."""
    first = str(wanted[0]).strip() if wanted else ""
    if not re.fullmatch(r"\d+(\.\d+)?", first) or not re.search(r"\bexp|experience|\byears?\b|\byrs\b", question or "", re.I):
        return None
    n = float(first)
    for i, o in enumerate(options):
        t = o.lower().replace("\u2013", "-").replace("\u2014", "-").replace("\ufffd", "-")
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)", t)
        if m and float(m.group(1)) <= n <= float(m.group(2)):
            return i
        m = re.search(r"(less than|under|below|fewer than|up ?to)\s*(\d+(?:\.\d+)?)", t)
        if m and (n < float(m.group(2)) or (m.group(1).startswith("up") and n <= float(m.group(2)))):
            return i
        m = re.search(r"(more than|over|above|greater than)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*\+", t)
        if m and ((m.group(2) and n > float(m.group(2))) or (m.group(3) and n >= float(m.group(3)))):
            return i
    return None


def yes_no_from_facts(options, wanted, question=""):
    """A Yes/No question whose saved answer is a fact, not Yes/No: work the
    answer out from that fact instead of skipping the job. Never a guess:
      - years of experience (e.g. 'exp in CP4D?' -> 0) -> No if 0, else Yes
      - a saved fact the question names ('residing in Pune?' when your city
        is Pune, 'Is Accenture your employer?') -> Yes; words only, never
        numbers, so salary/notice ranges can't trigger it
    Anything else stays unanswered."""
    low = [o.strip().lower() for o in options]
    if "yes" not in low or "no" not in low or not wanted:
        return None
    q = (question or "").lower()
    first = str(wanted[0]).strip()
    # years only: a salary or notice number says nothing about a Yes/No question
    if re.fullmatch(r"\d+(\.\d+)?", first) and re.search(r"\bexp\b|experience|\byears?\b|\byrs\b|worked", q):
        return low.index("yes" if float(first) > 0 else "no")
    for w in wanted:
        w = str(w).strip().lower()
        if len(w) >= 3 and not re.search(r"\d", w) and re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", q):
            return low.index("yes")
    return None
