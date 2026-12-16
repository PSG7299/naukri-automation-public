"""Question-by-question editor for profile.json, naukri/naukri.json and
linkedin/linkedin.json, so nobody has to edit JSON by hand.

  python setup/profile_wizard.py details     ask everything (Enter keeps the current value)
  python setup/profile_wizard.py answer      add an answer for a question from the daily report
  python setup/profile_wizard.py parts R A L switch parts on/off: Naukri refresh, Naukri apply, LinkedIn apply (y/n)
  python setup/profile_wizard.py show        print a summary of what's filled in
  python setup/profile_wizard.py form        write my-details/MY-DETAILS.txt (a fill-in form) if it isn't there yet
  python setup/profile_wizard.py form-read [file]  check the form, fix its format, save the JSON files
"""
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = {"profile": ROOT / "profile.json",
         "naukri": ROOT / "naukri" / "naukri.json",
         "linkedin": ROOT / "linkedin" / "linkedin.json"}
# One-file layout (everything in apply_config.json, LinkedIn under "linkedin"):
# the profile and Naukri settings are the top level of that file.
FLAT_FILE = ROOT / "apply_config.json"
FLAT = FLAT_FILE.exists() and not FILES["profile"].exists()
MY_DIR = ROOT / "my-details"  # the form + your CV (never pushed to GitHub)
FORM_FILE = MY_DIR / "MY-DETAILS.txt"
# None: questions are asked in this window. Set by setup/details_form.py to take
# the answers from the MY-DETAILS.txt form instead (same rules, same JSON).
SOURCE = None

# Each answer rule in profile.json is found by a piece of its first pattern.
RULES = {
    "name": "name", "fixed": "fixed (ctc", "current_ctc": "current(ly)? .*(ctc",
    "expected": "expected .*(ctc", "notice": "notice period", "immediate": "immediate",
    "serving": ("serving notice", "serving (your |the )?notice", r"\bserving\b"), "location": "current(ly)? location", "relocate": "relocat",
    "wfo": "work from office", "total": "total (years of )?experience",
    "qualification": "highest (qualification", "gradyear": "graduation year",
    "cgpa": "cgpa", "linkedin": "linkedin", "company": "current (company",
    "designation": "current (designation", "exemp": "ex[- ]", "employed": "currently (employed",
    "contract": "contract|c2h", "dayshift": "general shift", "night": "rotational",
    "dob": "date of birth", "gender": "gender", "phone": "phone|mobile", "reason": "reason for",
}


def load():
    if FLAT:
        c = json.loads(FLAT_FILE.read_text(encoding="utf-8"))
        return {"profile": c, "naukri": c, "linkedin": c.setdefault("linkedin", {})}
    return {k: json.loads(p.read_text(encoding="utf-8")) for k, p in FILES.items()}


def write_json(path, data):
    """Write only if the content changed; keep the file's line endings."""
    old = path.read_bytes().decode("utf-8") if path.exists() else None
    if old is not None and json.loads(old) == data:
        return False
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if old and "\r\n" in old:
        text = text.replace("\n", "\r\n")
    path.write_bytes(text.encode("utf-8"))
    json.loads(path.read_text(encoding="utf-8"))  # must still parse
    return True


def save(cfg):
    if FLAT:
        changed = [FLAT_FILE.name] if write_json(FLAT_FILE, cfg["profile"]) else []
    else:
        changed = [str(p.relative_to(p.parent.parent) if k != "profile" else p.name).replace("\\", "/")
                   for k, p in FILES.items() if write_json(p, cfg[k])]
    print("\nSaved " + ", ".join(changed) if changed else "\nNo changes to the settings files.")
    if FORM_FILE.exists():  # keep the form in step with the JSON
        import details_form
        details_form.write_form(cfg, FORM_FILE)


def rules(cfg, key):
    frags = RULES[key] if isinstance(RULES[key], tuple) else (RULES[key],)
    return [r for r in cfg["profile"]["answers"]
            if any(f in r["match"][0] for f in frags) and not r.get("_ex_company") and not r.get("_question")]


