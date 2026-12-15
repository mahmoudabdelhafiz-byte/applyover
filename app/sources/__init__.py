from __future__ import annotations

from typing import Callable

from . import job_apis, scrapers
from .base import Query

SOURCES: dict[str, Callable[[Query], list[dict]]] = {
    "remotive": job_apis.fetch_remotive,
    "remoteok": job_apis.fetch_remoteok,
    "arbeitnow": job_apis.fetch_arbeitnow,
    "jobicy": job_apis.fetch_jobicy,
    "adzuna": job_apis.fetch_adzuna,
    "jooble": job_apis.fetch_jooble,
    "greenhouse": lambda q: job_apis.fetch_ats(q, "greenhouse"),
    "lever": lambda q: job_apis.fetch_ats(q, "lever"),
    "ashby": lambda q: job_apis.fetch_ats(q, "ashby"),
    "workable": lambda q: job_apis.fetch_ats(q, "workable"),
    # Public guest search. Often blocked from data-centre IPs; users can also save LinkedIn,
    # Bayt or GulfTalent jobs with the browser extension ("Save this job").
    "linkedin": scrapers.fetch_linkedin,
}

__all__ = ["SOURCES", "Query"]
