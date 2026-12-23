"""Refresh a Naukri profile by re-saving the Resume Headline.

Toggles a trailing full stop on the headline so Naukri records a profile
update ("last updated" timestamp). Credentials come from env vars
NAUKRI_EMAIL and NAUKRI_PASSWORD (GitHub Actions secrets).

Naukri sits behind Akamai, which returns 403 "Access Denied" to headless
Chromium (even from a home IP). So by default this drives the locally
installed Google Chrome in headed mode, with the window pushed off-screen.

Optional env vars:
  HEADLESS=1          run headless (will normally be blocked; for testing)
  BROWSER_CHANNEL=... Playwright channel, default "chrome" (installed Chrome);
                      set to "" to use Playwright's bundled Chromium
  NAUKRI_STATE_IN     saved session (cookies JSON) to start from, if it exists
  NAUKRI_STATE_OUT    where to write the refreshed session after a good run
  INTERACTIVE=1       visible window; if Naukri asks for an OTP, wait up to
                      5 minutes for you to type it (used by seed_session.ps1)
  NAUKRI_PROFILE_DIR  use a persistent Chrome profile there (PC runs): the login
                      survives between runs, so the OTP is needed only once
  DIAGNOSE=1          find the Resume Headline and open/close its editor, but
                      never save; writes screenshots/diagnose.json

Every run writes screenshots/refresh-state.json (time, result, which locator
strategy matched, how the save was verified). OTP / CAPTCHA / verification
pages stop the run with a message; they are never bypassed.

Naukri asks for an emailed OTP when it sees a new device, so unattended runs
reuse a saved session and only fall back to email/password login.
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

import runlog  # imported first thing: its clock gives the run's start time and duration

LOGIN_URL = "https://www.naukri.com/nlogin/login"
PROFILE_URL = "https://www.naukri.com/mnjuser/profile"
SHOTS = Path("screenshots")
SHOTS.mkdir(exist_ok=True)
INTERACTIVE = os.environ.get("INTERACTIVE") == "1"


SESSION = ""   # "reused" / "logged in" (for the run record)
RETRIES = 0    # page loads that needed a retry


class Blocked(RuntimeError):
    pass


class Maintenance(RuntimeError):
    """Naukri shows its 'We'll be back soon / upgrading our systems' page."""


MAINTENANCE_RX = r"(we.ll be back soon|upgrading our systems|under (scheduled )?maintenance|site is down for maintenance)"


def check_maintenance(page):
    import re
    try:
        body = page.inner_text("body", timeout=5000)[:2000]
    except Exception:
        return
    if re.search(MAINTENANCE_RX, body, re.I):
        raise Maintenance("Naukri is down for maintenance ('We'll be back soon'). Skipped; the next run will try again.")


# Screenshots can show the profile (name, phone, email, CTC) and are uploaded
# as run artifacts. SCREENSHOTS = errors (default: only failure/diagnostic
# pictures) | all (every step) | off (none).
SCREENSHOT_MODE = (os.environ.get("SCREENSHOTS") or "errors").strip().lower()
DIAGNOSTIC_SHOT = ("error", "diagnose", "stuck", "question", "unknown", "no_result", "form_error",
                   "no_next", "after_submit", "too_many", "search_empty")


def shot(page, name):
    if SCREENSHOT_MODE == "off" or (SCREENSHOT_MODE != "all" and not any(k in name for k in DIAGNOSTIC_SHOT)):
        return
    try:
        page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)
    except Exception:
        pass


def check_blocked(page, resp=None):
    if (resp is not None and resp.status == 403) or page.title().strip() == "Access Denied":
        raise Blocked(
            "Akamai 'Access Denied' (bot block). Headless browsers and datacenter "
            "IPs are refused; run headed Chrome from a home IP."
        )


