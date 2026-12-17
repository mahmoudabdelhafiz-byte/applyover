"""Server-rendered public pages (fully in the HTML for search engines and AI crawlers): landing EN/AR, guides, pricing, 404."""
from __future__ import annotations

import html

from . import seo
from .content import FAQ, GUIDES, LANDING, pair_of

e = lambda s: html.escape(s or "", quote=True)  # noqa: E731

ICONS = {  # simple drawn icons for the feature list (stroke only)
    "match": '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/></svg>',
    "letter": '<svg viewBox="0 0 24 24"><path d="M4 6h16v12H4z"/><path d="m4 7 8 6 8-6"/></svg>',
    "extension": '<svg viewBox="0 0 24 24"><path d="M5 4h6v3a2 2 0 1 0 4 0V4h4v6h-3a2 2 0 1 0 0 4h3v6H5z"/></svg>',
    "cv": '<svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M9 13l2 2 4-4"/></svg>',
    "gaps": '<svg viewBox="0 0 24 24"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg>',
    "interview": '<svg viewBox="0 0 24 24"><path d="M4 5h16v10H9l-5 4z"/><path d="M8 9h8M8 12h5"/></svg>',
}
FEATURE_ICONS = ["match", "letter", "extension", "cv", "gaps", "interview"]


def _shell(lang: str, head: str, body: str, alt_href: str | None, scripts: str = "") -> str:
    L = LANDING[lang]
    home = "/ar" if lang == "ar" else "/"
    guides = "/ar/guides" if lang == "ar" else "/guides"
    other = "en" if lang == "ar" else "ar"
    switch = (f'<a href="{alt_href}" hreflang="{other}" lang="{other}">{"English" if lang == "ar" else "العربية"}</a>'
              if alt_href else "")
    return seo.bust(f"""<!DOCTYPE html>
<html lang="{lang}" dir="{"rtl" if lang == "ar" else "ltr"}">
<head>
<meta charset="utf-8">
{head}
</head>
<body class="site">
<header class="sh"><div class="wrap">
  <a class="logo" href="{home}" aria-label="ApplyOver home"><img src="/static/brand/mark.svg" alt="" width="32" height="32"><span>Apply<b>Over</b></span></a>
  <nav aria-label="Main">
    <a class="hide-sm" href="{guides}">{L["guides"]}</a><a class="hide-sm" href="/pricing">{L["pricing"]}</a>{switch}
    <a class="hide-sm" href="/login">{L["signin"]}</a><a class="b b-pri" href="/register"><span class="hide-xs">{L["cta"]}</span><span class="show-xs">{"ابدأ مجاناً" if lang == "ar" else "Start free"}</span></a></nav>
</div></header>
<nav class="mnav" aria-label="More"><a href="{guides}">{L["guides"]}</a><a href="/pricing">{L["pricing"]}</a><a href="/login">{L["signin"]}</a></nav>
<main>{body}</main>
<footer class="sf"><div class="wrap">
  <div><b>ApplyOver</b>{e(L["footer"])}.<br>© <span data-year></span> Barmageyat</div>
  <div><b>{"المنتج" if lang == "ar" else "Product"}</b><a href="{home}">{"الرئيسية" if lang == "ar" else "Home"}</a>
    <a href="/pricing">{L["pricing"]}</a><a href="/register">{L["cta"]}</a></div>
  <div><b>{L["guides"]}</b>{"".join(f'<a href="{g["path"]}">{e(g["title"])}</a>' for g in GUIDES if g["lang"] == lang)}</div>
  <div><b>{"قانوني" if lang == "ar" else "Legal"}</b><a href="/privacy">{"الخصوصية" if lang == "ar" else "Privacy"}</a>
    <a href="/terms">{"الشروط" if lang == "ar" else "Terms"}</a></div>
</div></footer>
<script>document.querySelectorAll('[data-year]').forEach(x=>x.textContent=new Date().getFullYear())</script>
{scripts}
</body>
</html>""")


