"""Apply to matching Naukri jobs ("easy apply" only), once a day.

Searches Naukri for the keywords in apply_config.json (jobs posted in the last
day), keeps jobs whose title, experience range and location match, and applies
to up to max_applications of them. Naukri's application questions (chatbot
drawer) are answered from the "answers" / "skill_years" sections of the config;
if a question has no saved answer the job is skipped and the question is
logged in the report so you can add an answer.

Same session handling and env vars as update_naukri.py (NAUKRI_EMAIL,
NAUKRI_PASSWORD, NAUKRI_STATE_IN, NAUKRI_STATE_OUT, HEADLESS, BROWSER_CHANNEL,
INTERACTIVE). Extra:
  DRY_RUN=1        find and filter jobs, but don't click Apply
  APPLY_CONFIG     path to the config (default apply_config.json)
Writes report.md (also appended to the GitHub run summary) and saves the
question drawer HTML to screenshots/ whenever it meets something unknown.
"""
import json
import os
import random
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import sync_playwright

from update_naukri import INTERACTIVE, SHOTS, check_blocked, ensure_session, save_session, shot

def load_config():
    """One file (APPLY_CONFIG or apply_config.json next to this script), or the
    template layout: profile.json (shared) + naukri/naukri.json + linkedin/linkedin.json."""
    here = Path(__file__).resolve().parent
    read = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
    if os.environ.get("APPLY_CONFIG"):
        return read(os.environ["APPLY_CONFIG"])
    if (here / "apply_config.json").is_file():
        return read(here / "apply_config.json")
    root = here.parent if (here.parent / "profile.json").is_file() else here
    cfg = read(root / "profile.json")
    if (root / "naukri" / "naukri.json").is_file():
        cfg.update(read(root / "naukri" / "naukri.json"))
    if (root / "linkedin" / "linkedin.json").is_file():
        cfg["linkedin"] = read(root / "linkedin" / "linkedin.json")
    return cfg


CFG = load_config()
DRY_RUN = os.environ.get("DRY_RUN") == "1"
if os.environ.get("MAX_APPLICATIONS", "").isdigit():
    CFG["max_applications"] = int(os.environ["MAX_APPLICATIONS"])

DRAWER = "[class*='chatbot_Drawer'], [class*='chatbot_drawer'], .chatbot_DrawerContentWrapper"
SUCCESS_RX = re.compile(r"successfully applied|applied to |application (has been )?(sent|submitted)", re.I)


QA_LOG = []  # (job tag, question, answer) for the report


class Skip(Exception):
    pass


def pause(a=2.0, b=5.0):
    time.sleep(random.uniform(a, b))


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


HISTORY = Path(os.environ.get("APPLY_HISTORY", "history.json"))


def load_history():
    try:
        return json.loads(HISTORY.read_text(encoding="utf-8"))
    except Exception:
        return {}


def search_url(s, page_no=1):
    # No jobAge filter: Naukri's "freshness" filter wrecks relevance ranking
    # (a PL/SQL search returns Perl/Java/PM roles). history.json skips jobs
    # already handled instead.
    kw, loc = s["keyword"], s.get("location", "")
    path = f"{slug(kw)}-jobs" + (f"-in-{slug(loc)}" if loc else "") + (f"-{page_no}" if page_no > 1 else "")
    q = f"k={quote(kw)}&experience={int(CFG['my_years'])}"
    if loc:
        q += f"&l={quote(loc)}"
    if s.get("remote"):
        q += "&wfhType=2"
    return f"https://www.naukri.com/{path}?{q}"


def rx_any(patterns, text):
    return any(re.search(p, text, re.I) for p in patterns)


def exp_ok(exp_text):
    m = re.search(r"(\d+)\s*-\s*(\d+)", exp_text or "")
    if not m:
        return True
    lo, hi = int(m.group(1)), int(m.group(2))
    y = CFG["my_years"]
    return lo <= y + CFG.get("exp_slack", 1) and hi >= y - CFG.get("exp_slack", 1)