def login(page, email, password):
    resp = page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3000)
    check_blocked(page, resp)
    user = page.locator("input#usernameField")
    user.wait_for(timeout=30000)
    user.fill(email)
    page.locator("input#passwordField").fill(password)
    shot(page, "1_login_filled")
    page.locator("button[type='submit']:has-text('Login')").first.click()
    try:
        page.wait_for_url(lambda u: "nlogin" not in u, timeout=30000)
    except Exception:
        pass
    page.wait_for_timeout(3000)
    shot(page, "2_after_login")
    check_blocked(page)
    check_verification(page)
    if "nlogin" in page.url and page.get_by_text("Enter the OTP").count():
        if not INTERACTIVE:
            raise RuntimeError(
                "Naukri asked for an OTP (saved session missing or expired). "
                "Re-seed it: choose 5 in the Job Bot menu (or run seed_session.ps1 on Windows)."
            )
        print(">>> Type the OTP from your email into the browser window and verify (5 min)...")
        page.wait_for_url(lambda u: "nlogin" not in u, timeout=300000)
        page.wait_for_timeout(3000)
    if "nlogin" in page.url:
        raise RuntimeError(
            "Login failed (wrong credentials, OTP or CAPTCHA). See screenshots."
        )


def ensure_session(page, email, password):
    """Reuse the saved session if it's still valid, else log in."""
    global SESSION
    goto(page, PROFILE_URL)
    page.wait_for_timeout(4000)
    check_maintenance(page)
    check_verification(page)
    if "nlogin" in page.url or page.locator("input#passwordField").count():
        SESSION = "logged in"
        print("No valid saved session; logging in.")
        login(page, email, password)
    else:
        SESSION = "reused"
        print("Reused saved session (no login needed).")


def save_session(ctx, path):
    cookies = ctx.storage_state()["cookies"]
    Path(path).write_text(json.dumps({"cookies": cookies, "origins": []}))
    print(f"Saved session ({len(cookies)} cookies).")


# ---------------------------------------------------------------------------
# Resume Headline: locate the card and its edit control
# ---------------------------------------------------------------------------
# Both known profile layouts are handled, in this order (logged as "strategy"):
#   classic   #lazyResumeHead card with span.edit.icon (verified on a live profile)
#   tracked   element whose data-ga-track mentions resumeHeadline
#   card      the card around the "Resume headline" heading (not the Quick
#             links menu), and the edit control inside that card:
#             .new-pencil (newer layout), then edit/pencil classes, aria-label,
#             button, svg/img. Never an edit control outside that card.
LOCATE_JS = r"""() => {
    for (const e of document.querySelectorAll('[data-nk]')) e.removeAttribute('data-nk');
    const vis = e => !!(e && (e.offsetParent || e.getClientRects().length));
    const mark = (card, edit, strategy) => {
        card.setAttribute('data-nk', 'headline-card');
        edit.setAttribute('data-nk', 'headline-edit');
        return strategy;
    };
    const EDIT = ['span.edit.icon', '.new-pencil', '[class*=new-pencil]', '[class*=edit]', '[class*=Edit]',
                  '[class*=pencil]', '[class*=Pencil]', '[aria-label*=edit i]', '[title*=edit i]',
                  'button', '[role=button]', 'svg', 'img', 'i'];
    const editIn = (card, heading) => {
        for (const sel of EDIT) {
            const c = [...card.querySelectorAll(sel)].find(x => x !== heading && !x.contains(heading));
            if (c) return c.closest('button,[role=button],a,span,div') || c;
        }
        return null;
    };
    const classic = document.querySelector('#lazyResumeHead');
    if (classic) {
        const e = classic.querySelector('span.edit.icon') || classic.querySelector('.edit');
        if (e) return mark(classic, e, 'classic');
    }
    const tracked = document.querySelector('[data-ga-track*=resumeHeadline i]');
    if (tracked) {
        const card = tracked.closest('section,article,div') || tracked;
        const e = editIn(card, null);
        if (e) return mark(card, e, 'tracked');
    }
    const heads = [...document.querySelectorAll('body *')].filter(e =>
        e.childElementCount === 0 && /^\s*resume headline\s*$/i.test(e.textContent) &&
        !e.closest('a, li, nav, [class*=quick], [class*=Quick]'));
    for (const h of heads) {
        // the smallest ancestor that holds the heading plus other text (the headline) = the card
        let card = h.parentElement;
        for (let d = 0; d < 5 && card; d++, card = card.parentElement) {
            const extra = card.innerText.replace(h.textContent, '').trim();
            if (extra.length > 3 || d === 4) break;
        }
        if (!card) continue;
        const e = editIn(card, h);
        if (e) return mark(card, e, 'card');
    }
    return null;
}"""