def _demo(lang: str) -> str:
    D = LANDING[lang]["demo"]
    chips = "".join(f'<span class="chip">{e(c)}</span>' for c in D["chips"])
    tickets = "".join(
        f'<div class="ticket"><div class="score {"mid" if int(sc) < 80 else ""}">{sc}</div>'
        f'<div><b dir="ltr">{e(t)}</b><small>{e(m)}</small><span class="why">{e(w)}</span></div></div>'
        for sc, t, m, w in D["tickets"])
    fields = "".join(f'<div class="f"><span>{e(a)}</span><i>{e(b)}</i></div>' for a, b in D["fields"])
    steps = "".join(f'<li><b>{i + 1}</b>{e(t)}</li>' for i, t in enumerate(D["steps"]))
    return f"""<figure class="stage" data-step="1" aria-label="{e(D["label"])}">
  <div class="screen" aria-hidden="true">
    <div class="scene s1"><div class="sheet"><div class="scan"></div>
      <div class="who"><div class="avatar"></div><div><b>{e(D["cv_title"])}</b><div style="font-size:13px;color:#6B7895">{e(D["cv_sub"])}</div></div></div>
      <div class="bar w90"></div><div class="bar w70"></div><div class="bar w80"></div><div class="bar w40"></div><div class="bar w60"></div>
      <div class="chips">{chips}</div></div></div>
    <div class="scene s2"><div class="tickets">{tickets}</div></div>
    <div class="scene s3"><div class="letter" dir="ltr"><div class="to">{e(D["to"])}</div>
      <div class="typed" data-text="{e(D["letter"])}"></div><span class="caret"></span>
      <div class="facts" dir="{"rtl" if lang == "ar" else "ltr"}">✓ {e(D["facts"])}</div></div></div>
    <div class="scene s4"><div class="form">{fields}<button class="send" tabindex="-1">{e(D["send"])}</button>
      <div class="stamp">{e(D["stamp"])} ✓</div></div></div>
  </div>
  <div class="foot"><ol class="steps">{steps}</ol>
    <button class="ctl" type="button" aria-pressed="false" aria-label="{e(D["pause"])}" data-pause="{e(D["pause"])}" data-play="{e(D["play"])}">
      <svg class="i-pause" viewBox="0 0 16 16" aria-hidden="true"><rect x="3" y="2" width="3.5" height="12" rx="1"/><rect x="9.5" y="2" width="3.5" height="12" rx="1"/></svg>
      <svg class="i-play" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5v11l9-5.5z"/></svg></button></div>
</figure>"""