def age_days(posted):
    """'Just now' / 'Today' / '3 days ago' / '30+ Days Ago' -> days (unknown -> 0)."""
    p = (posted or "").lower()
    m = re.search(r"(\d+)\s*\+?\s*(day|week|month)", p)
    if not m:
        return 0
    n = int(m.group(1)) * {"day": 1, "week": 7, "month": 30}[m.group(2)]
    return n + (1 if "+" in p else 0)


def collect_jobs(page, history):
    jobs, seen = [], set(history)
    for s, page_no in [(s, n) for s in CFG["searches"] for n in range(1, CFG.get("pages_per_search", 2) + 1)]:
        url = search_url(s, page_no)
        resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
        check_blocked(page, resp)
        try:
            page.wait_for_selector(".srp-jobtuple-wrapper", timeout=15000)
        except Exception:
            print(f"No results for {s['keyword']!r} {s.get('location', '')!r}")
            continue
        cards = page.eval_on_selector_all(
            ".srp-jobtuple-wrapper",
            """els => els.map(e => ({
                id: e.dataset.jobId,
                title: e.querySelector('a.title')?.textContent.trim() || '',
                url: e.querySelector('a.title')?.href || '',
                company: e.querySelector('.comp-name')?.textContent.trim() || '',
                exp: e.querySelector('.expwdth')?.textContent.trim() || '',
                loc: e.querySelector('.locWdth, .loc-wrap')?.textContent.trim() || '',
                posted: e.querySelector('.job-post-day, [class*=post-day]')?.textContent.trim() || ''
            }))""",
        )
        kept, reasons = 0, {}
        for c in cards:
            if not c["id"] or c["id"] in seen or not c["url"]:
                continue
            seen.add(c["id"])
            why = None
            if not rx_any(CFG["title_include"], c["title"]):
                why = "title"
            elif rx_any(CFG["title_exclude"], c["title"]):
                why = "title excluded"
            elif rx_any(CFG.get("company_exclude", []), c["company"]):
                why = "company excluded"
            elif not exp_ok(c["exp"]):
                why = f"experience {c['exp']}"
            elif CFG.get("locations_ok") and not rx_any(CFG["locations_ok"], c["loc"]):
                why = f"location {c['loc']}"
            elif age_days(c["posted"]) > CFG.get("max_age_days", 30):
                why = f"old {c['posted']}"
            if why is None:
                jobs.append(c)
                kept += 1
            else:
                key = why.split(" ")[0] if why.startswith(("experience", "location", "old")) else why
                reasons[key] = reasons.get(key, 0) + 1
        print(f"Search {s['keyword']!r} {s.get('location') or ('remote' if s.get('remote') else '')!r} p{page_no}: "
              f"{len(cards)} results, {kept} kept, dropped: {reasons}")
        pause()
    return jobs


# ---------- answering the question drawer ----------

def find_answer(question):
    q = question.lower()
    # "How many years of experience (in X)?" -> a number, before the yes/no rules.
    if re.search(r"how many years|years of (work |relevant |professional )?experience|no\.? of years|\byrs\b|experience in years", q):
        skill_part = re.search(r"\b(in|with|on|using|of working)\b (?!years)(.+)", q)
        if skill_part:
            for pat, yrs in CFG["skill_years"].items():
                if re.search(pat, skill_part.group(2), re.I):
                    return {"text": str(yrs), "choose": [str(yrs), str(int(yrs))]}
        # Total experience only when no specific skill is named ("... in total",
        # "... in the IT industry"); LinkedIn's "years of work experience do you
        # have with X" is about X, not the total.
        generic = not skill_part or re.match(
            r"\s*(total|overall|the it industry|it industry|it\b|software|the industry|this (field|domain|role)"
            r"|your career|professional|work\b|all)", skill_part.group(2))
        if generic or re.search(r"\btotal\b|\boverall\b", q):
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
    for rule in CFG["answers"]:
        if rx_any(rule["match"], q):
            return fill_age(rule)
    if yes_no:
        return {"text": "No", "choose": ["No"]}
    return None


