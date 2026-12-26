"""LinkedIn Easy Apply, once a day, on your own PC (home IP, real Chrome).

LinkedIn forbids automation and is quick to flag data-centre IPs, so this runs
on the self-hosted runner on your PC, with a small daily cap (config
linkedin.max_applications, default 5) and human-like pauses.

Login: a separate Chrome profile on this PC (LINKEDIN_PROFILE_DIR, default
%LOCALAPPDATA%\\naukri-bot\\linkedin-profile, on a Mac ~/naukri-bot/linkedin-profile).
Sign in once with Job Bot menu option 6 (or linkedin_login.ps1); no LinkedIn password is stored anywhere.

Search filters, CV-skill match (60%), years per skill and answers all come
from apply_config.json, shared with the Naukri bot.

  python linkedin_apply.py           apply (up to the daily cap)
  python linkedin_apply.py --login   open the profile visibly to sign in
  DRY_RUN=1                          fill every form but discard before Submit
  MAX_APPLICATIONS=n                 cap for this run
"""
import json
import os
import random
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlparse, parse_qs

from playwright.sync_api import sync_playwright

# Shared code lives next to this file (flat repo) or in ../naukri (template).
_here = Path(__file__).resolve().parent
for _p in (_here, _here.parent / "naukri"):
    if (_p / "apply_jobs.py").is_file():
        sys.path.insert(0, str(_p))
        break

import apply_jobs as aj  # noqa: E402
from answers import find_answer, pick, rx_any  # noqa: E402  (screening questions; shared with Naukri)
from apply_jobs import CFG, QA_LOG, Skip, record_apply, score_skills, write_report  # noqa: E402

FOUND = 0  # job cards seen in search results (run record)
from update_naukri import SHOTS, shot

LI = CFG["linkedin"]
if os.environ.get("MAX_APPLICATIONS", "").isdigit():
    LI["max_applications"] = int(os.environ["MAX_APPLICATIONS"])
DRY_RUN = aj.DRY_RUN
BASE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "naukri-bot"
PROFILE = Path(os.environ.get("LINKEDIN_PROFILE_DIR", str(BASE / "linkedin-profile")))
HISTORY = Path(os.environ.get("LINKEDIN_HISTORY", str(BASE / "linkedin_history.json")))
INDIA_GEO = "102713980"
RESUME_ERR = re.compile(r"resume|\bcv\b|upload", re.I)


def cv_file():
    """CV for 'please upload your resume' steps: $CV_FILE, else the newest
    PDF/Word file in cv/ (in your private repo) or my-details/ (PC only)."""
    env = os.environ.get("CV_FILE")
    if env and Path(env).is_file():
        return Path(env)
    for folder in (_here / "cv", _here.parent / "cv", _here / "my-details", _here.parent / "my-details"):
        if folder.is_dir():
            files = [f for f in folder.iterdir()
                     if f.suffix.lower() in (".pdf", ".docx") and not f.name.startswith("~$")]
            if files:
                return max(files, key=lambda f: f.stat().st_mtime)
    return None


def pause(a=2.5, b=6.0):
    time.sleep(random.uniform(a, b))


class SessionExpired(RuntimeError):
    pass


# ---------- browser ----------

class ProfileBusy(RuntimeError):
    pass


_LOCK = None  # open lock file while this process uses the Chrome profile


def lock_profile():
    """One Chrome at a time on the bot's LinkedIn profile: a run, the sign-in
    window (--login) and a local run must not share it (that can corrupt the
    profile). The operating system releases the lock when the process ends,
    even after a crash, so it can't get stuck."""
    global _LOCK
    if _LOCK is not None:
        return
    lock = PROFILE.parent / (PROFILE.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        raise ProfileBusy("Another LinkedIn run or the sign-in window is using the bot's Chrome profile; "
                          "this run was skipped. Close it and run again.")
    _LOCK = fh


def open_browser(p, visible):
    lock_profile()
    PROFILE.mkdir(parents=True, exist_ok=True)
    args = ["--disable-blink-features=AutomationControlled"]
    if not visible:
        args.append("--window-position=-2400,-2400")
    ctx = p.chromium.launch_persistent_context(
        str(PROFILE), channel="chrome", headless=False, args=args,
        viewport={"width": 1366, "height": 900}, locale="en-IN", timezone_id="Asia/Kolkata",
    )
    ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
    return ctx, (ctx.pages[0] if ctx.pages else ctx.new_page())


def check_session(page):
    page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=60000)
    pause(1.5, 2.5)
    u = page.url
    if any(s in u for s in ("/login", "/checkpoint", "/authwall", "/uas/")):
        raise SessionExpired(
            "LinkedIn is not signed in (or asked for a security check). "
            "On that computer choose 6 in the Job Bot menu (or run linkedin_login.ps1 on Windows).")


