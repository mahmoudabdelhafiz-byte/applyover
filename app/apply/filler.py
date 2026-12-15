"""Generic form filler: reads every visible field and its label, maps it to profile data,
asks the LLM for unusual questions, uploads the CV, and reports what it could not answer."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from typing import Callable, Optional

log = logging.getLogger("filler")

SCAN_JS = r"""
(root) => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return (r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none') || el.type === 'file'; };
  const clean = t => (t || '').replace(/\s+/g, ' ').trim().slice(0, 300);
  const labelOf = el => {
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) return clean(l.innerText); }
    const wrap = el.closest('label'); if (wrap) return clean(wrap.innerText);
    if (el.getAttribute('aria-label')) return clean(el.getAttribute('aria-label'));
    const lb = el.getAttribute('aria-labelledby');
    if (lb) return clean(lb.split(' ').map(i => (document.getElementById(i)||{}).innerText||'').join(' '));
    const fs = el.closest('fieldset'); if (fs && fs.querySelector('legend')) return clean(fs.querySelector('legend').innerText);
    let p = el.parentElement;
    for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
      const l = p.querySelector('label, .label, .application-label, legend'); if (l && clean(l.innerText)) return clean(l.innerText);
    }
    return clean(el.placeholder || el.name || el.id);
  };
  const groupLabel = el => {
    const fs = el.closest('fieldset, [role=radiogroup], [role=group]');
    if (fs) { const l = fs.querySelector('legend, label, .label'); if (l) return clean(l.innerText); }
    return labelOf(el);
  };
  const out = []; let i = 0;
  root.querySelectorAll('input, textarea, select').forEach(el => {
    const type = (el.type || el.tagName).toLowerCase();
    if (['hidden','submit','button','image','reset','search'].includes(type) || el.disabled || !vis(el)) return;
    el.setAttribute('data-as-idx', String(i));
    const d = { idx: i++, tag: el.tagName.toLowerCase(), type, name: el.name || '', id: el.id || '',
      label: labelOf(el), required: el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(labelOf(el)),
      value: (type === 'checkbox' || type === 'radio') ? el.checked : (el.value || ''), accept: el.accept || '' };
    if (el.tagName === 'SELECT') d.options = [...el.options].map(o => clean(o.text)).filter(Boolean);
    if (type === 'radio' || type === 'checkbox') { d.group = groupLabel(el); d.option = labelOf(el); }
    out.push(d);
  });
  return out;
}
"""


@dataclass
class Applicant:
    profile: dict
    cv_text: str
    resume_path: str
    cover_letter: str
    job: dict
    cover_letter_file: str | None = None
    # (question, options) -> answer or None. The agent asks the server's AI; tests pass None.
    answerer: Optional[Callable[[str, list], Optional[str]]] = None

    def ask(self, question: str, options: list | None = None) -> str | None:
        if not self.answerer:
            return None
        try:
            return self.answerer(question, options or [])
        except Exception:  # noqa: BLE001
            return None

    @property
    def first(self) -> str:
        return (self.profile.get("full_name") or "").split(" ")[0]

    @property
    def last(self) -> str:
        parts = (self.profile.get("full_name") or "").split(" ")
        return " ".join(parts[1:]) if len(parts) > 1 else ""


def _p(a: Applicant, key: str) -> str:
    v = a.profile.get(key)
    return "" if v is None else str(v)


# (regex on label, value getter). Order matters: first match wins.
RULES: list[tuple[str, callable]] = [
    (r"first\s*name|given name|forename", lambda a: a.first),
    (r"last\s*name|surname|family name", lambda a: a.last),
    (r"^(full\s*)?name\b|your name|legal name", lambda a: _p(a, "full_name")),
    (r"e-?mail", lambda a: _p(a, "email")),
    (r"phone|mobile|telephone|whatsapp", lambda a: _p(a, "phone")),
    (r"linkedin", lambda a: _p(a, "linkedin_url")),
    (r"github", lambda a: _p(a, "github_url")),
    (r"website|portfolio|personal (site|url)", lambda a: _p(a, "website") or _p(a, "linkedin_url")),
    (r"current (company|employer)|^company$|organi[sz]ation", lambda a: _p(a, "current_company")),
    (r"current (job )?title|current (role|position)", lambda a: (a.profile.get("titles") or [""])[0]),
    (r"years of (professional )?experience|total experience|how many years", lambda a: _p(a, "years_experience")),
    (r"(salary|compensation|pay).*(expect|desired|requirement)|expected (salary|ctc)", lambda a: _p(a, "expected_salary")),
    (r"current (salary|ctc)", lambda a: _p(a, "current_salary")),
    (r"notice period|when can you start|start date|availability", lambda a: _p(a, "notice_period")),
    (r"nationality|citizenship", lambda a: _p(a, "nationality")),
    (r"(city|location|address|where are you based|country of residence)", lambda a: _p(a, "location")),
    (r"sponsor|visa", lambda a: _p(a, "needs_sponsorship")),
    (r"relocat", lambda a: _p(a, "willing_to_relocate")),
    (r"cover letter|why .*(interested|join|this role)|additional information|message to", lambda a: a.cover_letter),
    (r"how did you hear|source|referr", lambda a: "Job board"),
]

CONSENT = re.compile(r"agree|consent|privacy|terms|acknowledge|certify|confirm that", re.I)


def value_for(label: str, a: Applicant) -> str | None:
    l = (label or "").lower().replace("*", "").strip()
    for pattern, getter in RULES:
        if re.search(pattern, l):
            v = getter(a)
            return v or None
    return None


def _best_option(answer: str, options: list[str]) -> str | None:
    if not answer or not options:
        return None
    a = answer.lower().strip()
    for o in options:
        if o.lower() == a:
            return o
    for o in options:
        if a in o.lower() or o.lower() in a:
            return o
    if a.startswith(("yes", "no")):
        for o in options:
            if o.lower().startswith(a[:2] if a.startswith("no") else "yes"):
                return o
    return None


def fill_form(page, a: Applicant, use_llm: bool = True) -> dict:
    """Fill every field we can on the current page. Returns {'filled': n, 'unresolved': [labels]}."""
    fields = page.evaluate(SCAN_JS, page.locator("body").element_handle())
    filled, unresolved, done_groups, resume_done = 0, [], set(), False

    for f in fields:
        loc = page.locator(f"[data-as-idx='{f['idx']}']").first
        label = f["label"] or f["name"]
        try:
            # ---- file uploads ----
            if f["type"] == "file":
                lab = label.lower()
                if re.search(r"cover", lab) and a.cover_letter_file:
                    loc.set_input_files(a.cover_letter_file); filled += 1
                elif not resume_done:  # first non-cover-letter upload gets the CV
                    loc.set_input_files(a.resume_path); filled += 1; resume_done = True
                continue

            # ---- checkboxes & radios ----
            if f["type"] in ("checkbox", "radio"):
                group = f.get("group") or label
                if f["type"] == "checkbox" and CONSENT.search(f.get("option") or label):
                    if not f["value"]:
                        loc.check(force=True); filled += 1
                    continue
                if group in done_groups:
                    continue
                opts = [x.get("option") or "" for x in fields if (x.get("group") or x["label"]) == group
                        and x["type"] == f["type"]]
                ans = value_for(group, a)
                if not ans and use_llm:
                    ans = a.ask(group, opts)
                choice = _best_option(ans or "", opts)
                if choice:
                    target = next(x for x in fields if (x.get("group") or x["label"]) == group and x.get("option") == choice)
                    page.locator(f"[data-as-idx='{target['idx']}']").first.check(force=True)
                    filled += 1; done_groups.add(group)
                elif f["required"]:
                    unresolved.append(group); done_groups.add(group)
                continue

            # ---- skip already-filled fields ----
            if f["value"] and f["tag"] != "select":
                continue

            ans = value_for(label, a)
            if not ans and use_llm and len(label) > 3:
                ans = a.ask(label, f.get("options"))

            if f["tag"] == "select":
                choice = _best_option(ans or "", f.get("options", []))
                if choice:
                    loc.select_option(label=choice); filled += 1
                elif f["required"]:
                    unresolved.append(label)
                continue

            if ans:
                if f["type"] == "number":
                    m = re.search(r"\d+(\.\d+)?", ans)
                    ans = m.group(0) if m else ""
                if ans:
                    loc.fill(ans); filled += 1
                    # autocomplete widgets (e.g. location) need a pick
                    if re.search(r"location|city", label, re.I):
                        page.wait_for_timeout(800)
                        opt = page.locator("[role=option]").first
                        if opt.count():
                            opt.click()
                    continue
            if f["required"]:
                unresolved.append(label)
        except Exception as e:  # noqa: BLE001
            log.debug("field %s failed: %s", label, e)
            if f.get("required"):
                unresolved.append(label)
    return {"filled": filled, "unresolved": unresolved}


def write_cover_letter_docx(text: str, path: Path) -> str:
    import docx
    d = docx.Document()
    for para in text.split("\n\n"):
        d.add_paragraph(para.strip())
    d.save(str(path))
    return str(path)
