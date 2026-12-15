"""Reads a CV (PDF / DOCX / TXT) and turns it into a structured profile."""
from __future__ import annotations

import re
from pathlib import Path

from .llm import LLM, llm

# Used when no LLM is configured, and to top up LLM output.
SKILL_VOCAB = [
    # software
    "python", "java", "c#", ".net", "asp.net", "javascript", "typescript", "react", "angular", "vue", "node.js",
    "sql", "sql server", "oracle", "postgresql", "mysql", "mongodb", "pl/sql", "t-sql", "rest", "api", "graphql",
    "docker", "kubernetes", "aws", "azure", "gcp", "linux", "devops", "ci/cd", "git", "microservices",
    "machine learning", "ai", "llm", "data analysis", "power bi", "tableau", "etl", "edi", "xml", "json",
    # infra / IT ops
    "networking", "cisco", "vmware", "active directory", "itil", "cybersecurity", "firewall", "sap", "erp",
    "it operations", "service desk", "infrastructure", "cloud", "itsm", "disaster recovery",
    # ports / logistics / automation
    "navis", "n4", "sparcs", "tos", "terminal operating system", "rtls", "ecs", "autogate", "ocr", "plc",
    "scada", "automation", "port operations", "container terminal", "logistics", "supply chain", "berth planning",
    "yard planning", "vessel planning", "gate operations", "warehouse", "wms", "iot", "rfid", "gps",
    # management
    "project management", "pmp", "agile", "scrum", "prince2", "stakeholder management", "team leadership",
    "vendor management", "budgeting", "digital transformation", "strategy", "change management",
]

TITLE_HINTS = [
    "manager", "director", "head of", "lead", "engineer", "developer", "architect", "analyst", "consultant",
    "specialist", "administrator", "officer", "superintendent", "supervisor", "coordinator", "cto", "cio",
]


def extract_text(path: str | Path) -> str:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        return "\n".join((p.extract_text() or "") for p in reader.pages).strip()
    if suffix == ".docx":
        import docx
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts).strip()
    return path.read_text(encoding="utf-8", errors="ignore").strip()


def heuristic_profile(text: str) -> dict:
    low = text.lower()
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    phone = re.search(r"(\+?\d[\d\s().-]{7,}\d)", text)
    linkedin = re.search(r"(https?://)?(www\.)?linkedin\.com/in/[\w-]+/?", text, re.I)
    skills = [s for s in SKILL_VOCAB if re.search(rf"(?<![\w]){re.escape(s)}(?![\w])", low)]
    titles = []
    for line in text.splitlines()[:80]:
        l = line.strip()
        if 3 < len(l) < 70 and any(h in l.lower() for h in TITLE_HINTS) and l not in titles:
            titles.append(l)
    years = [int(y) for y in re.findall(r"(\d{1,2})\+?\s*(?:years|yrs)", low)]
    first_line = next((l.strip() for l in text.splitlines() if l.strip()), "")
    return {
        "full_name": first_line if len(first_line.split()) <= 5 and "@" not in first_line else "",
        "email": email.group(0) if email else "",
        "phone": phone.group(1).strip() if phone else "",
        "linkedin_url": linkedin.group(0) if linkedin else "",
        "location": "",
        "headline": titles[0] if titles else "",
        "years_experience": max(years) if years else None,
        "skills": skills,
        "titles": titles[:6],
        "target_titles": titles[:3],
        "industries": [],
        "languages": [],
        "summary": "",
    }


PROFILE_PROMPT = """Extract a structured job-seeker profile from this CV.
Return JSON with exactly these keys:
full_name, email, phone, location, linkedin_url, headline (one line), years_experience (number),
skills (list of 15-40 concrete skills/technologies/domains, lowercase),
titles (job titles held, most recent first),
target_titles (5-8 job titles this person should search for next, considering seniority),
industries (list), languages (spoken languages), education (short list),
summary (3 sentences, written in first person, no name),
open_to (list from: full-time, contract, freelance, remote).

CV:
\"\"\"{cv}\"\"\""""


def parse_profile(text: str, client: LLM | None = None) -> dict:
    base = heuristic_profile(text)
    data = (client or llm).chat_json(PROFILE_PROMPT.format(cv=text[:14000]), max_tokens=1800)
    if not isinstance(data, dict):
        return base
    merged = {**base, **{k: v for k, v in data.items() if v not in (None, "", [])}}
    # keep any vocabulary skills the LLM missed
    merged["skills"] = sorted({s.lower().strip() for s in (merged.get("skills") or []) + base["skills"] if s})
    return merged