def landing(lang: str = "en") -> str:
    L = LANDING[lang]
    faq = FAQ[lang]
    path = "/ar" if lang == "ar" else "/"
    head = seo.head(L["title"], L["description"], path, lang, alternates={"en": "/", "ar": "/ar", "x-default": "/"},
                    ld=[seo.app_ld(lang, L["description"]), seo.faq_ld(faq)], css="/static/site.css", fonts=True)
    places = "".join(f'<span class="{"hot" if i in (0, 1, 6) else ""}">{e(p)}</span>' for i, p in enumerate(L["places"]))
    feats = "".join(f'<div class="feat"><div class="ico">{ICONS[ic]}</div><div><h3>{e(t)}</h3><p>{e(d)}</p></div></div>'
                    for ic, (t, d) in zip(FEATURE_ICONS, L["features"]))
    body = f"""
<section class="hero"><div class="wrap">
  <div><h1>{e(L["h1"])}</h1><p class="lead">{e(L["lead"])}</p>
    <div class="ctas"><a class="b b-pri" href="/register">{e(L["cta"])}</a><a class="b b-sec" href="#how">{e(L["cta2"])}</a></div>
    <p class="note">{e(L["note"])}</p></div>
  {_demo(lang)}
</div></section>

<section class="sec" id="how"><div class="wrap"><h2>{e(L["how_h"])}</h2>
  <ol class="timeline">{"".join(f'<li><div class="dot">{i + 1}</div><h3>{e(t)}</h3><p>{e(d)}</p></li>' for i, (t, d) in enumerate(L["how"]))}</ol>
</div></section>

<section class="sec" style="padding-top:20px"><div class="wrap"><h2>{e(L["feat_h"])}</h2><div class="feats">{feats}</div></div></section>

<section class="band"><div class="wrap"><h2>{e(L["places_h"])}</h2><div class="places">{places}</div>
  <p class="sub">{e(L["region"])}</p><a class="b b-sec" href="/register">{e(L["cta"])}</a></div></section>

<section class="sec"><div class="wrap"><h2>{e(L["trust_h"])}</h2>
  <div class="trust">{"".join(f'<div><h3>{e(t)}</h3><p>{e(d)}</p></div>' for t, d in L["trust"])}</div>
  <div class="pool" style="margin-top:56px"><div><h3>{e(L["talent_h"])}</h3><p>{e(L["talent"])}</p></div>
    <a class="b b-sec" href="/register">{e(L["cta"])}</a></div><div id="ad"></div>
</div></section>

<section class="sec" id="faq" style="padding-top:20px"><div class="wrap"><h2>{e(L["faq_h"])}</h2><div class="faq">
  {"".join(f'<details><summary>{e(q)}</summary><p>{e(a)}</p></details>' for q, a in faq)}
</div></div></section>

<section class="final"><div class="wrap"><h2>{e(L["final_h"])}</h2><a class="b b-pri" href="/register">{e(L["final_cta"])}</a></div></section>"""
    scripts = ('<script src="/static/hero.js" defer></script><script src="/static/common.js" defer></script>'
               "<script>addEventListener('DOMContentLoaded',()=>{if(window.renderAd)renderAd('landing_page',document.getElementById('ad'))})</script>")
    return _shell(lang, head, body, "/" if lang == "ar" else "/ar", scripts)


def guides_index(lang: str = "en") -> str:
    L = LANDING[lang]
    path = "/ar/guides" if lang == "ar" else "/guides"
    title = "أدلة البحث عن عمل والتقديم | ApplyOver" if lang == "ar" else "Job Search & Application Guides | ApplyOver"
    desc = ("نصائح عملية لكتابة سيرة ذاتية متوافقة مع ATS، والتقديم التلقائي بذكاء، والعثور على وظائف في الخليج ومصر."
            if lang == "ar" else "Practical guides on ATS-friendly CVs, applying with AI responsibly and finding jobs in the Gulf, Egypt and remote.")
    items = [g for g in GUIDES if g["lang"] == lang]
    head = seo.head(title, desc, path, lang, alternates={"en": "/guides", "ar": "/ar/guides", "x-default": "/guides"},
                    ld=[seo.breadcrumbs_ld([("ApplyOver", "/ar" if lang == "ar" else "/"), (L["guides"], path)]),
                        {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": seo.base() + g["path"],
                                                                   "name": g["title"]} for i, g in enumerate(items)]}],
                    css="/static/site.css", fonts=True)
    body = f"""<div class="article"><h1>{e(title.split(" | ")[0])}</h1><p class="muted">{e(desc)}</p>
    {"".join(f'<div class="list-card"><h2><a href="{g["path"]}">{e(g["title"])}</a></h2><p class="muted" style="margin:0">{e(g["description"])}</p></div>' for g in items)}
    </div>"""
    return _shell(lang, head, body, "/guides" if lang == "ar" else "/ar/guides")