def login_mode():
    try:
        lock_profile()
    except ProfileBusy:
        sys.exit("A LinkedIn run is using the bot's Chrome profile right now. Wait for it to finish, then sign in again.")
    with sync_playwright() as p:
        ctx, page = open_browser(p, visible=True)
        page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
        print(">>> Sign in to LinkedIn in the Chrome window (complete any PIN/security check).")
        print(">>> Waiting up to 10 minutes...")
        try:
            page.wait_for_url(re.compile(r"linkedin\.com/(feed|jobs|in/|mynetwork)"), timeout=600000)
            pause(3, 4)
            print("Signed in. The session is saved in", PROFILE)
        finally:
            ctx.close()


# ---------- finding jobs ----------

def geo_ids():
    """geo_id may hold several city ids, comma separated ("114806696,106164952")."""
    return [g.strip() for g in str(LI.get("geo_id", "")).split(",") if g.strip()]


def search_list():
    """Each search once per city id (remote searches once, India-wide)."""
    out = []
    for s in LI["searches"]:
        if s.get("remote"):
            out.append(dict(s))
        else:
            out += [dict(s, geo=g) for g in geo_ids()]
    return out


def search_url(s):
    q = f"keywords={quote(s['keywords'])}&f_AL=true&f_TPR={LI.get('date_posted', 'r604800')}"
    q += f"&geoId={INDIA_GEO}&f_WT=2" if s.get("remote") else f"&geoId={s.get('geo') or geo_ids()[0]}"
    return f"https://www.linkedin.com/jobs/search/?{q}"


def parse_card(text):
    lines = [l.strip() for l in text.split("\n") if l.strip() and l.strip() != "·"]
    if not lines:
        return None
    title = re.sub(r"^Selected,\s*", "", lines[0])
    title = re.sub(r"\s*\(Verified job\)\s*$", "", title).strip()
    i = 2 if len(lines) > 1 and lines[1] == title else 1
    company = lines[i] if len(lines) > i else ""
    loc = lines[i + 1] if len(lines) > i + 1 else ""
    applied = any(re.match(r"^Applied\b", l) for l in lines)
    return {"title": title, "company": company, "loc": loc, "applied": applied}


def job_key(info):
    return f"{info['title'].lower()}|{info['company'].lower()}"


def current_job_id(page):
    return (parse_qs(urlparse(page.url).query).get("currentJobId") or [None])[0]