CARD_TEXT_JS = r"""() => {
    const card = document.querySelector('[data-nk=headline-card]');
    if (!card) return null;
    return card.innerText.split('\n').map(s => s.trim())
        .filter(s => s && !/^(resume headline|edit|add|read more|read less)$/i.test(s)).join(' ');
}"""

EDITOR_TEXTAREA = ("textarea#resumeHeadlineTxt, textarea#resumeHeadline, textarea[name=resumeHeadline], "
                   "textarea[placeholder*='resume headline' i]")


def norm(s):
    return " ".join((s or "").split())


def goto(page, url, tries=2):
    """page.goto with one retry on timeouts; checks for Akamai blocks."""
    for i in range(tries):
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
            check_blocked(page, resp)
            return resp
        except Blocked:
            raise
        except Exception:
            if i == tries - 1:
                raise
            global RETRIES
            RETRIES += 1
            print(f"Page load failed, retrying: {url}")
            page.wait_for_timeout(5000)


# Only a CAPTCHA a person can see counts: Naukri's login page always holds an
# empty, 0-pixel-high <div class="g-recaptcha"> placeholder.
CAPTCHA_JS = """() => [...document.querySelectorAll(
    "iframe[src*='captcha' i], iframe[title*='captcha' i], [class*=captcha i], [id*=captcha i]")]
  .filter(e => !e.closest('.grecaptcha-badge'))
  .some(e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
               return r.width > 60 && r.height > 30 && s.visibility !== 'hidden' && s.display !== 'none'
                      && Number(s.opacity) > 0; })"""
VERIFY_URL = ("/otp", "/verify", "captcha", "challenge")


def needs_verification(page):
    """'url' (OTP/verify/challenge page), 'captcha' (a visible CAPTCHA) or None."""
    if any(k in page.url.lower() for k in VERIFY_URL):
        return "url"
    try:
        return "captcha" if page.evaluate(CAPTCHA_JS) else None
    except Exception:
        return None


def check_verification(page):
    """Never bypassed. Unattended runs stop; a run in a visible window
    (INTERACTIVE=1) waits up to 5 minutes for you to solve it yourself."""
    kind = needs_verification(page)
    if not kind:
        return
    if INTERACTIVE:
        print(">>> Naukri wants a CAPTCHA / verification. Solve it yourself in the Chrome window (5 min)...")
        for _ in range(150):
            page.wait_for_timeout(2000)
            if not needs_verification(page):
                page.wait_for_timeout(2000)
                return
    if kind == "url":
        raise RuntimeError("Naukri is asking for verification (OTP/CAPTCHA). Complete it manually: "
                           "choose 5 in the Job Bot menu (or run seed_session.ps1 on Windows) and type the code yourself.")
    raise RuntimeError("Naukri is showing a CAPTCHA. Stopping; solve it manually and re-seed the session.")


def dismiss_overlays(page):
    """Close pop-ups/banners that can cover the profile (never the headline editor)."""
    page.keyboard.press("Escape")
    for sel in ("[role=dialog] [aria-label*=close i]", "[class*=crossIcon]", "[class*=modal] [class*=close]"):
        try:
            loc = page.locator(sel)
            for i in range(min(loc.count(), 3)):
                el = loc.nth(i)
                if el.is_visible() and not el.locator("xpath=ancestor-or-self::*[.//textarea]").count():
                    el.click(timeout=2000)
        except Exception:
            pass


