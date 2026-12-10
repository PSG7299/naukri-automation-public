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

Naukri asks for an emailed OTP when it sees a new device, so unattended runs
reuse a saved session and only fall back to email/password login.
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

LOGIN_URL = "https://www.naukri.com/nlogin/login"
PROFILE_URL = "https://www.naukri.com/mnjuser/profile"
SHOTS = Path("screenshots")
SHOTS.mkdir(exist_ok=True)
INTERACTIVE = os.environ.get("INTERACTIVE") == "1"


class Blocked(RuntimeError):
    pass


def shot(page, name):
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
    if "nlogin" in page.url and page.get_by_text("Enter the OTP").count():
        if not INTERACTIVE:
            raise RuntimeError(
                "Naukri asked for an OTP (saved session missing or expired). "
                "Re-seed it: run seed_session.ps1 on your PC."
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
    resp = page.goto(PROFILE_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4000)
    check_blocked(page, resp)
    if "nlogin" in page.url or page.locator("input#passwordField").count():
        print("No valid saved session; logging in.")
        login(page, email, password)
    else:
        print("Reused saved session (no login needed).")


def save_session(ctx, path):
    cookies = ctx.storage_state()["cookies"]
    Path(path).write_text(json.dumps({"cookies": cookies, "origins": []}))
    print(f"Saved session ({len(cookies)} cookies).")


def update_headline(page):
    resp = page.goto(PROFILE_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(5000)
    check_blocked(page, resp)
    if "nlogin" in page.url:
        raise RuntimeError("Redirected to login when opening profile; session not established.")
    shot(page, "3_profile")

    # Open the Resume Headline editor (try known selectors, then text-based).
    opened = False
    for sel in (
        "#lazyResumeHead span.edit.icon",
        "#lazyResumeHead .edit",
        ".resumeHeadline .edit",
        "div.widgetHead:has-text('Resume headline') .edit",
    ):
        loc = page.locator(sel)
        if loc.count():
            loc.first.scroll_into_view_if_needed()
            loc.first.click()
            opened = True
            break
    if not opened:
        # Newer profile design: no #lazyResumeHead. Find the "Resume headline"
        # heading in the main content (not the Quick links menu) and the edit
        # control (pencil icon / svg / img / button) right next to it.
        opened = page.evaluate("""() => {
            const heads = [...document.querySelectorAll('body *')].filter(e =>
                e.childElementCount === 0 && /^\\s*resume headline\\s*$/i.test(e.textContent) &&
                !e.closest('a, li, nav, [class*=quick], [class*=Quick]'));
            const isEdit = c => c.matches('[class*=edit],[class*=Edit],[class*=pencil],[class*=Pencil],svg,img,i,button,[role=button]');
            for (const h of heads) {
                let p = h.parentElement;
                for (let depth = 0; depth < 3 && p; depth++, p = p.parentElement) {
                    const icon = [...p.querySelectorAll('*')].find(c => c !== h && !c.contains(h) && isEdit(c)
                        && (c.compareDocumentPosition(h) & Node.DOCUMENT_POSITION_PRECEDING));
                    if (icon) { (icon.closest('button,[role=button],a,span,div') || icon).setAttribute('data-nk', 'headline-edit'); return true; }
                }
            }
            return false;
        }""")
        if opened:
            loc = page.locator("[data-nk='headline-edit']").first
            loc.scroll_into_view_if_needed()
            loc.click()
    if not opened:
        raise RuntimeError("Could not find the Resume Headline edit icon.")

    box = page.locator(
        "textarea#resumeHeadlineTxt, textarea[name='resumeHeadline'], .resumeHeadline textarea, "
        "[role=dialog] textarea, form textarea, textarea:visible"
    ).first
    box.wait_for(state="visible", timeout=15000)
    text = box.input_value().rstrip()
    if not text:
        raise RuntimeError("Resume headline is empty; refusing to modify.")
    new = text[:-1].rstrip() if text.endswith(".") else text + "."
    box.fill(new)
    shot(page, "4_headline_edited")

    # Click the Save button belonging to the headline editor, not some other form.
    save = page.locator("form:has(textarea#resumeHeadlineTxt) button[type='submit']")
    if not save.count():
        save = page.locator("form:has(textarea) button:visible:has-text('Save'), "
                            "[role=dialog] button:visible:has-text('Save'), button:visible:has-text('Save')")
    save.first.click()

    # Confirm: editor closes and the new headline shows on the profile.
    box.wait_for(state="hidden", timeout=15000)
    page.wait_for_timeout(2000)
    shot(page, "5_after_save")
    tail = new[-30:]
    widget = "#lazyResumeHead" if page.locator("#lazyResumeHead").count() else "body"
    if tail not in page.inner_text(widget):
        raise RuntimeError("Saved, but the new headline text was not found on the profile page.")
    print(f"Headline toggled: ...{text[-25:]!r} -> ...{new[-25:]!r}")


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

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, channel=channel, args=args)
        # No user_agent override: a fake UA that mismatches the real Chrome
        # version is itself a bot signal.
        ctx = browser.new_context(
            viewport={"width": 1366, "height": 900}, locale="en-IN",
            timezone_id="Asia/Kolkata",
            storage_state=state_in if state_in and Path(state_in).is_file() else None,
        )
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"
        )
        page = ctx.new_page()
        try:
            ensure_session(page, email, password)
            if state_out:  # save the login first: seeding must not depend on the headline step
                save_session(ctx, state_out)
            try:
                update_headline(page)
            except Exception as e:
                if not INTERACTIVE:
                    raise
                shot(page, "error")
                print(f"WARNING: login saved, but the headline refresh failed: {e}")
                print("The cloud run will show whether it works there; screenshots are in the screenshots folder.")
                return
            if state_out:
                save_session(ctx, state_out)
            print("OK: profile refreshed.")
        except Exception as e:
            shot(page, "error")
            try:
                body = page.inner_text("body")[:400].replace("\n", " | ")
                print(f"DEBUG url={page.url} title={page.title()!r} body={body!r}")
            except Exception:
                pass
            print(f"FAILED: {e}", file=sys.stderr)
            sys.exit(1)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
