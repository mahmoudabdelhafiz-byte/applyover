"""SEO helpers: <head> tags, structured data (JSON-LD), robots.txt, sitemap.xml, llms.txt, web manifest."""
from __future__ import annotations

import html
import json
from datetime import date

from .settings import env

BRAND = "ApplyOver"
ORG = "Barmageyat"


def base() -> str:
    return (env("BASE_URL") or "https://applyover.com").rstrip("/")


def _e(s: str) -> str:
    return html.escape(s or "", quote=True)


def org_ld() -> dict:
    same_as = [u.strip() for u in env("SOCIAL_LINKS").split(",") if u.strip()]
    d = {"@type": "Organization", "@id": f"{base()}/#org", "name": BRAND, "url": base() + "/",
         "logo": f"{base()}/static/brand/icon-512.png",
         "parentOrganization": {"@type": "Organization", "name": ORG, "url": "https://barmageyat.net"}}
    if same_as:
        d["sameAs"] = same_as
    return d


def website_ld(lang: str) -> dict:
    return {"@type": "WebSite", "@id": f"{base()}/#website", "name": BRAND, "url": base() + "/",
            "inLanguage": ["en", "ar"], "publisher": {"@id": f"{base()}/#org"}}


def app_ld(lang: str, description: str) -> dict:
    return {"@type": "WebApplication", "@id": f"{base()}/#app", "name": BRAND, "url": base() + ("/ar" if lang == "ar" else "/"),
            "applicationCategory": "BusinessApplication", "applicationSubCategory": "Job search",
            "operatingSystem": "Web, Google Chrome, Microsoft Edge", "inLanguage": lang, "description": description,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD", "category": "free"},
            "publisher": {"@id": f"{base()}/#org"}}