def locate_headline(page):
    """Find the Resume Headline card + edit control; scroll to load lazy sections."""
    for attempt in range(10):
        strategy = page.evaluate(LOCATE_JS)
        if strategy:
            return strategy
        if attempt == 1:  # the Quick links entry scrolls the section into view
            try:
                ql = page.locator("li:has-text('Resume headline'), a:has-text('Resume headline')").first
                if ql.is_visible():
                    ql.click(timeout=3000)
                    page.wait_for_timeout(1500)
                    continue
            except Exception:
                pass
        page.mouse.wheel(0, 700)
        page.wait_for_timeout(700)
    return None


def open_editor(page):
    """Click the card's edit control and return (textarea, editor container)."""
    edit = page.locator("[data-nk=headline-edit]").first
    edit.scroll_into_view_if_needed(timeout=5000)
    try:
        edit.click(timeout=5000)
    except Exception:
        edit.evaluate("e => e.click()")
    box = page.locator(EDITOR_TEXTAREA).filter(visible=True).first
    try:
        box.wait_for(state="visible", timeout=8000)
    except Exception:
        # newer layouts may use a generic dialog/form; accept only a textarea
        # inside a dialog/form that is about the resume headline
        box = page.locator("form[name*=resumeHeadline i] textarea, [role=dialog]:has-text('headline') textarea, "
                           "form:has-text('Resume headline') textarea").filter(visible=True).first
        box.wait_for(state="visible", timeout=8000)
    editor = box.locator("xpath=ancestor::form[1]")
    if not editor.count():
        editor = box.locator("xpath=ancestor::*[@role='dialog' or contains(@class,'modal') or contains(@class,'drawer')][1]")
    return box, (editor.first if editor.count() else None)


def close_editor(page, editor):
    """Close the editor WITHOUT saving (diagnose / verification re-open)."""
    for sel in ("button:has-text('Cancel')", "[aria-label*=close i]", "[class*=crossIcon]", "[class*=close]"):
        try:
            if editor is not None and editor.locator(sel).first.is_visible():
                editor.locator(sel).first.click(timeout=3000)
                return
        except Exception:
            pass
    page.keyboard.press("Escape")


def write_state(result, **info):
    """Last refresh result for humans and for the run summary (no personal data)."""
    import datetime as dt
    ist = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M IST")
    state = {"time": ist, "result": result, **info}
    (SHOTS / "refresh-state.json").write_text(json.dumps(state, indent=2))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"**Naukri refresh:** {result} at {ist}"
                    + "".join(f" · {k}: {v}" for k, v in info.items()) + "\n\n")


def open_profile(page):
    goto(page, PROFILE_URL)
    page.wait_for_timeout(4000)
    check_maintenance(page)
    check_verification(page)
    if "nlogin" in page.url:
        raise RuntimeError("Redirected to login when opening profile; session not established.")
    try:  # wait until the profile content has rendered
        page.get_by_text("Resume headline").first.wait_for(timeout=15000)
    except Exception:
        pass
    dismiss_overlays(page)
    shot(page, "3_profile")