def collect_jobs(page, history):
    """Read all cards' text at once, filter on it, and click only the cards that
    pass (clicking is how the new search page reveals the job id). Stops once
    there are enough candidates."""
    jobs, seen = [], set(history)
    want = LI["max_applications"] * LI.get("candidates_per_application", 3)
    cards_sel = "main div[role=button][componentkey]"
    for s in search_list():
        if len(jobs) >= want:
            break
        page.goto(search_url(s), wait_until="domcontentloaded", timeout=60000)
        # Job cards end with "Easy Apply" (search is filtered to Easy Apply); not
        # all show a "... ago" date, and the filter widgets match cards_sel too.
        cards = page.locator(cards_sel).filter(has_text=re.compile(r"Easy Apply"))
        try:
            cards.first.wait_for(state="attached", timeout=20000)
        except Exception:
            shot(page, f"search_empty_{len(jobs)}")
            print(f"Search {s['keywords']!r}: no results")
            continue
        # The list only renders cards that have been on screen: scroll through
        # every card (placeholders included) so all ~25 get their text.
        page.evaluate("""async (sel) => {
            for (let pass = 0; pass < 2; pass++) {
                for (const c of document.querySelectorAll(sel)) {
                    c.scrollIntoView({block: 'center'});
                    await new Promise(r => setTimeout(r, 110));
                }
            }
        }""", cards_sel)
        time.sleep(random.uniform(0.4, 0.8))
        texts = cards.evaluate_all("els => els.map(e => e.innerText)")
        global FOUND
        FOUND += len(texts)
        kept, reasons = 0, {}
        for i, text in enumerate(texts[:25]):
            if len(jobs) >= want:
                break
            info = parse_card(text)
            if not info:
                continue
            key = job_key(info)
            why = None
            if key in seen:
                why = "seen"
            elif info["applied"]:
                why = "already applied"
                history[key] = why
            elif not rx_any(CFG["title_include"], info["title"]):
                why = "title"
            elif rx_any(CFG["title_exclude"], info["title"]):
                why = "title excluded"
            elif rx_any(CFG.get("company_exclude", []), info["company"]):
                why = "company excluded"
            elif CFG.get("locations_ok") and not rx_any(CFG["locations_ok"], info["loc"]):
                why = "location"
            seen.add(key)
            if why:
                reasons[why] = reasons.get(why, 0) + 1
                continue
            before = current_job_id(page)
            try:
                card = cards.nth(i)
                card.scroll_into_view_if_needed(timeout=4000)
                card.click(timeout=4000)
            except Exception:
                continue
            jid = None
            for _ in range(10):  # the URL updates within a second
                time.sleep(0.25)
                jid = current_job_id(page)
                if jid and jid != before:
                    break
            if not jid or jid == before and i > 0 or jid in seen:
                continue
            seen.add(jid)
            info.update(id=jid, key=key, url=f"https://www.linkedin.com/jobs/view/{jid}/")
            jobs.append(info)
            kept += 1
            time.sleep(random.uniform(0.4, 0.9))
        print(f"Search {s['keywords']!r}{' (remote)' if s.get('remote') else ' geo ' + s.get('geo', '')}: {len(texts)} cards, "
              f"{kept} kept, dropped: {reasons}")
        pause(1.0, 2.0)
    return jobs


# ---------- the Easy Apply form ----------

FIELDS_JS = """d => [...d.querySelectorAll('input:not([type=hidden]), select, textarea')].map((e, i) => {
    const byFor = e.id ? (d.querySelector(`label[for="${CSS.escape(e.id)}"]`)?.innerText || '') : '';
    const isChoice = e.type === 'radio' || e.type === 'checkbox';
    // "Location (city)*" is a suggestion box whose label is only text above it
    const suggests = e.getAttribute('aria-autocomplete') === 'list';
    let near = '';
    if (suggests && !byFor && !e.getAttribute('aria-label')) {
        for (let p = e.parentElement; p && p !== d && !near; p = p.parentElement) {
            if (p.querySelectorAll('input:not([type=hidden]), select, textarea').length > 1) break;
            near = (p.innerText || '').trim().split('\\n')[0];
        }
    }
    return {
        i, tag: e.tagName.toLowerCase(), type: e.type || '', name: e.name || '',
        q: ((isChoice ? e.getAttribute('aria-label') : (e.getAttribute('aria-label') || byFor || near))
             || e.closest('fieldset')?.querySelector('legend')?.innerText || '').replace(/\\*/g, '').trim(),
        opt: isChoice ? (byFor || e.parentElement?.parentElement?.innerText || '').trim() : '',
        value: e.value || '', checked: !!e.checked,
        suggests,
        required: e.required || e.getAttribute('aria-required') === 'true' || near.endsWith('*'),
        invalid: e.getAttribute('aria-invalid') === 'true',
        options: e.tagName === 'SELECT' ? [...e.options].map(o => o.text.trim()) : [],
        selectedIndex: e.tagName === 'SELECT' ? e.selectedIndex : -1,
        visible: !!(e.offsetParent || e.getClientRects().length),
    };
})"""


def dialog(page):
    return page.locator("dialog[open]").last


def year_text(q, ans):
    """LinkedIn's 'years' boxes usually want a whole number."""
    if re.search(r"\byears?\b", q, re.I) and re.fullmatch(r"\d+(\.\d+)?", str(ans)):
        return str(int(float(ans)))
    return str(ans)


