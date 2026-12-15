"""LinkedIn public guest job search (discovery only: nothing here logs in or applies)."""
from __future__ import annotations

import random
import re
import time

from bs4 import BeautifulSoup

from .base import Query, http, log, make_job, strip_html

# ---------------- LinkedIn public guest search ----------------
LI_SEARCH = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
LI_DETAIL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"


def parse_linkedin_cards(html_text: str) -> list[dict]:
    soup = BeautifulSoup(html_text, "html.parser")
    out = []
    for card in soup.select("li"):
        base = card.select_one("[data-entity-urn]")
        if not base:
            continue
        m = re.search(r"(\d+)$", base.get("data-entity-urn", ""))
        if not m:
            continue
        jid = m.group(1)
        title = card.select_one(".base-search-card__title")
        company = card.select_one(".base-search-card__subtitle")
        loc = card.select_one(".job-search-card__location")
        date = card.select_one("time")
        out.append({
            "id": jid,
            "title": title.get_text(strip=True) if title else "",
            "company": company.get_text(strip=True) if company else "",
            "location": loc.get_text(strip=True) if loc else "",
            "posted_at": date.get("datetime", "") if date else "",
            "url": f"https://www.linkedin.com/jobs/view/{jid}/",
        })
    return out


def parse_linkedin_detail(html_text: str) -> str:
    soup = BeautifulSoup(html_text, "html.parser")
    node = soup.select_one(".show-more-less-html__markup") or soup.select_one(".description__text")
    return strip_html(str(node)) if node else ""


def fetch_linkedin(q: Query) -> list[dict]:
    out, seen = [], set()
    easy_apply_only = q.extra.get("linkedin_easy_apply_only", True)
    with http() as c:
        for kw in q.keywords[:4]:
            for loc in q.locations[:3]:
                params = {"keywords": kw, "location": "Worldwide" if loc.lower() == "remote" else loc,
                          "f_TPR": "r604800", "start": 0}  # last 7 days
                if loc.lower() == "remote":
                    params["f_WT"] = "2"
                if easy_apply_only:
                    params["f_AL"] = "true"
                r = c.get(LI_SEARCH, params=params)
                if r.status_code != 200:
                    log.warning("linkedin search %s/%s -> %s", kw, loc, r.status_code)
                    time.sleep(5)
                    continue
                for card in parse_linkedin_cards(r.text)[:15]:
                    if card["id"] in seen:
                        continue
                    seen.add(card["id"])
                    time.sleep(random.uniform(1.5, 3.5))  # be polite
                    d = c.get(LI_DETAIL.format(id=card["id"]))
                    desc = parse_linkedin_detail(d.text) if d.status_code == 200 else ""
                    out.append(make_job("linkedin", card["id"], card["title"], card["company"], card["url"],
                                        desc, card["location"], posted_at=card["posted_at"]))
                time.sleep(random.uniform(2, 4))
    return out[: q.limit * 2]