def guide(g: dict) -> str:
    lang = g["lang"]
    L = LANDING[lang]
    other = pair_of(g)
    alts = {lang: g["path"]}
    if other:
        alts[other["lang"]] = other["path"]
    if "en" in alts:
        alts["x-default"] = alts["en"]
    gi = "/ar/guides" if lang == "ar" else "/guides"
    home = "/ar" if lang == "ar" else "/"
    head = seo.head(f"{g['title']} | ApplyOver", g["description"], g["path"], lang, alternates=alts if other else None,
                    ld=[seo.article_ld(g), seo.breadcrumbs_ld([("ApplyOver", home), (L["guides"], gi), (g["title"], g["path"])])],
                    og_type="article", css="/static/site.css", fonts=True)
    related = [x for x in GUIDES if x["lang"] == lang and x["slug"] != g["slug"]][:3]
    body = f"""<article class="article">
  <nav class="crumbs" aria-label="Breadcrumb"><a href="{home}">ApplyOver</a> › <a href="{gi}">{e(L["guides"])}</a></nav>
  <h1>{e(g["title"])}</h1><p class="muted" style="font-size:19px">{e(g["description"])}</p>
  <p class="muted" style="font-size:14px"><time datetime="{g["date"]}">{g["date"]}</time>, {"فريق ApplyOver" if lang == "ar" else "ApplyOver team"}</p>
  {g["body"]}
  <div class="cta-box"><div style="flex:1"><b style="font:650 20px var(--display)">{e(L["h1"])}</b>
    <div class="muted" style="font-size:15px">{e(L["description"])}</div></div><a class="b b-pri" href="/register">{e(L["cta"])}</a></div>
  {"<h2>" + ("أدلة أخرى" if lang == "ar" else "More guides") + "</h2>" + "".join(f'<p><a href="{x["path"]}">{e(x["title"])}</a></p>' for x in related) if related else ""}
</article>"""
    return _shell(lang, head, body, other["path"] if other else None)


def pricing(plans: dict, prices: list[dict]) -> str:
    lang = "en"
    feature_text = {"interview_prep": "Interview preparation for every job",
                    "salary_insights_full": "Full salary benchmarks for your role and countries",
                    "priority_refresh": "Find new jobs up to 20 times a day"}

    def items(p):
        lim = p["limits"]
        base = [f'{lim["ai_scores_per_day"]} AI match scores a day',
                f'{lim["ai_letters_per_month"]} AI cover letters a month (up to {lim.get("ai_letters_per_day", lim["ai_letters_per_month"])} a day)',
                f'Auto-apply to {lim["applications_per_day"]} jobs a day', "CV check, skill gaps and learning plan",
                "Daily job matches from many sources"]
        return base + [feature_text.get(f, f) for f in p.get("features") or []]

    title = "ApplyOver Pricing: Free AI Job Applications, Optional Pro"
    desc = "ApplyOver is free to start: AI job matching, cover letters, CV check and auto-apply. Pro adds higher limits and interview prep."
    offers = [{"@type": "Offer", "name": "Free", "price": "0", "priceCurrency": "USD"}]
    head = seo.head(title, desc, "/pricing", lang, ld=[seo.app_ld(lang, desc) | {"offers": offers},
                                                      seo.breadcrumbs_ld([("ApplyOver", "/"), ("Pricing", "/pricing")])],
                    css="/static/site.css", fonts=True)
    cards = ""
    for k, p in plans.items():
        sub = "Free forever" if k == "free" else (", ".join(e(x.get("label") or "") for x in prices if x.get("plan") == k) or "Paid plan")
        cards += (f'<div class="plan {"pro" if k == "pro" else ""}"><h2>{e(p["name"])}</h2><div class="muted">{sub}</div>'
                  f'<ul>{"".join(f"<li>{e(x)}</li>" for x in items(p))}</ul>'
                  f'<a class="b {"b-pri" if k == "pro" else "b-sec"}" href="/register">{"Start free, upgrade any time" if k == "pro" else "Create a free account"}</a></div>')
    body = f"""<div class="article" style="max-width:960px"><h1 style="text-align:center">Free to start. Pro when you're serious.</h1>
  <p class="muted" dir="rtl" lang="ar" style="text-align:center">مجاني للبدء، و Pro عندما تريد التقديم بسرعة أكبر</p>
  <div class="plans">{cards}</div>
  <p class="muted" style="text-align:center;font-size:14.5px;margin-top:26px">Prices are shown in your currency at checkout, including any VAT.
  Payments are processed by Paddle. Cancel any time from your account. Your privacy choices, data export and account deletion are always free.</p></div>"""
    return _shell(lang, head, body, None)