def answer_of(q):
    rule = find_answer(q)
    if not rule or not (rule.get("text") or rule.get("choose")):
        return None
    return rule


def set_checked(el, value):
    """Tick/untick a radio or checkbox that may be scrolled out of view."""
    try:
        el.scroll_into_view_if_needed(timeout=3000)
        el.set_checked(value, force=True, timeout=3000)
    except Exception:
        el.evaluate("(e, v) => { if (e.checked !== v) e.click(); }", value)


def choose_suggestion(page, el, val):
    """Type into a suggestion box (city) and click the first suggestion that starts
    with your answer; LinkedIn ignores text that isn't chosen from its list."""
    el.fill(val)
    options = dialog(page).locator("[role=option]").filter(has_text=re.compile(rf"^\s*{re.escape(val)}\b", re.I))
    try:
        options.first.wait_for(timeout=6000)
        text = " ".join(options.first.inner_text().split())
        options.first.click(timeout=3000)
        return text
    except Exception:
        return None


def fill_page(page, tag):
    d = dialog(page)
    fields = d.evaluate(FIELDS_JS)
    inputs = d.locator("input:not([type=hidden]), select, textarea")
    groups = {}
    for f in fields:
        if not f["visible"] and f["type"] not in ("radio", "checkbox"):
            continue
        el = inputs.nth(f["i"])
        q = f["q"]
        if f["type"] in ("radio", "checkbox"):
            groups.setdefault((f["type"], f["name"] or q), []).append(f)
            continue
        if f["tag"] == "select":
            placeholder = f["selectedIndex"] <= 0 or re.search(r"select an option", f["options"][f["selectedIndex"]] or "", re.I)
            rule = answer_of(q) if q else None
            if rule:
                i = pick(f["options"], rule.get("choose") or [str(rule.get("text"))], q)
                if i is not None:
                    el.select_option(index=i)
                    QA_LOG.append((tag, q[:150], f["options"][i]))
                    continue
            if placeholder and f["required"]:
                raise Skip(f"unknown question: {q[:200]}" if not rule else
                           f"no matching option for {q[:120]!r} in {f['options'][:8]}")
            continue
        # text / number / tel / email / textarea
        if f["type"] in ("email", "file"):
            continue
        rule = answer_of(q) if q else None
        if f["suggests"]:
            if f["value"].strip() and not f["invalid"]:
                continue  # pre-filled from your profile
            picked = choose_suggestion(page, el, str(rule["text"])) if rule and rule.get("text") else None
            if picked:
                QA_LOG.append((tag, q[:150], picked))
            elif f["required"] or f["invalid"]:
                raise Skip(f"no matching suggestion for {q[:120]!r}" if rule else f"unknown question: {q[:200]}")
            continue
        if rule and rule.get("text"):
            val = year_text(q, rule["text"])
            if f["value"].strip() != val:
                el.fill(val)
            QA_LOG.append((tag, q[:150], val))
        elif f["value"].strip() and not f["invalid"]:
            continue  # LinkedIn pre-filled it (contact info, earlier answers)
        elif f["required"] or f["invalid"]:
            raise Skip(f"unknown question: {q[:200]}")
    for (kind, _), opts in groups.items():
        q = opts[0]["q"]
        if kind == "checkbox":
            for o in opts:
                if re.search(r"\bfollow\b", o["opt"], re.I) and o["checked"]:
                    set_checked(inputs.nth(o["i"]), False)
            if any(o["required"] for o in opts) and not any(o["checked"] for o in opts):
                rule = answer_of(q)
                i = pick([o["opt"] for o in opts], rule.get("choose") or [str(rule.get("text"))], q) if rule else None
                if i is None:
                    raise Skip(f"unknown question: {q[:200]}")
                set_checked(inputs.nth(opts[i]["i"]), True)
                QA_LOG.append((tag, q[:150], opts[i]["opt"]))
            continue
        if any(o["checked"] for o in opts) and not answer_of(q):
            continue  # e.g. resume already selected
        rule = answer_of(q)
        if not rule:
            if any(o["checked"] for o in opts):
                continue
            raise Skip(f"unknown question: {q[:200]}")
        i = pick([o["opt"] for o in opts], rule.get("choose") or [str(rule.get("text"))], q)
        if i is None:
            raise Skip(f"no matching option for {q[:120]!r} in {[o['opt'] for o in opts]}")
        set_checked(inputs.nth(opts[i]["i"]), True)
        QA_LOG.append((tag, q[:150], opts[i]["opt"]))


