"""Internal (Barmageyat-only) analytics over the job-preferences questionnaire.

Privacy by design: only aggregates are returned, never individual rows. Any group smaller than
`analytics.min_group_size` (default 5) is suppressed, so no single person's salary or plans can be read off."""
from __future__ import annotations

import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import db
from .questionnaire import AVAILABILITY, EMPLOYMENT, LEVELS, WORK_MODES
from .settings import load_config


def _k() -> int:
    return int((load_config().get("analytics") or {}).get("min_group_size", 5))


def _pct(a: int, b: int) -> int | None:
    return round(100 * a / b) if b else None


def _quartiles(vals: list[float]) -> dict:
    vals = sorted(vals)
    if len(vals) == 1:
        return {"p25": vals[0], "median": vals[0], "p75": vals[0]}
    q = statistics.quantiles(vals, n=4, method="inclusive")
    return {"p25": round(q[0]), "median": round(q[1]), "p75": round(q[2])}


def _dist(counter: Counter, labels: dict | None = None, top: int = 20) -> list[dict]:
    return [{"key": k, "label": (labels or {}).get(k, k), "n": n} for k, n in counter.most_common(top)]


def build(country: str = "", family: str = "", level: str = "", mode: str = "", days: int = 0) -> dict:
    K = _k()
    rows = db.all_preferences(days or None)
    if country:
        rows = [r for r in rows if country in r["target_countries"]]
    if family:
        rows = [r for r in rows if r["role_family"] == family]
    if level:
        rows = [r for r in rows if r["level"] == level]
    if mode:
        rows = [r for r in rows if mode in r["work_modes"]]
    n = len(rows)
    out = {"n": n, "min_group_size": K, "suppressed": 0 < n < K}
    if n < K:
        out["message"] = f"Fewer than {K} people match these filters — widen the filters to see results."
        return out

    sal = [r["salary_usd_month"] for r in rows if r.get("salary_usd_month")]
    modes = Counter(m for r in rows for m in r["work_modes"])
    remote_only = sum(1 for r in rows if r["work_modes"] == ["remote"])
    countries = Counter(c for r in rows for c in r["target_countries"])
    out["kpis"] = {
        "respondents": n,
        "remote_pct": _pct(modes.get("remote", 0), n),
        "remote_only_pct": _pct(remote_only, n),
        "onsite_pct": _pct(modes.get("onsite", 0), n),
        "median_salary_usd": _quartiles(sal)["median"] if len(sal) >= K else None,
        "salary_answers": len(sal),
        "top_country": countries.most_common(1)[0][0] if countries else None,
        "relocate_pct": _pct(sum(1 for r in rows if r["relocate"] == "yes"), n),
        "available_now_pct": _pct(sum(1 for r in rows if r["availability"] == "now"), n),
    }
    out["work_modes"] = _dist(modes, WORK_MODES)
    out["employment"] = _dist(Counter(m for r in rows for m in r["employment_types"]), EMPLOYMENT)
    out["countries"] = _dist(countries, top=15)
    out["families"] = _dist(Counter(r["role_family"] or "Other" for r in rows))
    out["levels"] = _dist(Counter(r["level"] for r in rows if r["level"]), LEVELS)
    out["availability"] = _dist(Counter(r["availability"] for r in rows if r["availability"]), AVAILABILITY)
    out["relocate"] = _dist(Counter(r["relocate"] for r in rows if r["relocate"]), {"yes": "Yes", "no": "No", "maybe": "Maybe"})

    # cross-tabs: suppress small groups
    # count titles case-insensitively, display the most common spelling users typed (keeps "IT", ".NET" intact)
    spellings: dict = {}
    for r in rows:
        for t in r["desired_titles"][:2]:
            spellings.setdefault(" ".join(t.lower().split()), Counter())[t.strip()] += 1
    titles = Counter({sp.most_common(1)[0][0]: sum(sp.values()) for sp in spellings.values()})
    out["titles"] = [d for d in _dist(titles, top=40) if d["n"] >= K][:20]
    flows = Counter((r["current_country"] or "Not given", c) for r in rows for c in r["target_countries"]
                    if c != r["current_country"])
    out["flows"] = [{"from": a, "to": b, "n": v} for (a, b), v in flows.most_common(40) if v >= K][:12]

    def salary_groups(keyf) -> list[dict]:
        groups: dict = {}
        for r in rows:
            if r.get("salary_usd_month"):
                for key in keyf(r):
                    groups.setdefault(key, []).append(r["salary_usd_month"])
        res, hidden = [], 0
        for key, vals in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            if len(vals) >= K:
                res.append({"group": key, "n": len(vals), **_quartiles(vals)})
            else:
                hidden += 1
        if hidden:
            res.append({"group": f"{hidden} smaller group(s)", "n": None, "p25": None, "median": None, "p75": None, "hidden": True})
        return res

    out["salary_by_family"] = salary_groups(lambda r: [r["role_family"] or "Other"])
    out["salary_by_family_level"] = salary_groups(lambda r: [f"{r['role_family'] or 'Other'} · {LEVELS.get(r['level'], r['level'] or 'any level')}"])
    out["salary_by_country"] = salary_groups(lambda r: r["target_countries"] or ["Remote / any"])
    out["salary_by_mode"] = salary_groups(lambda r: [WORK_MODES[m].split(" · ")[0] for m in r["work_modes"]])

    # weekly trend (last 12 weeks) of questionnaire completions
    now = datetime.now(timezone.utc)
    weeks = Counter()
    for r in rows:
        try:
            t = datetime.fromisoformat(r["created_at"])
        except (TypeError, ValueError):
            continue
        age = (now - t).days // 7
        if age < 12:
            weeks[age] += 1
    out["trend"] = [{"week": (now - timedelta(weeks=w)).date().isoformat(), "n": weeks.get(w, 0)} for w in range(11, -1, -1)]
    return out


