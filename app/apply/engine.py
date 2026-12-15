"""Browser + email submission routines. Used by agent.py (browser, on your PC) and cli.py (email, on the server).

Routing by apply_type:
  greenhouse / lever / ashby / workable -> open form, fill, upload CV, submit automatically (you already approved)
  linkedin  -> Easy Apply ASSIST: fills every step, then stops at "Submit application" for YOUR click
  email     -> sends the CV + cover letter from your own mailbox (SMTP)
  external  -> (Bayt, GulfTalent, company sites…) fills what it can, then waits for your click

A CAPTCHA, a login wall, or a question it cannot answer truthfully -> status "needs_you"
and the browser waits for you to finish (apply.human_wait_seconds).
"""
from __future__ import annotations

import logging
import re
import time

from ..settings import DATA_DIR
from .filler import Applicant, fill_form

log = logging.getLogger("apply")

AUTO_SUBMIT_TYPES = {"greenhouse", "lever", "ashby", "workable"}
CONFIRM_RE = re.compile(r"thank you for (applying|your application)|application (has been )?(received|submitted|sent)|"
                        r"we('ve| have) received your application|successfully (applied|submitted)", re.I)
CAPTCHA_SEL = "iframe[src*='hcaptcha'], iframe[src*='recaptcha'], iframe[src*='turnstile'], iframe[title*='captcha' i]"


def form_url(job: dict) -> str:
    t, url = job["apply_type"], job.get("apply_url") or job["url"]
    if t == "lever" and not url.rstrip("/").endswith("/apply"):
        return url.rstrip("/") + "/apply"
    if t == "ashby" and "/application" not in url:
        return url.rstrip("/") + "/application"
    return url


def _has_captcha(page) -> bool:
    try:
        return any(el.is_visible() for el in page.locator(CAPTCHA_SEL).all())
    except Exception:  # noqa: BLE001
        return False


def _click_first(page, pattern: str) -> bool:
    for role in ("button", "link"):
        loc = page.get_by_role(role, name=re.compile(pattern, re.I))
        if loc.count() and loc.first.is_visible():
            loc.first.click()
            return True
    return False