def form_errors(page):
    """Text of real validation errors only (alert/error elements, invalid fields),
    not question labels such as 'Please select your age bracket (Optional)'."""
    try:
        return dialog(page).evaluate("""d => {
            const vis = e => !!(e.offsetParent || e.getClientRects().length);
            const errs = [...d.querySelectorAll('[role=alert], [class*=error], [class*=Error], [id*=error]')]
                .filter(vis).map(e => e.innerText.trim()).filter(t => t && t.length < 200);
            const invalid = [...d.querySelectorAll('[aria-invalid=true]')].filter(vis);
            if (!errs.length && invalid.length) errs.push('a required field is not filled');
            return errs.join(' | ');
        }""") or ""
    except Exception:
        return ""


def discard(page):
    try:
        dialog(page).locator("button[aria-label*='Dismiss']").first.click(timeout=5000)
        pause(1, 2)
        page.locator("dialog[open] button").filter(has_text=re.compile(r"^\s*Discard\s*$")).first.click(timeout=5000)
    except Exception:
        pass


def button(page, rx):
    return dialog(page).locator("button").filter(has_text=re.compile(rx, re.I))


def dialog_text(page):
    try:
        return dialog(page).inner_text(timeout=2000)
    except Exception:
        return ""


def upload_cv(page, tag):
    """Only called when LinkedIn says a resume is missing: put the CV into the
    form's file box (the one labelled resume/CV if there are several)."""
    cv = cv_file()
    boxes = dialog(page).locator("input[type=file]")
    if not cv or not boxes.count():
        return False
    if DRY_RUN:
        raise Skip(f"dry run: would upload {cv.name} (LinkedIn keeps uploaded resumes, so not in a dry run)")
    pick_i = 0
    for i in range(boxes.count()):
        near = boxes.nth(i).evaluate("e => (e.id + ' ' + e.name + ' ' + (e.closest('div')?.innerText || '')).slice(0, 300)")
        if re.search(r"resume|\bcv\b", near, re.I):
            pick_i = i
            break
    boxes.nth(pick_i).set_input_files(str(cv))
    for _ in range(20):  # wait for LinkedIn to take the file
        time.sleep(0.5)
        if cv.name.lower() in dialog_text(page).lower():
            break
    QA_LOG.append((tag, "Resume (LinkedIn said it was missing)", f"uploaded {cv.name}"))
    return True


def run_form(page, tag):
    uploaded = False
    for _ in range(12):
        fill_page(page, tag)
        pause(0.4, 0.9)
        submit = button(page, r"^\s*Submit application\s*$")
        if submit.count():
            if DRY_RUN:
                shot(page, f"{tag}_ready_to_submit")
                raise Skip("dry run: form filled, discarded before Submit")
            submit.first.click()
            for _ in range(20):
                time.sleep(0.5)
                body = page.inner_text("body")
                if re.search(r"application (was )?sent|you applied|applied \d|application submitted", body, re.I):
                    shot(page, f"{tag}_applied")
                    try:
                        dialog(page).locator("button[aria-label*='Dismiss'], button:has-text('Done')").first.click(timeout=3000)
                    except Exception:
                        pass
                    return
            shot(page, f"{tag}_after_submit")
            raise Skip("clicked Submit but saw no confirmation")
        nxt = button(page, r"^\s*(Next|Review|Continue)\s*$")
        if not nxt.count():
            shot(page, f"{tag}_no_next")
            raise Skip("no Next/Review/Submit button")
        fp = dialog_text(page)
        nxt.first.click()
        advanced = False
        for _ in range(16):  # wait (up to ~4 s) for the next page to render
            time.sleep(0.25)
            if dialog_text(page) != fp:
                advanced = True
                break
        time.sleep(random.uniform(0.3, 0.7))
        err = form_errors(page)
        if err and not uploaded and RESUME_ERR.search(err) and upload_cv(page, tag):
            uploaded = True
            continue  # fill the page again and press Next once more
        if err:
            shot(page, f"{tag}_form_error")
            raise Skip(f"form error: {err[:150]}")
        if not advanced:
            shot(page, f"{tag}_stuck")
            raise Skip("form did not advance")
    raise Skip("too many form pages")


