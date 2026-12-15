import os
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ["DB_PATH"] = str(TMP / "test.db")
os.environ["DATA_DIR"] = str(TMP / "data")
os.environ["LLM_BASE_URL"] = ""  # rule-based mode for tests
os.environ["COOKIE_SECURE"] = "0"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["SMTP_USER"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.cv_parser import heuristic_profile  # noqa: E402
from app.matcher import keyword_score  # noqa: E402
from app.sources import job_apis, scrapers  # noqa: E402
from app.sources.base import make_job  # noqa: E402

CV = """Sample Applicant
IT & Automation Manager
applicant@example.com | +966 50 000 0000 | linkedin.com/in/sample-applicant
20 years of experience in container terminal IT: Navis N4, Sparcs, EDI, SQL Server, Oracle, C#, ASP.NET,
RTLS, Autogate, OCR, automation, project management, team leadership, infrastructure, cybersecurity.
Senior Systems Engineer — previous terminal operator
"""


def test_heuristic_profile():
    p = heuristic_profile(CV)
    assert p["email"] == "applicant@example.com"
    assert "navis" in p["skills"] and "sql server" in p["skills"] and "c#" in p["skills"]
    assert p["years_experience"] == 20
    assert any("Manager" in t for t in p["titles"])


def test_keyword_score_ranks_relevant_higher():
    p = heuristic_profile(CV)
    cfg = {"locations": ["Saudi Arabia", "Remote"], "exclude_keywords": ["intern"]}
    good = make_job("x", 1, "IT Automation Manager", "Port Co", "https://a", "Navis N4, EDI, SQL Server, OCR, RTLS, automation", "Jeddah, Saudi Arabia")
    bad = make_job("x", 2, "Pastry Chef", "Bakery", "https://b", "croissants and bread", "Paris")
    intern = make_job("x", 3, "IT Intern", "Port Co", "https://c", "Navis", "Riyadh, Saudi Arabia")
    assert keyword_score(p, good, cfg)[0] > 60
    assert keyword_score(p, bad, cfg)[0] < 20
    assert keyword_score(p, intern, cfg)[0] == 0


def test_parsers():
    rem = job_apis.parse_remotive({"jobs": [{"id": 7, "title": "Dev", "company_name": "A", "url": "https://r/7",
                                             "description": "<p>Python &amp; SQL</p>", "candidate_required_location": "Worldwide"}]})
    assert rem[0]["description"] == "Python & SQL" and rem[0]["remote"] == 1
    gh = job_apis.parse_greenhouse({"jobs": [{"id": 9, "title": "Eng", "absolute_url": "https://boards.greenhouse.io/acme/jobs/9",
                                              "content": "&lt;p&gt;Hi&lt;/p&gt;", "location": {"name": "Dubai"}}]}, "acme")
    assert gh[0]["apply_type"] == "greenhouse" and gh[0]["external_id"] == "acme:9" and gh[0]["description"] == "Hi"
    lv = job_apis.parse_lever([{"id": "abc", "text": "PM", "hostedUrl": "https://jobs.lever.co/x/abc", "categories": {"location": "Riyadh"}}], "x")
    assert lv[0]["apply_url"].endswith("/apply") and lv[0]["apply_type"] == "lever"
    rok = job_apis.parse_remoteok([{"legal": "notice"}, {"id": "1", "position": "SRE", "company": "B", "url": "https://remoteok.com/1"}])
    assert len(rok) == 1
    mail = make_job("x", 5, "Ops Manager", "Co", "https://site/job", "Please send your CV to jobs@co.com today")
    assert mail["apply_type"] == "email" and mail["apply_email"] == "jobs@co.com"


def test_linkedin_card_parse():
    html = """<li><div class="base-card" data-entity-urn="urn:li:jobPosting:4012345678">
      <h3 class="base-search-card__title"> IT Manager </h3><h4 class="base-search-card__subtitle">Acme Ports</h4>
      <span class="job-search-card__location">Jeddah, Saudi Arabia</span><time datetime="2026-12-10"></time></div></li>"""
    cards = scrapers.parse_linkedin_cards(html)
    assert cards[0]["id"] == "4012345678" and cards[0]["title"] == "IT Manager" and cards[0]["company"] == "Acme Ports"


FORM = """<html><body><form id="f" onsubmit="event.preventDefault();document.body.innerHTML='<h1>Thank you for applying!</h1>'">
<label for="fn">First Name *</label><input id="fn" required>
<label for="ln">Last Name *</label><input id="ln" required>
<label for="em">Email *</label><input id="em" type="email" required>
<label for="ph">Phone</label><input id="ph">
<label for="cv">Resume/CV *</label><input id="cv" type="file" required>
<label for="cl">Cover Letter</label><textarea id="cl"></textarea>
<label for="yrs">Years of experience</label><input id="yrs" type="number">
<label><input type="checkbox" id="ok" required> I agree to the privacy policy</label>
<button type="submit">Submit Application</button></form></body></html>"""


def test_browser_fill_and_submit(tmp_path):
    from playwright.sync_api import sync_playwright

    from app.apply.engine import apply_form
    from app.apply.filler import Applicant
    form = tmp_path / "form.html"
    form.write_text(FORM)
    cvf = tmp_path / "cv.txt"
    cvf.write_text(CV)
    profile = {**heuristic_profile(CV), "full_name": "Sample Applicant"}
    job = {"id": 1, "apply_type": "greenhouse", "url": form.as_uri(), "apply_url": form.as_uri(), "title": "IT Manager", "company": "Acme"}
    cfg = {"apply": {"auto_submit_after_approval": True, "human_wait_seconds": 2}}
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        # capture values right before submit
        page.add_init_script("""document.addEventListener('submit', () => {
            window._vals = ['fn','ln','em','ph','cl','yrs'].map(i => document.getElementById(i).value);
            window._file = document.getElementById('cv').files.length; window._ok = document.getElementById('ok').checked; }, true);""")
        status, note = apply_form(page, job, Applicant(profile, CV, str(cvf), "Dear team…", job), cfg)
        vals = page.evaluate("[window._vals, window._file, window._ok]")
        b.close()
    assert status == "applied", note
    assert vals[0][:3] == ["Sample", "Applicant", "applicant@example.com"]
    assert vals[0][4] == "Dear team…" and vals[0][5] == "20"
    assert vals[1] == 1 and vals[2] is True