YES_NO_RX = (r"hands[- ]on|worked (on|with)|experience (in|with|on)|familiar(ity)? with|knowledge (of|in)"
             r"|proficien|do you have .*(experience|knowledge|exposure)")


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


def drawer_state(page):
    """Return (question, kind, options) for the current drawer step."""
    return page.evaluate(
        """(sel) => {
        const d = document.querySelector(sel.split(', ').find(s => document.querySelector(s)) || sel);
        if (!d) return null;
        const vis = e => e && e.offsetParent !== null;
        const bots = [...d.querySelectorAll("[class*='botMsg'], li[class*='botItem']")].filter(vis);
        const question = bots.length ? bots[bots.length - 1].innerText.trim() : '';
        const radios = [...d.querySelectorAll("input[type=radio]")].filter(r => vis(r) || vis(r.parentElement));
        const checks = [...d.querySelectorAll("input[type=checkbox]")].filter(r => vis(r) || vis(r.parentElement));
        const chips = [...d.querySelectorAll("[class*='chatbot_Chip'], [class*='chipItem'], [class*='suggestedChip']")]
            .filter(vis).filter(c => !/skip this question/i.test(c.innerText));
        const label = i => (d.querySelector(`label[for="${i.id}"]`)?.innerText || i.value || i.parentElement.innerText || '').trim();
        let kind = 'text', options = [];
        if (radios.length) { kind = 'radio'; options = radios.map(label); }
        else if (checks.length) { kind = 'checkbox'; options = checks.map(label); }
        else if (chips.length) { kind = 'chip'; options = chips.map(c => c.innerText.trim()); }
        const text = d.querySelector("[contenteditable='true'], textarea, input[type=text], input[type=number]");
        if (kind === 'text' && !vis(text)) kind = 'none';
        return {question, kind, options};
    }""",
        DRAWER,
    )


def pick(options, wanted):
    for w in wanted:
        for i, o in enumerate(options):
            if o.strip().lower() == w.lower():
                return i
    for w in wanted:
        for i, o in enumerate(options):
            if w.lower() in o.lower():
                return i
    return None


def dump_drawer(page, name):
    try:
        html = page.eval_on_selector(DRAWER, "e => e.outerHTML")
        (SHOTS / f"{name}.html").write_text(html, encoding="utf-8")
    except Exception:
        pass
    shot(page, name)


def answer_step(page, st, tag):
    rule = find_answer(st["question"])
    if rule is None or not (rule.get("text") or rule.get("choose")):
        raise Skip(f"unknown question: {st['question'][:200]}")
    print(f"  Q: {st['question'][:150]!r} [{st['kind']}] -> {rule.get('text') or rule.get('choose')}")
    QA_LOG.append((tag, st["question"][:150], str(rule.get("text") or rule.get("choose"))))
    d = page.locator(DRAWER).first
    if st["kind"] in ("radio", "checkbox", "chip"):
        i = pick(st["options"], rule.get("choose") or [rule.get("text", "")])
        if i is None:
            raise Skip(f"no matching option for {st['question'][:120]!r} in {st['options']}")
        if st["kind"] == "chip":
            opt = st["options"][i]
            d.locator("[class*='chatbot_Chip'], [class*='chipItem'], [class*='suggestedChip']").filter(
                has_text=re.compile(r"^\s*" + re.escape(opt) + r"\s*$")).first.click()
        else:
            inp = d.locator(f"input[type={st['kind']}]").nth(i)
            iid = inp.get_attribute("id")
            lab = d.locator(f"label[for='{iid}']") if iid else None
            (lab.first if lab is not None and lab.count() else inp).click(force=True)
    elif st["kind"] == "text":
        box = d.locator("[contenteditable='true'], textarea, input[type=text], input[type=number]").first
        box.click()
        page.keyboard.type(str(rule["text"]), delay=40)
    else:
        dump_drawer(page, f"{tag}_unknown_input")
        raise Skip(f"unrecognised input for {st['question'][:120]!r}")
    pause(0.8, 1.6)
    send = d.locator("[class*='sendMsg'], button:has-text('Save'), button:has-text('Submit')")
    if send.count():
        send.first.click()
    elif st["kind"] == "text":
        page.keyboard.press("Enter")