def update_headline(page):
    open_profile(page)
    strategy = locate_headline(page)
    if not strategy:
        write_state("failed", reason="Resume Headline edit icon not found")
        raise RuntimeError("Could not find the Resume Headline edit icon. Run with DIAGNOSE=1 "
                           "(or the 'diagnose' workflow input) and check the screenshots.")
    print(f"Resume Headline found (strategy: {strategy}).")
    box, editor = open_editor(page)
    text = box.input_value().rstrip()
    if not text:
        close_editor(page, editor)
        write_state("failed", strategy=strategy, reason="headline empty")
        raise RuntimeError("Your Resume Headline is empty. Add one on Naukri once; "
                           "the bot only adds/removes a final full stop.")
    new = text[:-1].rstrip() if text.endswith(".") else text + "."
    box.fill(new)
    if box.input_value() != new:  # validate before saving
        close_editor(page, editor)
        raise RuntimeError("The headline field did not take the new value; nothing was saved.")
    shot(page, "4_headline_edited")

    # Save: only a button that belongs to the headline editor.
    if editor is None:
        raise RuntimeError("Could not identify the headline editor's form; refusing to click a page-wide Save.")
    save = editor.locator("button[type=submit], button:has-text('Save'), [role=button]:has-text('Save')").filter(visible=True)
    if not save.count():
        close_editor(page, editor)
        raise RuntimeError("Save button not found in the headline editor; nothing was saved.")
    save.first.click()
    try:
        box.wait_for(state="hidden", timeout=15000)
    except Exception:
        err = ""
        try:
            err = norm(editor.inner_text())[:200]
        except Exception:
            pass
        raise RuntimeError(f"Clicked Save but the editor stayed open: {err}")
    page.wait_for_timeout(2000)
    shot(page, "5_after_save")

    # Verify: the card shows exactly the new headline, else re-open and read it back.
    shown = norm(page.evaluate(CARD_TEXT_JS))
    if shown == norm(new):
        verified = "card text"
    else:
        page.evaluate(LOCATE_JS)
        box2, editor2 = open_editor(page)
        saved = box2.input_value().rstrip()
        close_editor(page, editor2)
        if norm(saved) != norm(new):
            write_state("failed", strategy=strategy, reason="saved value differs")
            raise RuntimeError("Saved, but the headline on the profile is not the expected value.")
        verified = "re-opened editor"
    print(f"Headline toggled: ...{text[-25:]!r} -> ...{new[-25:]!r} (verified by {verified})")
    write_state("ok", strategy=strategy, verified_by=verified,
                change="added final '.'" if new.endswith(".") else "removed final '.'")


def diagnose(page):
    """DIAGNOSE=1: find the headline and open/close its editor, but never save."""
    open_profile(page)
    strategy = locate_headline(page)
    report = {"strategy": strategy, "url": page.url}
    if strategy:
        report["card_text_chars"] = len(norm(page.evaluate(CARD_TEXT_JS)))
        report["edit_control"] = page.evaluate(
            "() => { const e = document.querySelector('[data-nk=headline-edit]');"
            " return e ? e.tagName + '.' + (e.className.baseVal ?? e.className) : null }")
        try:
            box, editor = open_editor(page)
            report["editor_textarea"] = box.evaluate("e => e.tagName + '#' + e.id + ' name=' + e.name")
            report["editor_has_save"] = bool(editor and editor.locator(
                "button[type=submit], button:has-text('Save')").count())
            report["headline_chars"] = len(box.input_value())
            shot(page, "diagnose_editor_open")
            close_editor(page, editor)
            page.wait_for_timeout(1000)
            report["editor_closed_without_saving"] = not box.is_visible()
        except Exception as e:
            report["editor_error"] = str(e).splitlines()[0][:200]
    else:
        report["headings_found"] = page.evaluate(
            "() => [...document.querySelectorAll('body *')].filter(e => e.childElementCount === 0 &&"
            " /resume headline/i.test(e.textContent)).map(e => e.tagName + '.' + e.className).slice(0, 5)")
    shot(page, "diagnose")
    (SHOTS / "diagnose.json").write_text(json.dumps(report, indent=2))
    print("DIAGNOSE (nothing saved):", json.dumps(report, indent=2))
    write_state("diagnose", strategy=strategy or "none")


