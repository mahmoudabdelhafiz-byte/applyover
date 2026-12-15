"""Free job APIs (no scraping). Each source = parse_*(payload) + fetch_*(query)."""
from __future__ import annotations

from ..settings import env
from .base import Query, http, kw_match, log, make_job

# ---------------- Remotive (free, no key) ----------------
def parse_remotive(payload: dict) -> list[dict]:
    return [make_job("remotive", j["id"], j.get("title"), j.get("company_name"), j.get("url"),
                     j.get("description"), j.get("candidate_required_location", "Remote"),
                     salary=j.get("salary", ""), remote=True, posted_at=j.get("publication_date"))
            for j in payload.get("jobs", [])]


def fetch_remotive(q: Query) -> list[dict]:
    out = []
    with http() as c:
        for kw in q.keywords[:5]:
            r = c.get("https://remotive.com/api/remote-jobs", params={"search": kw, "limit": q.limit})
            r.raise_for_status()
            out += parse_remotive(r.json())
    return out


# ---------------- RemoteOK (free, no key) ----------------
def parse_remoteok(payload: list) -> list[dict]:
    jobs = []
    for j in payload:
        if not isinstance(j, dict) or "id" not in j or "position" not in j:
            continue  # first element is a legal notice
        salary = f"{j.get('salary_min')}-{j.get('salary_max')} USD" if j.get("salary_min") else ""
        jobs.append(make_job("remoteok", j["id"], j.get("position"), j.get("company"), j.get("url"),
                             j.get("description"), j.get("location") or "Remote",
                             apply_url=j.get("apply_url") or j.get("url"), salary=salary, remote=True,
                             posted_at=j.get("date")))
    return jobs


def fetch_remoteok(q: Query) -> list[dict]:
    with http() as c:
        r = c.get("https://remoteok.com/api")
        r.raise_for_status()
        return [j for j in parse_remoteok(r.json()) if kw_match(j, q.keywords)][: q.limit]


# ---------------- Arbeitnow (free, no key) ----------------
def parse_arbeitnow(payload: dict) -> list[dict]:
    return [make_job("arbeitnow", j["slug"], j.get("title"), j.get("company_name"), j.get("url"),
                     j.get("description"), j.get("location"), remote=j.get("remote", False),
                     posted_at=j.get("created_at"))
            for j in payload.get("data", [])]


def fetch_arbeitnow(q: Query) -> list[dict]:
    out = []
    with http() as c:
        for page in (1, 2, 3):
            r = c.get("https://www.arbeitnow.com/api/job-board-api", params={"page": page})
            r.raise_for_status()
            out += [j for j in parse_arbeitnow(r.json()) if kw_match(j, q.keywords)]
    return out[: q.limit]


# ---------------- Jobicy (free, no key) ----------------
def parse_jobicy(payload: dict) -> list[dict]:
    return [make_job("jobicy", j["id"], j.get("jobTitle"), j.get("companyName"), j.get("url"),
                     j.get("jobDescription"), j.get("jobGeo", "Remote"), remote=True, posted_at=j.get("pubDate"))
            for j in payload.get("jobs", [])]


def fetch_jobicy(q: Query) -> list[dict]:
    out = []
    with http() as c:
        for kw in q.keywords[:5]:
            r = c.get("https://jobicy.com/api/v2/remote-jobs", params={"count": min(q.limit, 50), "tag": kw})
            if r.status_code == 200:
                out += parse_jobicy(r.json())
    return out


# ---------------- Adzuna (free key: developer.adzuna.com) ----------------
def parse_adzuna(payload: dict) -> list[dict]:
    jobs = []
    for j in payload.get("results", []):
        sal = ""
        if j.get("salary_min"):
            sal = f"{int(j['salary_min'])}-{int(j.get('salary_max') or j['salary_min'])}"
        jobs.append(make_job("adzuna", j["id"], j.get("title"), (j.get("company") or {}).get("display_name"),
                             j.get("redirect_url"), j.get("description"),
                             (j.get("location") or {}).get("display_name", ""), salary=sal, posted_at=j.get("created")))
    return jobs


def fetch_adzuna(q: Query) -> list[dict]:
    app_id, key = env("ADZUNA_APP_ID"), env("ADZUNA_APP_KEY")
    if not (app_id and key):
        log.info("adzuna: no key, skipped")
        return []
    out = []
    with http() as c:
        for country in q.extra.get("adzuna_countries", ["gb"]):
            for kw in q.keywords[:4]:
                r = c.get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1",
                          params={"app_id": app_id, "app_key": key, "what": kw, "results_per_page": 30})
                if r.status_code == 200:
                    out += parse_adzuna(r.json())
    return out