def rule(cfg, key):
    hits = rules(cfg, key)
    if not hits:
        raise KeyError(key)
    # 'ex-<company>' rules: the general one ('ex-anything else -> No') comes after specific ones
    return hits[-1] if key == "exemp" else hits[0]


def plain(pattern):
    """Show a stored skill pattern as words: '\\bjava\\b' -> 'java', 'spring\\s*boot' -> 'spring boot'."""
    if "|" in pattern:
        pattern = pattern.split("|")[0]
    s = pattern.replace(r"\b", "").replace(r"\s*/?\s*", "/").replace(r"\s*", " ")
    return re.sub(r"\\(.)", r"\1", s)


def say(text):
    if SOURCE is None:
        print(text)


def section(title):
    if SOURCE is None:
        print(f"\n== {title} ==")
    else:
        SOURCE.section(title)


def raw(label, current):
    """Free-format line ('java=3, sql=2'); empty keeps the current value."""
    if SOURCE is not None:
        return SOURCE.raw(label, current)
    return input(f"{label} [{current}]: ").strip()


def ask(prompt, current=None, hint=""):
    if SOURCE is not None:
        return SOURCE.answer(prompt, current)
    cur = "" if current in (None, "", []) else (", ".join(current) if isinstance(current, list) else str(current))
    shown = f" [{cur}]" if cur else ""
    extra = f" ({hint})" if hint else ""
    v = input(f"{prompt}{extra}{shown}: ").strip()
    if v == "-":
        return None  # "-" clears / leaves unanswered
    return v if v else (current if current not in ("",) else None)


def yes_no(prompt, current=None):
    while True:
        v = ask(prompt, current, "y/n, - to leave unanswered")
        if v is None:
            return None
        s = str(v).strip().lower()
        if s in ("y", "yes"):
            return "Yes"
        if s in ("n", "no"):
            return "No"
        if s == str(current).lower():
            return current
        print("  Please type y or n (or - to leave it unanswered).")


def set_text(cfg, key, text, choose=None):
    text = text if text not in ("", None) else None
    for r in (rules(cfg, key) if key == "serving" else [rule(cfg, key)]):
        if r.get("text") == text:
            continue  # unchanged: keep its options exactly as they are
        r["text"] = text
        r["choose"] = choose if text is not None else None


def set_yes_no(cfg, key, prompt):
    r = rule(cfg, key)
    v = yes_no(prompt, r.get("text"))
    if v != r.get("text"):
        r["text"], r["choose"] = (v, [v]) if v else (None, None)


def ex_employers(cfg):
    """'Are you an ex-<company> employee?': Yes for companies you worked at
    before, No for every other company."""
    answers = cfg["profile"]["answers"]
    current = [r["_ex_company"] for r in answers if r.get("_ex_company")]
    v = ask("Companies you worked at BEFORE your current job, comma separated (Enter = none)",
            current, "for 'Are you an ex-<company> employee?' questions")
    companies = as_list(v)
    answers[:] = [r for r in answers if not r.get("_ex_company")]
    at = next(i for i, r in enumerate(answers) if RULES["exemp"] in r["match"][0])
    for c in reversed(companies):
        words = re.findall(r"[a-z0-9]+", c.lower())
        if not words:
            continue
        name = r"\s*".join(map(re.escape, words))
        answers.insert(at, {
            "match": [rf"\bex[- ]?{name}", rf"(previously|earlier|ever|before) (worked|employed) (with|for|at|in) {name}",
                      rf"(worked|employed) (with|for|at|in) {name}.*(before|earlier|previously|ever)"],
            "text": f"Yes, ex-{c} employee", "choose": ["Yes"], "_ex_company": c})
    r = rule(cfg, "exemp")
    if r.get("text") != "No":
        r["text"], r["choose"] = "No", ["No"]


def lakh_choices(x):
    f = math.floor(x)
    five = 5 * math.floor(x / 5)
    return [f"{x:g}", f"{f}-{f + 1}", f"{five}-{five + 5}", f"{max(f - 2, 0)}-{f + 2}",
            f"above {max(five, 1)}", f"more than {max(five, 1)}"]