WORD_NUMBERS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())}
YEARS_RX = re.compile(r"(?<![\d.])(\d{1,2})(?:\.\d)?\s*(?:\+|plus)?\s*(?:(?:-|–|—|to)\s*\d{1,2}\s*)?\+?\s*(?:years?|yrs?)\b", re.I)
EXP_WORDS = re.compile(r"experience|\bexp\b|expertise|hands[- ]on|working (in|with|on)|background in", re.I)
NEED_WORDS = re.compile(r"minimum|at least|\bmin\b|required|requires?|must have|looking for|candidates? with", re.I)
NOT_A_REQUIREMENT = re.compile(r"\b(ago|old|in business|founded|established|since|history|legacy|anniversary|serving"
                               r"|of (excellence|service|trust|operations|presence))\b", re.I)
PREFERRED = re.compile(r"prefer|nice to have|good to have|ideally|bonus|added advantage|desirable", re.I)
OVERALL = re.compile(r"\b(overall|total|relevant|professional|industry|it)\b", re.I)


def min_years(jd):
    """Years of experience the job asks for, or None.

    Only numbers about experience count ('3-5 years of experience',
    'Experience: 4-6 yrs', 'minimum five years'); company history ('25 years
    in business'), 'preferred / nice to have' lines and numbers over 30 are
    ignored. If an overall/total requirement is stated, that one is used;
    otherwise the highest minimum among the experience mentions."""
    text = re.sub(r"\b(" + "|".join(WORD_NUMBERS) + r")\b(?=\s*\+?\s*(?:\(\d+\)\s*)?(?:years?|yrs?)\b)",
                  lambda m: str(WORD_NUMBERS[m.group(1).lower()]), jd or "", flags=re.I)
    overall, other = [], []
    for m in YEARS_RX.finditer(text):
        n = int(m.group(1))
        before, after = text[max(0, m.start() - 45):m.start()], text[m.end():m.end() + 60]
        if n > 30 or NOT_A_REQUIREMENT.search(after[:35]) or NOT_A_REQUIREMENT.search(before[-20:]):
            continue
        if PREFERRED.search(before[-40:]) or PREFERRED.search(after[:25]):
            continue
        if not (EXP_WORDS.search(after) or EXP_WORDS.search(before[-30:]) or NEED_WORDS.search(before)):
            continue
        (overall if OVERALL.search(before[-25:] + " " + after[:30]) else other).append(n)
    found = overall or other
    return max(found) if found else None


def title_years(title):
    """Years asked for in a job title ('Oracle Developer - 8+ years', '8-12 Yrs'),
    or None. In a title a number of years is always the requirement."""
    found = [int(m.group(1)) for m in YEARS_RX.finditer(title or "")
             if int(m.group(1)) <= 30 and not NOT_A_REQUIREMENT.search(title[m.end():m.end() + 35])]
    return max(found) if found else None


def apply_job(page, job, tag):
    page.goto(job["url"], wait_until="domcontentloaded", timeout=60000)
    try:  # continue as soon as the job details are on screen
        page.get_by_text("About the job").first.wait_for(timeout=12000)
    except Exception:
        pass
    pause(0.6, 1.2)
    main = page.inner_text("main") if page.locator("main").count() else page.inner_text("body")
    if re.search(r"\bApplied \d+ \w+ ago\b|Application submitted", main):
        raise Skip("already applied")
    btn = page.locator("button[aria-label*='Easy Apply']")
    if not btn.count():
        raise Skip("no Easy Apply")
    jd = main.split("About the job", 1)[-1]
    flag = aj.red_flag(jd)
    if flag:
        raise Skip(f"red flag in description: {flag[:60]!r}")
    # some ask for it only in the title: "PL/SQL Developer (8+ years experience)"
    y = max((n for n in (title_years(job["title"]), min_years(jd)) if n is not None), default=None)
    if y is not None and y > CFG["my_years"] + CFG.get("exp_slack", 1):
        raise Skip(f"needs {y}+ years")
    score, detail = score_skills([], jd)
    job["match"] = score
    print(f"  match {score:.0%} ({detail})")
    if score < CFG.get("min_match", 0.6):
        raise Skip(f"low CV match {score:.0%} < {CFG.get('min_match', 0.6):.0%} ({detail})")
    btn.first.click()
    try:
        page.locator("dialog[open]").first.wait_for(timeout=10000)
    except Exception:
        raise Skip("Easy Apply form did not open")
    pause(0.5, 1.0)
    try:
        run_form(page, tag)
    except Skip:
        discard(page)
        raise
    except Exception as e:  # one odd form must not stop the whole run
        shot(page, f"{tag}_error")
        discard(page)
        raise Skip(f"error: {str(e).splitlines()[0][:150]}")