def applied_ok(page):
    try:
        body = page.inner_text("body")
    except Exception:
        return False
    return bool(SUCCESS_RX.search(body)) or "saveApply" in page.url or "/myapply" in page.url


def score_skills(chips, jd_text):
    """Share of the job's technical skills that appear in the CV.

    Uses the job's key-skill chips (soft/generic ones ignored). If it has fewer
    than 3 technical chips, also counts the known technologies mentioned in the
    description. Returns (score 0..1, short explanation).
    """
    cv, neutral = CFG["cv_skills"], CFG["neutral_skills"]
    terms = [c.strip().lower() for c in chips if c.strip()]
    terms = [t for t in terms if not rx_any(neutral, t)]
    if len(terms) < 3:
        jd = jd_text.lower()
        for pat in cv + CFG["other_tech"]:
            m = re.search(pat, jd, re.I)
            if m and not any(re.search(pat, t, re.I) for t in terms):
                terms.append(m.group(0).lower())
    if not terms:
        return 0.0, "no technical skills listed"
    hit = [t for t in terms if rx_any(cv, t)]
    miss = [t for t in terms if t not in hit]
    return len(hit) / len(terms), f"{len(hit)}/{len(terms)}; missing: {', '.join(miss[:6]) or 'none'}"


def jd_match(page):
    chips = page.eval_on_selector_all(
        "[class*='key-skill'] a, [class*='key-skill'] [class*='chip']",
        "els => [...new Set(els.map(e => e.innerText.trim()))]",
    )
    try:
        jd = page.inner_text("[class*='job-desc-container'], [class*='JDC'], section[class*='job-desc']")
    except Exception:
        jd = ""
    return score_skills(chips, jd)


def apply_job(page, job, tag):
    resp = page.goto(job["url"], wait_until="domcontentloaded", timeout=60000)
    check_blocked(page, resp)
    pause(2, 4)
    if page.locator("#company-site-button, button:has-text('Apply on company site')").count():
        raise Skip("company-site apply")
    btn = page.locator("#apply-button")
    if not btn.count():
        if page.locator("#already-applied, button:has-text('Applied')").count():
            raise Skip("already applied")
        raise Skip("no Apply button")
    score, detail = jd_match(page)
    job["match"] = score
    print(f"  match {score:.0%} ({detail})")
    if score < CFG.get("min_match", 0.6):
        raise Skip(f"low CV match {score:.0%} < {CFG.get('min_match', 0.6):.0%} ({detail})")
    if DRY_RUN:
        raise Skip(f"dry run (match {score:.0%})")
    btn.first.click()
    pause(3, 5)
    last_q, repeats = None, 0
    for _ in range(25):
        if applied_ok(page):
            return
        if not page.locator(DRAWER).count():
            pause(2, 3)
            if applied_ok(page):
                return
            if not page.locator(DRAWER).count():
                shot(page, f"{tag}_no_result")
                raise Skip("clicked Apply but saw no confirmation or questions")
        st = drawer_state(page)
        if not st or st["kind"] == "none":
            pause(1.5, 2.5)
            continue
        if st["question"] == last_q:
            repeats += 1
            if repeats >= 2:
                dump_drawer(page, f"{tag}_stuck")
                raise Skip(f"answer not accepted: {st['question'][:150]!r}")
        else:
            last_q, repeats = st["question"], 0
        try:
            answer_step(page, st, tag)
        except Skip:
            dump_drawer(page, f"{tag}_question")
            raise
        pause(2, 3.5)
    dump_drawer(page, f"{tag}_too_many")
    raise Skip("too many question steps")


