"""SEO: indexable pages carry correct tags, structured data, hreflang pairs; private pages are noindex."""
import json
import re
from xml.etree import ElementTree as ET

import tests.test_core as core  # noqa: F401
from app.content import GUIDES
from tests.test_service import client

PUBLIC = ["/", "/ar", "/pricing", "/guides", "/ar/guides", "/privacy", "/terms"] + [g["path"] for g in GUIDES]


def test_public_pages_have_complete_seo():
    c = client()
    for p in PUBLIC:
        r = c.get(p)
        h = r.text
        assert r.status_code == 200, p
        t = re.search(r"<title>(.*?)</title>", h).group(1)
        d = re.search(r'name="description" content="([^"]*)"', h).group(1)
        assert 25 <= len(t) <= 65 and 60 <= len(d) <= 165, (p, len(t), len(d))
        assert len(re.findall(r"<h1[ >]", h)) == 1, p
        assert re.search(r'rel="canonical" href="https://[^"]+' + re.escape(p.rstrip("/") or "") + '"', h), p
        assert 'property="og:image"' in h and 'name="twitter:card"' in h and "noindex" not in h, p
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', h, re.S).group(1))
        assert ld["@context"] == "https://schema.org" and any(x["@type"] == "Organization" for x in ld["@graph"]), p
        assert re.search(r'<html lang="(en|ar)"', h), p


def test_hreflang_pairs_are_reciprocal():
    c = client()
    links = {}
    for p in PUBLIC:
        alts = dict(re.findall(r'rel="alternate" hreflang="([^"]+)" href="https?://[^/]+([^"]*)"', c.get(p).text))
        links[p] = alts
    for p, alts in links.items():
        for lang, target in alts.items():
            if lang == "x-default":
                continue
            back = links.get(target or "/", {})
            assert back.get(lang) == (target or "/"), (p, lang, target)


def test_landing_faq_matches_visible_text():
    h = client().get("/").text
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', h, re.S).group(1))
    faq = next(x for x in ld["@graph"] if x["@type"] == "FAQPage")
    for q in faq["mainEntity"]:
        assert q["name"].replace("'", "&#x27;") in h  # FAQ schema must mirror text users can see


def test_crawl_files_and_private_pages():
    c = client()
    robots = c.get("/robots.txt").text
    assert "Disallow: /app" in robots and "Disallow: /admin" in robots and "Sitemap: " in robots
    root = ET.fromstring(c.get("/sitemap.xml").content)
    locs = [e.text for e in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    assert len(locs) == len(PUBLIC) and all(l.startswith("https://") for l in locs)
    assert "ApplyOver" in c.get("/llms.txt").text
    assert c.get("/site.webmanifest").json()["short_name"] == "ApplyOver"
    for p in ("/login", "/register", "/api/me"):
        r = c.get(p)
        assert r.headers.get("x-robots-tag") == "noindex, nofollow", p
    assert 'content="noindex, nofollow"' in c.get("/login").text
    r = c.get("/no-such-page", headers={"accept": "text/html"})
    assert r.status_code == 404 and "noindex" in r.text
    assert c.get("/guides/no-such-guide").status_code == 404


def test_static_assets_are_versioned():
    from app.main import app
    from fastapi.testclient import TestClient
    import re
    c = TestClient(app)
    for path in ("/", "/pricing", "/privacy", "/login", "/app"):
        html = c.get(path).text
        refs = re.findall(r'/static/[\w./-]+\.(?:css|js)[^"\']*', html)
        assert refs, path
        assert all("?v=" in r for r in refs), (path, refs)