def main():
    email = os.environ.get("NAUKRI_EMAIL")
    password = os.environ.get("NAUKRI_PASSWORD")
    if not email or not password:
        sys.exit("Set NAUKRI_EMAIL and NAUKRI_PASSWORD.")

    headless = os.environ.get("HEADLESS", "0") == "1"
    channel = os.environ.get("BROWSER_CHANNEL", "chrome") or None
    state_in = os.environ.get("NAUKRI_STATE_IN")
    state_out = os.environ.get("NAUKRI_STATE_OUT")
    args = ["--disable-blink-features=AutomationControlled"]
    if not headless and not INTERACTIVE:
        args.append("--window-position=-2400,-2400")  # keep the window off-screen

    profile_dir = os.environ.get("NAUKRI_PROFILE_DIR")  # PC: keep the login in a Chrome profile
    with sync_playwright() as p:
        # No user_agent override: a fake UA that mismatches the real Chrome
        # version is itself a bot signal.
        opts = dict(viewport={"width": 1366, "height": 900}, locale="en-IN", timezone_id="Asia/Kolkata")
        if profile_dir:
            Path(profile_dir).mkdir(parents=True, exist_ok=True)
            try:
                ctx = p.chromium.launch_persistent_context(profile_dir, headless=headless, channel=channel,
                                                           args=args, **opts)
            except Exception as e:
                sys.exit(f"FAILED: could not start Chrome with the profile in {profile_dir} "
                         f"(is another bot window using it?): {str(e).splitlines()[0]}")
            browser = ctx
        else:
            try:
                browser = p.chromium.launch(headless=headless, channel=channel, args=args)
            except Exception as e:
                sys.exit(f"FAILED: browser launch failed (is Google Chrome installed?): {str(e).splitlines()[0]}")
            ctx = browser.new_context(
                storage_state=state_in if state_in and Path(state_in).is_file() else None, **opts)
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"
        )
        page = ctx.pages[0] if profile_dir and ctx.pages else ctx.new_page()
        try:
            ensure_session(page, email, password)
            if os.environ.get("DIAGNOSE") == "1":
                diagnose(page)
                state = _last_state()
                record("refresh", "diagnose", session=SESSION, retries=RETRIES,
                       detail=f"strategy {state.get('strategy', '?')}")
                return
            if state_out:  # save the login first: seeding must not depend on the headline step
                save_session(ctx, state_out)
            try:
                update_headline(page)
            except Exception as e:
                if not INTERACTIVE or isinstance(e, Maintenance):
                    raise
                shot(page, "error")
                print(f"WARNING: login saved, but the headline refresh failed: {e}")
                print("The cloud run will show whether it works there; screenshots are in the screenshots folder.")
                return
            if state_out:
                save_session(ctx, state_out)
            state = _last_state()
            record("refresh", "ok", session=SESSION, retries=RETRIES,
                   detail=f"strategy {state.get('strategy')}, verified by {state.get('verified_by')}")
            print("OK: profile refreshed.")
        except Maintenance as e:
            shot(page, "error_maintenance")
            write_state("skipped", reason="Naukri maintenance")
            record("refresh", "skipped", session=SESSION, retries=RETRIES, detail=str(e))
            print(f"SKIPPED: {e}")
        except Exception as e:
            shot(page, "error")
            try:  # url + title only: the page text can contain the user's phone, email and CTC
                print(f"DEBUG url={page.url} title={page.title()!r}")
                if os.environ.get("DEBUG_BODY") == "1":
                    print("DEBUG body=" + repr(page.inner_text("body")[:400].replace("\n", " | ")))
            except Exception:
                pass
            record("refresh", "failed", session=SESSION, retries=RETRIES, detail=str(e).splitlines()[0])
            print(f"FAILED: {e}", file=sys.stderr)
            sys.exit(1)
        finally:
            browser.close()


def _last_state():
    try:
        return json.loads((SHOTS / "refresh-state.json").read_text())
    except Exception:
        return {}


def record(workflow, status, **fields):
    """Run record for run-logs/ (see runlog.py); never breaks a run."""
    try:
        runlog.write_record(workflow, status, **fields)
    except Exception as e:
        print(f"(could not write the run record: {e})")


if __name__ == "__main__":
    main()