def write_report(applied, skipped, unknown, title="Naukri auto-apply"):
    lines = [f"## {title}: {len(applied)} applied" + (" (dry run)" if DRY_RUN else ""), ""]
    if applied:
        lines += ["### Applied", ""] + [f"- [{j['title']} - {j['company']}]({j['url']}) (CV match {j.get('match', 0):.0%})" for j in applied] + [""]
    if QA_LOG:
        lines += ["### Questions answered", ""] + [f"- {t}: {q} -> **{a}**" for t, q, a in QA_LOG] + [""]
    if unknown:
        lines += ["### Questions with no saved answer (add them to apply_config.json)", ""]
        lines += [f"- {q}" for q in sorted(unknown)] + [""]
    if skipped:
        lines += ["### Skipped", ""] + [f"- [{j['title']} - {j['company']}]({j['url']}): {r}" for j, r in skipped] + [""]
    text = "\n".join(lines)
    Path("report.md").write_text(text, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)


def main():
    if not CFG.get("enabled", True):
        print('Auto-apply is off. Fill in apply_config.json, then set "enabled": true.')
        return
    email, password = os.environ.get("NAUKRI_EMAIL"), os.environ.get("NAUKRI_PASSWORD")
    if not email or not password:
        sys.exit("Set NAUKRI_EMAIL and NAUKRI_PASSWORD.")
    headless = os.environ.get("HEADLESS", "0") == "1"
    channel = os.environ.get("BROWSER_CHANNEL", "chrome") or None
    state_in, state_out = os.environ.get("NAUKRI_STATE_IN"), os.environ.get("NAUKRI_STATE_OUT")
    args = ["--disable-blink-features=AutomationControlled"]
    if not headless and not INTERACTIVE:
        args.append("--window-position=-2400,-2400")

    applied, skipped, unknown = [], [], set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, channel=channel, args=args)
        ctx = browser.new_context(
            viewport={"width": 1366, "height": 900}, locale="en-IN", timezone_id="Asia/Kolkata",
            storage_state=state_in if state_in and Path(state_in).is_file() else None,
        )
        ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
        page = ctx.new_page()
        history = load_history()
        final = ("already applied", "company-site apply", "no Apply button", "low CV match")
        try:
            ensure_session(page, email, password)
            jobs = collect_jobs(page, history)
            print(f"{len(jobs)} matching jobs")
            for n, job in enumerate(jobs[: CFG.get("max_job_pages", 45)]):
                if len(applied) >= CFG["max_applications"]:
                    break
                tag = f"job{n:02d}"
                try:
                    apply_job(page, job, tag)
                    applied.append(job)
                    history[job["id"]] = f"applied {time.strftime('%Y-%m-%d')}"
                    print(f"APPLIED: {job['title']} - {job['company']}")
                    shot(page, f"{tag}_applied")
                except Skip as e:
                    reason = str(e)
                    if reason.startswith("unknown question: "):
                        unknown.add(reason.split(": ", 1)[1])
                    if reason.startswith(final):
                        history[job["id"]] = reason
                    skipped.append((job, reason))
                    print(f"skip: {job['title']} - {job['company']}: {reason}")
                pause(4, 9)
            if state_out:
                save_session(ctx, state_out)
        except Exception as e:
            HISTORY.write_text(json.dumps(history), encoding="utf-8")
            shot(page, "error")
            print(f"FAILED: {e}", file=sys.stderr)
            write_report(applied, skipped, unknown)
            sys.exit(1)
        finally:
            browser.close()
    HISTORY.write_text(json.dumps(history), encoding="utf-8")
    write_report(applied, skipped, unknown)


if __name__ == "__main__":
    main()