def not_found(lang: str = "en") -> str:
    head = seo.head("Page not found | ApplyOver", "This page doesn't exist.", "/404", lang, noindex=True,
                    css="/static/site.css", fonts=True)
    body = f"""<div class="article" style="text-align:center;padding:90px 28px"><h1>{"الصفحة غير موجودة" if lang == "ar" else "Page not found"}</h1>
  <p class="muted">{"ربما نُقلت هذه الصفحة." if lang == "ar" else "This page may have moved."}</p>
  <p style="display:flex;gap:12px;justify-content:center"><a class="b b-pri" href="{"/ar" if lang == "ar" else "/"}">{"الرئيسية" if lang == "ar" else "Go to the home page"}</a>
  <a class="b b-sec" href="{"/ar/guides" if lang == "ar" else "/guides"}">{LANDING[lang]["guides"]}</a></p></div>"""
    return _shell(lang, head, body, None)


def sitemap_pages() -> list[dict]:
    lm = max(g["date"] for g in GUIDES)
    pages = [
        {"path": "/", "priority": "1.0", "changefreq": "weekly", "lastmod": lm, "alternates": {"en": "/", "ar": "/ar", "x-default": "/"}},
        {"path": "/ar", "priority": "1.0", "changefreq": "weekly", "lastmod": lm, "alternates": {"en": "/", "ar": "/ar", "x-default": "/"}},
        {"path": "/pricing", "priority": "0.8", "changefreq": "monthly"},
        {"path": "/guides", "priority": "0.7", "changefreq": "weekly", "lastmod": lm,
         "alternates": {"en": "/guides", "ar": "/ar/guides", "x-default": "/guides"}},
        {"path": "/ar/guides", "priority": "0.7", "changefreq": "weekly", "lastmod": lm,
         "alternates": {"en": "/guides", "ar": "/ar/guides", "x-default": "/guides"}},
        {"path": "/privacy", "priority": "0.3", "changefreq": "yearly"},
        {"path": "/terms", "priority": "0.3", "changefreq": "yearly"},
    ]
    for g in GUIDES:
        other = pair_of(g)
        alts = None
        if other:
            alts = {g["lang"]: g["path"], other["lang"]: other["path"]}
            alts["x-default"] = alts["en"]
        pages.append({"path": g["path"], "priority": "0.6", "changefreq": "monthly", "lastmod": g.get("updated", g["date"]),
                      "alternates": alts})
    return pages


def llms_txt() -> str:
    b = seo.base()
    lines = ["# ApplyOver", "",
             "> ApplyOver is a free AI job-application service by Barmageyat. Job seekers upload their CV once; ApplyOver finds "
             "matching jobs (Saudi Arabia, UAE, Qatar, Kuwait, Bahrain, Oman, Egypt and remote), scores them, writes tailored "
             "cover letters from the CV only, and a browser extension (Chrome/Edge) fills and submits applications the user "
             "approves. On LinkedIn the user presses the final Submit. Free plan; optional Pro plan.", "",
             "## Key pages", f"- [Home (English)]({b}/): what ApplyOver does and FAQ",
             f"- [الصفحة الرئيسية (Arabic)]({b}/ar): Arabic version", f"- [Pricing]({b}/pricing): Free vs Pro",
             f"- [Privacy]({b}/privacy)", f"- [Terms]({b}/terms)", "", "## Guides"]
    lines += [f"- [{g['title']}]({b}{g['path']}): {g['description']}" for g in GUIDES]
    return "\n".join(lines) + "\n"