def main():
    for s in (sys.stdout, sys.stderr):  # a Windows console can't print every character in a job title
        s.reconfigure(encoding="utf-8", errors="replace")
    if "--login" in sys.argv:
        return login_mode()
    if not LI.get("enabled", CFG.get("enabled", True)):
        print('LinkedIn auto-apply is off ("enabled": false in its config).')
        return
    try:
        history = json.loads(HISTORY.read_text(encoding="utf-8"))
    except Exception:
        history = {}
    final = ("already applied", "no Easy Apply", "low CV match", "needs ", "red flag")
    applied, skipped, unknown = [], [], set()
    aj.add_cv_skills(CFG)
    try:
        lock_profile()
    except ProfileBusy as e:
        print(f"SKIPPED: {e}")
        record_apply("linkedin-apply", "skipped", 0, None, applied, skipped, unknown, str(e))
        write_report(applied, skipped, unknown, title="LinkedIn Easy Apply")
        return
    code, jobs, status, detail, session = 0, [], "ok", None, "reused"
    with sync_playwright() as p:
        ctx, page = open_browser(p, visible=os.environ.get("INTERACTIVE") == "1")
        try:
            check_session(page)
            jobs = collect_jobs(page, history)
            print(f"{len(jobs)} matching jobs")
            for n, job in enumerate(jobs[: LI.get("max_job_pages", 20)]):
                if len(applied) >= LI["max_applications"]:
                    break
                tag = f"li{n:02d}"
                try:
                    apply_job(page, job, tag)
                    applied.append(job)
                    history[job["id"]] = history[job["key"]] = f"applied {time.strftime('%Y-%m-%d')}"
                    print(f"APPLIED: {job['title']} - {job['company']}")
                except Skip as e:
                    reason = str(e)
                    if reason.startswith("unknown question: "):
                        unknown.add(reason.split(": ", 1)[1])
                    if reason.startswith(final):
                        history[job["id"]] = history[job["key"]] = reason[:60]
                    skipped.append((job, reason))
                    print(f"skip: {job['title']} - {job['company']}: {reason}")
                except Exception as e:  # odd page: skip this job, keep going
                    reason = f"error: {str(e).splitlines()[0][:150]}"
                    skipped.append((job, reason))
                    print(f"skip: {job['title']} - {job['company']}: {reason}")
                pause(3, 6)
        except SessionExpired as e:
            print(f"FAILED: {e}", file=sys.stderr)
            code, status, detail, session = 1, "failed", str(e), "signed out"
        except Exception as e:
            shot(page, "li_error")
            print(f"FAILED: {e}", file=sys.stderr)
            code, status, detail = 1, "failed", str(e).splitlines()[0]
        finally:
            HISTORY.parent.mkdir(parents=True, exist_ok=True)
            HISTORY.write_text(json.dumps(history), encoding="utf-8")
            ctx.close()
    if status == "ok" and DRY_RUN:
        status = "dry-run"
    if status == "ok" and FOUND == 0:  # LinkedIn markup changed, or searches return nothing
        status, detail = "failed", "0 job cards found in all searches (LinkedIn page changed?)"
        code = 1
    record_apply("linkedin-apply", status, FOUND, len(jobs), applied, skipped, unknown, detail, session=session)
    write_report(applied, skipped, unknown, title="LinkedIn Easy Apply")
    sys.exit(code)


if __name__ == "__main__":
    main()