def faq_ld(items: list[tuple[str, str]]) -> dict:
    return {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q,
                                                "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in items]}


def breadcrumbs_ld(crumbs: list[tuple[str, str]]) -> dict:
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": base() + p} for i, (n, p) in enumerate(crumbs)]}


def article_ld(g: dict) -> dict:
    return {"@type": "Article", "headline": g["title"], "description": g["description"], "inLanguage": g["lang"],
            "datePublished": g["date"], "dateModified": g.get("updated", g["date"]),
            "mainEntityOfPage": base() + g["path"], "image": f"{base()}/static/brand/og-{g['lang']}.png",
            "author": {"@id": f"{base()}/#org"}, "publisher": {"@id": f"{base()}/#org"}}


def head(title: str, description: str, path: str, lang: str = "en", alternates: dict | None = None,
         ld: list[dict] | None = None, noindex: bool = False, og_type: str = "website",
         css: str = "/static/style.css", fonts: bool = False) -> str:
    """Everything that belongs in <head> for one page."""
    url = base() + path
    tags = [
        f"<title>{_e(title)}</title>",
        f'<meta name="description" content="{_e(description)}">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="theme-color" content="#2563eb">',
        f'<link rel="canonical" href="{_e(url)}">' if not noindex else "",
        f'<meta name="robots" content="{"noindex, nofollow" if noindex else "index, follow, max-image-preview:large, max-snippet:-1"}">',
        '<link rel="icon" href="/favicon.ico" sizes="any">',
        '<link rel="icon" type="image/svg+xml" href="/static/brand/mark.svg">',
        '<link rel="apple-touch-icon" href="/static/brand/apple-touch-icon.png">',
        '<link rel="manifest" href="/site.webmanifest">',
        f'<link rel="stylesheet" href="{css}">',
    ]
    if fonts:  # self-hosted variable fonts, preloaded for the language shown first
        files = ["readex-arabic.woff2", "bricolage-latin.woff2"] if lang == "ar" else ["bricolage-latin.woff2", "readex-latin.woff2"]
        tags[:0] = [f'<link rel="preload" href="/static/fonts/{f}" as="font" type="font/woff2" crossorigin>' for f in files]
    if not noindex:
        for hl, p in (alternates or {}).items():
            tags.append(f'<link rel="alternate" hreflang="{hl}" href="{_e(base() + p)}">')
        if alternates and "x-default" not in alternates and "en" in alternates:
            tags.append(f'<link rel="alternate" hreflang="x-default" href="{_e(base() + alternates["en"])}">')
        og_img = f"{base()}/static/brand/og-{'ar' if lang == 'ar' else 'en'}.png"
        tags += [
            f'<meta property="og:type" content="{og_type}">', f'<meta property="og:site_name" content="{BRAND}">',
            f'<meta property="og:title" content="{_e(title)}">', f'<meta property="og:description" content="{_e(description)}">',
            f'<meta property="og:url" content="{_e(url)}">', f'<meta property="og:image" content="{og_img}">',
            '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
            f'<meta property="og:image:alt" content="{_e(BRAND)} — {_e(description[:90])}">',
            f'<meta property="og:locale" content="{"ar_SA" if lang == "ar" else "en_US"}">',
            f'<meta property="og:locale:alternate" content="{"en_US" if lang == "ar" else "ar_SA"}">',
            '<meta name="twitter:card" content="summary_large_image">',
            f'<meta name="twitter:title" content="{_e(title)}">', f'<meta name="twitter:description" content="{_e(description)}">',
            f'<meta name="twitter:image" content="{og_img}">',
        ]
        if env("TWITTER_HANDLE"):
            tags.append(f'<meta name="twitter:site" content="{_e(env("TWITTER_HANDLE"))}">')
        for name, key in (("google-site-verification", "GOOGLE_SITE_VERIFICATION"), ("msvalidate.01", "BING_SITE_VERIFICATION"),
                          ("yandex-verification", "YANDEX_VERIFICATION")):
            if env(key):
                tags.append(f'<meta name="{name}" content="{_e(env(key))}">')
        graph = [org_ld(), website_ld(lang)] + (ld or [])
        tags.append('<script type="application/ld+json">' +
                    json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("</", "<\\/") +
                    "</script>")
    return "\n".join(t for t in tags if t)


# ------------------------------------------------------------------ crawl files
PRIVATE = ["/app", "/admin", "/api/", "/go/", "/login", "/register", "/reset", "/verify", "/unsubscribe"]


def robots_txt() -> str:
    lines = ["# ApplyOver", "User-agent: *", "Allow: /"] + [f"Disallow: {p}" for p in PRIVATE]
    # AI search & answer engines may read public pages (helps answers that cite ApplyOver)
    for bot in ("GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "PerplexityBot",
                "Google-Extended", "Applebot-Extended", "Bingbot"):
        lines += ["", f"User-agent: {bot}", "Allow: /"] + [f"Disallow: {p}" for p in PRIVATE]
    lines += ["", f"Sitemap: {base()}/sitemap.xml"]
    return "\n".join(lines) + "\n"


def sitemap_xml(pages: list[dict]) -> str:
    """pages: [{path, lastmod, alternates: {lang: path}, priority, changefreq}]"""
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for p in pages:
        out.append("  <url>")
        out.append(f"    <loc>{_e(base() + p['path'])}</loc>")
        out.append(f"    <lastmod>{p.get('lastmod') or date.today().isoformat()}</lastmod>")
        if p.get("changefreq"):
            out.append(f"    <changefreq>{p['changefreq']}</changefreq>")
        if p.get("priority"):
            out.append(f"    <priority>{p['priority']}</priority>")
        for hl, ap in (p.get("alternates") or {}).items():
            out.append(f'    <xhtml:link rel="alternate" hreflang="{hl}" href="{_e(base() + ap)}"/>')
        out.append("  </url>")
    out.append("</urlset>")
    return "\n".join(out) + "\n"


def manifest() -> dict:
    return {"name": "ApplyOver — AI job applications", "short_name": BRAND, "start_url": "/app", "scope": "/",
            "display": "standalone", "background_color": "#f5f7fb", "theme_color": "#2563eb", "lang": "en",
            "description": "Upload your CV once. Get matched jobs, tailored cover letters and applications for the jobs you approve.",
            "icons": [{"src": "/static/brand/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/static/brand/icon-512.png", "sizes": "512x512", "type": "image/png"},
                      {"src": "/static/brand/icon-maskable-512.png", "sizes": "512x512", "type": "image/png",
                       "purpose": "maskable"}]}


# ------------------------------------------------------------------ cache busting for CSS/JS
# Static files are cached by browsers for a long time, so after an update people could keep the old
# CSS/JS. Every page links them with ?v=<content hash>, which changes whenever the file changes.
import hashlib as _hashlib
import re as _re
from pathlib import Path as _Path

_STATIC = _Path(__file__).parent / "static"
_ASSET_RE = _re.compile(r'(/static/[A-Za-z0-9_./-]+\.(?:css|js))(?=["\'])')
_versions: dict[str, str] = {}


def _version(path: str) -> str:
    if path not in _versions:
        f = _STATIC / path[len("/static/"):]
        try:
            _versions[path] = _hashlib.sha1(f.read_bytes()).hexdigest()[:10]
        except OSError:
            _versions[path] = "0"
    return _versions[path]


def bust(html: str) -> str:
    return _ASSET_RE.sub(lambda m: f"{m.group(1)}?v={_version(m.group(1))}", html)