def as_list(v):
    if v in (None, ""):
        return []
    if isinstance(v, list):
        return v
    return [s.strip() for s in str(v).split(",") if s.strip()]


def skill_pattern(name):
    """'pl/sql' -> a pattern that also matches 'plsql', 'pl sql'; short words get word boundaries."""
    n = name.strip().lower()
    if re.fullmatch(r"pl\s*/?\s*sql", n):
        return r"pl\s*/?\s*sql|plsql"
    esc = re.escape(n).replace(r"\ ", r"\s*")
    if len(n) > 4:
        return esc
    # short names ("sql", "git", "c#"): whole word only; \b only next to letters/digits
    return (r"\b" if n[:1].isalnum() else "") + esc + (r"\b" if n[-1:].isalnum() else "")


def details(cfg):
    p, nk, li = cfg["profile"], cfg["naukri"], cfg["linkedin"]
    say("\nPress Enter to keep the value in [brackets]. Type - to leave a question unanswered\n"
        "(jobs that ask it are then skipped and the question shows up in the daily report).")

    section("About you")
    set_text(cfg, "name", ask("Full name", rule(cfg, "name")["text"]))
    v = ask("Mobile number", rule(cfg, "phone")["text"])
    set_text(cfg, "phone", v)
    v = ask("Date of birth", p.get("birth_date"), "YYYY-MM-DD")
    if v and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        p["birth_date"] = v
        y, m, d = v.split("-")
        set_text(cfg, "dob", f"{d}/{m}/{y}", [f"{d}/{m}/{y}", f"{d}-{m}-{y}", y])
    elif v is None:
        p["birth_date"] = None
        set_text(cfg, "dob", None)
    v = ask("Current city", rule(cfg, "location")["text"])
    set_text(cfg, "location", v, [v] if v else None)
    v = ask("LinkedIn profile URL", rule(cfg, "linkedin")["text"])
    set_text(cfg, "linkedin", v)
    if rules(cfg, "gender"):  # asked, never guessed from the name
        v = ask("Gender", rule(cfg, "gender")["text"], "Male / Female, or leave empty")
        set_text(cfg, "gender", v, [v, v[:1]] if v else None)

    section("Work")
    v = ask("Total experience in years", p.get("total_years_text"), "e.g. 3 or 4.5")
    if v:
        p["total_years_text"] = str(v)
        if p.get("my_years") != float(v):
            p["my_years"] = float(v)
        set_text(cfg, "total", str(v), [str(v), f"{math.floor(float(v))}", f"{math.floor(float(v))}+"])
    v = ask("Current company", rule(cfg, "company")["text"])
    set_text(cfg, "company", v, [v] if v else None)
    v = ask("Current designation", rule(cfg, "designation")["text"])
    set_text(cfg, "designation", v, [v] if v else None)
    set_yes_no(cfg, "employed", "Currently employed?")
    v = ask("Highest qualification", rule(cfg, "qualification")["text"], "e.g. B.Tech in Computer Engineering")
    if v:
        short = [w for w in ("B.Tech", "B.E", "M.Tech", "MCA", "BCA", "B.Sc", "M.Sc", "MBA") if w.lower().replace(".", "") in v.lower().replace(".", "")]
        set_text(cfg, "qualification", v, short + ["Bachelor", "Graduate"])
    else:
        set_text(cfg, "qualification", None)
    v = ask("Graduation year", rule(cfg, "gradyear")["text"])
    set_text(cfg, "gradyear", v, [v] if v else None)
    v = ask("Graduation percentage", rule(cfg, "cgpa")["text"], "e.g. 75")
    if v:
        n = math.floor(float(v))
        set_text(cfg, "cgpa", str(v), [str(v), f"{10 * (n // 10)}-{10 * (n // 10) + 10}", f"above {10 * (n // 10)}", "above 60"])
    else:
        set_text(cfg, "cgpa", None)
    v = ask("Reason for job change (one sentence)", rule(cfg, "reason")["text"])
    set_text(cfg, "reason", v)

    section("Salary (lakhs per year)")
    for key, label in (("current_ctc", "Current CTC"), ("fixed", "Fixed part of current CTC"), ("expected", "Expected CTC")):
        v = ask(label, rule(cfg, key)["text"], "e.g. 9.5")
        if v:
            set_text(cfg, key, str(v), lakh_choices(float(v)))
        else:
            set_text(cfg, key, None)

    section("Notice period")
    v = ask("Notice period in days", rule(cfg, "notice")["text"], "e.g. 30, 60, 90")
    if v:
        d = int(float(v))
        months = round(d / 30)
        set_text(cfg, "notice", str(d), [f"{d} days", f"{months} month" + ("s" if months != 1 else ""), str(d)])
        imm = rule(cfg, "immediate")
        if imm.get("text") is None:
            imm["text"], imm["choose"] = ("Yes", ["Yes"]) if d <= 15 else ("No", ["No"])
    else:
        set_text(cfg, "notice", None)
    set_yes_no(cfg, "immediate", "Can you join immediately?")
    v = ask("Serving notice? (No, or e.g. 'Yes, last working day 31/01/2027')", rule(cfg, "serving")["text"])
    yn = str(v or "").split(",")[0].strip().capitalize()
    set_text(cfg, "serving", v, [yn] if yn in ("Yes", "No") else None)

    section("Preferences")
    set_yes_no(cfg, "relocate", "Willing to relocate?")
    set_yes_no(cfg, "wfo", "OK with work from office / hybrid?")
    set_yes_no(cfg, "contract", "OK with contract / C2H roles?")
    set_yes_no(cfg, "dayshift", "OK with general / day shift?")
    set_yes_no(cfg, "night", "OK with night / rotational / US-hours shifts?")
    ex_employers(cfg)

    section("Skills")
    shown = [plain(s) for s in p.get("cv_skills", [])]
    v = ask("All technical skills on your CV, comma separated", shown, "e.g. java, spring boot, sql, git")
    if v is not None and v is not shown:
        p["cv_skills"] = [skill_pattern(s) for s in as_list(v)]
    cur = ", ".join(f"{plain(k)}={y:g}" for k, y in p.get("skill_years", {}).items())
    say("Years per skill, e.g.  java=3, spring boot=2, sql=3   (anything not listed counts as 0)")
    v = raw("Years per skill", cur)
    if v:
        sy = {}
        for part in v.split(","):
            if "=" in part:
                k, y = part.rsplit("=", 1)
                try:
                    yf = float(y)
                    sy[skill_pattern(k)] = int(yf) if yf.is_integer() else yf
                except ValueError:
                    print(f"  skipped {part!r} (years must be a number)")
        # longer (more specific) skill names first, so they win over short ones
        p["skill_years"] = dict(sorted(sy.items(), key=lambda kv: -len(kv[0])))

    section("Which jobs")
    # unchanged lists are kept as they are (they may hold regexes such as \\bhr\\b)
    for key, prompt, hint in (("title_include", "Words a job title must contain, comma separated", "e.g. java, backend"),
                              ("title_exclude", "Words that rule a job out, comma separated", ""),
                              ("locations_ok", "Cities you accept (add 'remote' for remote jobs)", ""),
                              ("company_exclude", "Companies never to apply to, comma separated", ""),
                              ("jd_red_flags", "Words in a job description that rule it out, comma separated",
                               "e.g. bond, rotational shifts")):
        cur = p.get(key)
        v = ask(prompt, cur, hint)
        if v is not None and v is not cur and as_list(v) != cur:
            p[key] = [s.lower() for s in as_list(v)]

    if SOURCE is not None or nk.get("enabled") or nk.get("refresh_enabled"):
        section("Naukri searches")
        cur = ", ".join(f"{s['keyword']}@{s.get('location') or 'remote'}" for s in nk.get("searches", []))
        say("Format: keyword@city, keyword@remote   e.g.  java developer@pune, java developer@remote")
        v = raw("Naukri searches", cur)
        if v:
            out = []
            for part in v.split(","):
                kw, _, city = part.partition("@")
                if kw.strip():
                    city = city.strip().lower()
                    out.append({"keyword": kw.strip().lower(), "remote": True} if city in ("", "remote")
                               else {"keyword": kw.strip().lower(), "location": city})
            nk["searches"] = out

    if SOURCE is not None or li.get("enabled"):
        section("LinkedIn")
        v = ask("LinkedIn city id (geoId)", li.get("geo_id"), "search jobs on LinkedIn in your city, copy the number after geoId=")
        if v:
            li["geo_id"] = str(v)
        cur = ", ".join(s["keywords"] + ("@remote" if s.get("remote") else "") for s in li.get("searches", []))
        say("Format: keywords, keywords@remote   e.g.  java developer, java developer@remote")
        v = raw("LinkedIn searches", cur)
        if v:
            li["searches"] = [{"keywords": k.split("@")[0].strip().lower(), **({"remote": True} if k.strip().endswith("@remote") else {})}
                              for k in v.split(",") if k.strip()]
        v = ask("Max LinkedIn applications per day", li.get("max_applications"), "1-5")
        if v:
            li["max_applications"] = max(1, min(5, int(float(v))))