# ---------------- Jooble (free key: jooble.org/api/about) — includes Gulf jobs ----------------
def parse_jooble(payload: dict) -> list[dict]:
    return [make_job("jooble", j.get("id") or j.get("link"), j.get("title"), j.get("company"), j.get("link"),
                     j.get("snippet"), j.get("location"), salary=j.get("salary", ""), posted_at=j.get("updated"))
            for j in payload.get("jobs", [])]


def fetch_jooble(q: Query) -> list[dict]:
    key = env("JOOBLE_API_KEY")
    if not key:
        log.info("jooble: no key, skipped")
        return []
    out = []
    with http() as c:
        for kw in q.keywords[:4]:
            for loc in [l for l in q.locations if l.lower() != "remote"][:3] or [""]:
                r = c.post(f"https://jooble.org/api/{key}", json={"keywords": kw, "location": loc})
                if r.status_code == 200:
                    out += parse_jooble(r.json())
    return out


# ---------------- Company career boards (public ATS APIs) ----------------
def parse_greenhouse(payload: dict, board: str) -> list[dict]:
    return [make_job("greenhouse", f"{board}:{j['id']}", j.get("title"), payload.get("company_name") or board,
                     j.get("absolute_url"), j.get("content"), (j.get("location") or {}).get("name", ""),
                     posted_at=j.get("updated_at"))
            for j in payload.get("jobs", [])]


def parse_lever(payload: list, company: str) -> list[dict]:
    jobs = []
    for j in payload:
        cat = j.get("categories") or {}
        desc = (j.get("descriptionPlain") or "") + "\n" + "\n".join(
            f"{l.get('text', '')}\n" + (l.get("content") or "") for l in j.get("lists", []))
        jobs.append(make_job("lever", j["id"], j.get("text"), company, j.get("hostedUrl"), desc,
                             cat.get("location", ""), apply_url=j.get("applyUrl") or (j.get("hostedUrl", "") + "/apply"),
                             remote=j.get("workplaceType") == "remote", posted_at=j.get("createdAt")))
    return jobs


def parse_ashby(payload: dict, org: str) -> list[dict]:
    return [make_job("ashby", j["id"], j.get("title"), org, j.get("jobUrl"),
                     j.get("descriptionPlain") or j.get("descriptionHtml"), j.get("location", ""),
                     apply_url=j.get("applyUrl") or j.get("jobUrl"), remote=j.get("isRemote", False),
                     posted_at=j.get("publishedAt"))
            for j in payload.get("jobs", []) if j.get("isListed", True)]


def parse_workable(payload: dict, account: str) -> list[dict]:
    jobs = []
    for j in payload.get("jobs", []):
        loc = ", ".join(x for x in [j.get("city"), j.get("country")] if x)
        jobs.append(make_job("workable", j.get("shortcode") or j.get("id"), j.get("title"),
                             payload.get("name") or account, j.get("url") or j.get("shortlink"),
                             j.get("description"), loc, apply_url=j.get("application_url") or j.get("url"),
                             remote=j.get("telecommuting", False), posted_at=j.get("published_on")))
    return jobs


def fetch_ats(q: Query, ats: str) -> list[dict]:
    out = []
    with http() as c:
        for board in q.companies.get(ats, []) or []:
            try:
                if ats == "greenhouse":
                    r = c.get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs", params={"content": "true"})
                    jobs = parse_greenhouse(r.json(), board) if r.status_code == 200 else []
                elif ats == "lever":
                    r = c.get(f"https://api.lever.co/v0/postings/{board}", params={"mode": "json"})
                    jobs = parse_lever(r.json(), board) if r.status_code == 200 else []
                elif ats == "ashby":
                    r = c.get(f"https://api.ashbyhq.com/posting-api/job-board/{board}")
                    jobs = parse_ashby(r.json(), board) if r.status_code == 200 else []
                elif ats == "workable":
                    r = c.get(f"https://apply.workable.com/api/v1/widget/accounts/{board}", params={"details": "true"})
                    jobs = parse_workable(r.json(), board) if r.status_code == 200 else []
                else:
                    jobs = []
                out += [j for j in jobs if kw_match(j, q.keywords)]
            except Exception as e:  # noqa: BLE001
                log.warning("%s board %s failed: %s", ats, board, e)
    return out