def _wait_for_human(page, seconds: int, done_re=CONFIRM_RE) -> bool:
    """Wait while you solve a CAPTCHA / answer questions / press submit. True if a confirmation appears."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            if done_re.search(page.inner_text("body")[:20000]):
                return True
        except Exception:  # noqa: BLE001  (page navigating)
            pass
        page.wait_for_timeout(2000)
    return False


def _shot(page, job_id: int, tag: str) -> None:
    try:
        page.screenshot(path=str(DATA_DIR / "screenshots" / f"job{job_id}_{tag}.png"), full_page=True)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ ATS + external
def apply_form(page, job: dict, a: Applicant, cfg: dict) -> tuple[str, str]:
    page.goto(form_url(job), timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)

    # Greenhouse forms embedded in company sites live in an iframe
    for fr in page.frames:
        if re.search(r"greenhouse\.io/embed|jobs\.lever\.co|ashbyhq\.com|apply\.workable\.com", fr.url or "") and fr != page.main_frame:
            page.goto(fr.url, wait_until="domcontentloaded"); page.wait_for_timeout(2000); break

    if page.locator("input[type=file], input[type=email]").count() == 0:
        _click_first(page, r"^\s*(apply|apply now|apply for this (job|position)|i'?m interested)\s*$")
        page.wait_for_timeout(2500)

    if re.search(r"sign in|log in|create (an )?account", page.title() + page.url, re.I) and \
            page.locator("input[type=password]").count():
        _shot(page, job["id"], "login")
        ok = _wait_for_human(page, cfg["apply"]["human_wait_seconds"])
        return ("applied", "") if ok else ("needs_you", "Site needs you to sign in / finish manually")

    result = fill_form(page, a)
    page.wait_for_timeout(800)
    _shot(page, job["id"], "filled")

    auto = cfg["apply"]["auto_submit_after_approval"] and job["apply_type"] in AUTO_SUBMIT_TYPES
    blockers = []
    if result["unresolved"]:
        blockers.append("Unanswered: " + "; ".join(result["unresolved"][:6]))
    if _has_captcha(page):
        blockers.append("CAPTCHA")

    if auto and not blockers:
        if not _click_first(page, r"submit( application)?|send application|^apply$"):
            page.locator("button[type=submit], input[type=submit]").first.click()
        page.wait_for_timeout(6000)
        if _has_captcha(page):  # invisible captcha turned into a challenge
            blockers.append("CAPTCHA")
        elif CONFIRM_RE.search(page.inner_text("body")[:20000]) or re.search(r"thank|confirm|success", page.url, re.I):
            _shot(page, job["id"], "done")
            return "applied", ""
        else:
            _shot(page, job["id"], "after_submit")
            # Some forms show errors after submit: hand over to you
            blockers.append("No confirmation after submit — please check the open browser")

    # Human-in-the-loop: the browser stays open with everything filled.
    log.info("Waiting for you on job %s: %s", job["id"], blockers or "final click")
    ok = _wait_for_human(page, cfg["apply"]["human_wait_seconds"])
    _shot(page, job["id"], "final")
    return ("applied", "") if ok else ("needs_you", "; ".join(blockers) or "Filled — waiting for your submit click")


# ------------------------------------------------------------------ LinkedIn Easy Apply (assist)
LI_DONE = re.compile(r"application (was )?sent|your application was sent|applied \d+ (seconds?|minutes?) ago", re.I)


def apply_linkedin(page, job: dict, a: Applicant, cfg: dict) -> tuple[str, str]:
    page.goto(job["url"], timeout=60000, wait_until="domcontentloaded")
    page.wait_for_timeout(3000)
    logged_in = page.locator("#global-nav, header.global-nav").count() > 0
    if "login" in page.url or "authwall" in page.url or not logged_in:
        return "needs_you", "Log in to LinkedIn once in the ApplyOver browser window (it remembers you)"

    btn = page.locator("button.jobs-apply-button, button[aria-label*='Easy Apply']").first
    if not btn.count():
        if page.get_by_text(re.compile(r"applied", re.I)).count():
            return "applied", "Already applied"
        return "needs_you", "No Easy Apply button — company applies on its own site"
    btn.click()
    page.wait_for_timeout(2000)

    for _step in range(12):
        modal = page.locator("div.jobs-easy-apply-modal, [data-test-modal]").first
        fill_form(page, a)
        page.wait_for_timeout(700)
        if page.locator("button[aria-label*='Submit application']").count():
            # Uncheck "follow company" for a cleaner feed, then hand over the final click to you
            follow = page.locator("label[for*='follow-company']")
            if follow.count():
                try:
                    page.locator("input[id*='follow-company']").uncheck(force=True)
                except Exception:  # noqa: BLE001
                    pass
            _shot(page, job["id"], "linkedin_review")
            ok = _wait_for_human(page, cfg["apply"]["human_wait_seconds"], LI_DONE)
            return ("applied", "") if ok else ("needs_you", "Easy Apply filled — review & click Submit")
        nxt = page.locator("button[aria-label*='Continue to next step'], button[aria-label*='Review your application']")
        if not nxt.count():
            break
        nxt.first.click()
        page.wait_for_timeout(1500)
        if page.locator(".artdeco-inline-feedback--error").count():
            _shot(page, job["id"], "linkedin_error")
            ok = _wait_for_human(page, cfg["apply"]["human_wait_seconds"], LI_DONE)
            return ("applied", "") if ok else ("needs_you", "LinkedIn asked a question I couldn't answer")
        if not modal.count():
            break
    return "needs_you", "Easy Apply flow ended unexpectedly — check the browser"


# ------------------------------------------------------------------ Email
def apply_email(job: dict, a: Applicant) -> tuple[str, str]:
    """Sent from the service mailbox 'on behalf of' the user; replies go straight to the user."""
    from .. import mailer
    if not mailer.configured():
        return "needs_you", f"Email your CV to {job['apply_email']} (email sending is not configured on this server)"
    name = a.profile.get("full_name") or "Applicant"
    ok = mailer.send(job["apply_email"], f"Application: {job['title']}", a.cover_letter,
                     reply_to=a.profile.get("email") or None, from_name=f"{name} via ApplyOver",
                     attachment=a.resume_path)
    return ("applied", "") if ok else ("failed", "Email could not be sent")