def add_answer(cfg):
    print("\nPaste the question exactly as the daily report shows it (under 'Questions with no saved answer').")
    q = input("Question: ").strip()
    if not q:
        return False
    # Match on the first ~8 words, case-insensitive, with flexible spacing/punctuation.
    words = re.findall(r"[a-z0-9]+", q.lower())[:8]
    pattern = r"\W+".join(re.escape(w) for w in words)
    print("Answer to type into text boxes (e.g. 5, Yes, Pune).")
    text = input("Answer: ").strip()
    if not text:
        return False
    extra = input("If it's a multiple-choice question, other acceptable options, comma separated (Enter to skip): ").strip()
    choose = [text] + as_list(extra)
    cfg["profile"]["answers"].insert(0, {"match": [pattern], "text": text, "choose": choose, "_question": q})
    print(f"Added: questions like {q[:60]!r} -> {text}")
    return True


def show(cfg):
    p = cfg["profile"]
    filled = [r for r in p["answers"] if r.get("text")]
    empty = [r.get("_fill", r["match"][0])[:60] for r in p["answers"] if not r.get("text")]
    print(f"\nNaukri refresh: {cfg['naukri'].get('refresh_enabled')}, Naukri apply: {cfg['naukri'].get('enabled')}, "
          f"LinkedIn apply: {cfg['linkedin'].get('enabled')}")
    print(f"Experience: {p.get('total_years_text')} years; CV skills: {len(p.get('cv_skills', []))}; "
          f"skill years: {len(p.get('skill_years', {}))}")
    print(f"Answers filled: {len(filled)} of {len(p['answers'])}")
    if empty:
        print("Unanswered (those jobs get skipped):")
        for e in empty:
            print("  -", e)


def main():
    cmd = (sys.argv[1:] or ["details"])[0]
    cfg = load()
    if cmd == "details":
        details(cfg)
        save(cfg)
    elif cmd == "answer":
        changed = False
        while add_answer(cfg):
            changed = True
            if input("Add another? (y/n): ").strip().lower() not in ("y", "yes"):
                break
        if changed:
            save(cfg)
    elif cmd == "parts":  # parts <naukri refresh y/n> <naukri apply y/n> <linkedin apply y/n>
        r, a, l = (sys.argv[2:5] + ["", "", ""])[:3]
        if r:
            cfg["naukri"]["refresh_enabled"] = r.lower().startswith("y")
        if a:
            cfg["naukri"]["enabled"] = a.lower().startswith("y")
        if l:
            cfg["linkedin"]["enabled"] = l.lower().startswith("y")
        save(cfg)
    elif cmd == "show":
        show(cfg)
    elif cmd == "form":
        import details_form
        if not FORM_FILE.exists():
            details_form.write_form(cfg, FORM_FILE)
        print(FORM_FILE)
    elif cmd == "form-read":
        import details_form
        sys.exit(details_form.apply_form(Path(sys.argv[2]) if len(sys.argv) > 2 else FORM_FILE))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
