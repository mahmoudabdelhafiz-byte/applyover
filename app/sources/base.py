from __future__ import annotations

import hashlib
import html
import logging
import re
from dataclasses import dataclass, field

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger("sources")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


@dataclass
class Query:
    keywords: list[str]
    locations: list[str]
    limit: int = 40
    companies: dict = field(default_factory=dict)  # ats -> [board tokens]
    extra: dict = field(default_factory=dict)


def http() -> httpx.Client:
    return httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": UA, "Accept": "*/*"})


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    return re.sub(r"\n{3,}", "\n\n", BeautifulSoup(text, "html.parser").get_text("\n")).strip()


_SUFFIX = re.compile(r"\b(inc|incorporated|ltd|limited|llc|l\.l\.c|gmbh|plc|co|company|corp|corporation|fz-?llc|fze|sa|bv|ag|pvt|private)\b\.?")


def fingerprint(title: str, company: str) -> str:
    """Same role at the same company, ignoring case, punctuation and legal suffixes (Ltd / LLC / Inc…)."""
    norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())  # noqa: E731
    comp = _SUFFIX.sub(" ", (company or "").lower())
    return hashlib.sha1(f"{norm(title)}|{norm(comp)}".encode()).hexdigest()[:16]


def detect_apply_type(url: str | None) -> str:
    u = (url or "").lower()
    if "greenhouse.io" in u:
        return "greenhouse"
    if "lever.co" in u:
        return "lever"
    if "ashbyhq.com" in u:
        return "ashby"
    if "workable.com" in u:
        return "workable"
    if "linkedin.com" in u:
        return "linkedin"
    if u.startswith("mailto:"):
        return "email"
    return "external"


def make_job(source: str, external_id, title: str, company: str, url: str, description: str = "",
             location: str = "", apply_url: str | None = None, salary: str = "", remote: bool = False,
             posted_at: str = "") -> dict:
    description = strip_html(description)
    apply_url = apply_url or url
    email = None
    if not apply_url or detect_apply_type(apply_url) == "external":
        m = re.search(r"(?:send|email|apply)[^.\n]{0,60}?([\w.+-]+@[\w-]+\.[\w.-]+)", description, re.I)
        if m:
            email = m.group(1).rstrip(".")
    return {
        "source": source,
        "external_id": str(external_id),
        "fingerprint": fingerprint(title, company),
        "title": (title or "").strip(),
        "company": (company or "").strip(),
        "location": (location or "").strip(),
        "url": url,
        "apply_url": apply_url,
        "apply_type": "email" if email and detect_apply_type(apply_url) == "external" else detect_apply_type(apply_url),
        "apply_email": email,
        "description": description[:20000],
        "salary": salary or "",
        "remote": 1 if remote or "remote" in (location or "").lower() else 0,
        "posted_at": str(posted_at or ""),
    }


def kw_match(job: dict, keywords: list[str]) -> bool:
    if not keywords:
        return True
    hay = f"{job['title']} {job['description'][:3000]}".lower()
    return any(all(part in hay for part in k.lower().split()) for k in keywords)