def filter_options() -> dict:
    rows = db.all_preferences()
    return {"countries": sorted({c for r in rows for c in r["target_countries"]}),
            "families": sorted({r["role_family"] for r in rows if r["role_family"]}),
            "levels": LEVELS, "modes": {k: v.split(" · ")[0] for k, v in WORK_MODES.items()}}


def to_csv(data: dict) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ApplyOver internal analytics — aggregated, groups under", data.get("min_group_size"), "suppressed"])
    w.writerow([])
    if data.get("kpis"):
        w.writerow(["KPI", "value"])
        for k, v in data["kpis"].items():
            w.writerow([k, v])
        w.writerow([])
    for section in ("work_modes", "employment", "countries", "families", "levels", "availability", "relocate", "titles"):
        w.writerow([section, "count"])
        for d in data.get(section, []):
            w.writerow([d["label"], d["n"]])
        w.writerow([])
    for section in ("salary_by_family", "salary_by_family_level", "salary_by_country", "salary_by_mode"):
        w.writerow([section, "n", "p25 USD/month", "median USD/month", "p75 USD/month"])
        for d in data.get(section, []):
            w.writerow([d["group"], d["n"], d["p25"] if d["p25"] is not None else "suppressed", d["median"] if d["median"] is not None else "suppressed",
                        d["p75"] if d["p75"] is not None else "suppressed"])
        w.writerow([])
    return buf.getvalue()


def user_insights(pref: dict, full: bool) -> dict:
    """Salary benchmark for one user's own target (their role family, level, countries) — aggregates only."""
    K = _k()
    rows = [r for r in db.all_preferences() if r.get("salary_usd_month") and r["role_family"] == pref["role_family"]]
    fam_vals = [r["salary_usd_month"] for r in rows]
    out = {"role_family": pref["role_family"], "level": LEVELS.get(pref.get("level"), pref.get("level")), "min_group_size": K,
           "your_expectation_usd": pref.get("salary_usd_month"), "family": None, "by_level": None, "by_country": []}
    if len(fam_vals) >= K:
        q = _quartiles(fam_vals)
        out["family"] = {"n": len(fam_vals), "median": q["median"], **({"p25": q["p25"], "p75": q["p75"]} if full else {})}
    if not full:
        return out
    lvl = [r["salary_usd_month"] for r in rows if r["level"] == pref.get("level")]
    if len(lvl) >= K:
        out["by_level"] = {"n": len(lvl), **_quartiles(lvl)}
    for c in pref.get("target_countries") or []:
        vals = [r["salary_usd_month"] for r in rows if c in r["target_countries"]]
        if len(vals) >= K:
            out["by_country"].append({"country": c, "n": len(vals), **_quartiles(vals)})
    return out
