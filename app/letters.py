"""Tailored cover letters and answers to application-form questions."""
from __future__ import annotations

from .llm import LLM, llm

LETTER_PROMPT = """Write a tailored cover letter for this application.
Rules: 180-260 words, confident and specific, no clichés ("I am writing to express"), no invented facts —
use only what is in the CV. Connect 2-3 concrete achievements to the job's top requirements.
Sign off with the candidate's name exactly as given: "{name}". No placeholders like [Company].

CV:
\"\"\"{cv}\"\"\"

JOB: {title} at {company} ({location})
\"\"\"{description}\"\"\""""


def draft_cover_letter(profile: dict, cv_text: str, job: dict, client: LLM | None = None) -> str:
    name = profile.get("full_name") or ""
    text = (client or llm).chat(LETTER_PROMPT.format(
        name=name, cv=cv_text[:9000], title=job.get("title", ""), company=job.get("company", ""),
        location=job.get("location", ""), description=(job.get("description") or "")[:5000],
    ), temperature=0.5, max_tokens=700)
    if text:
        return text.strip()
    # Rule-based fallback
    skills = ", ".join((profile.get("skills") or [])[:5])
    years = profile.get("years_experience")
    exp = f"{years}+ years of experience" if years else "solid hands-on experience"
    company = job.get("company") or "your team"
    return (
        f"Dear Hiring Team,\n\n"
        f"I'm applying for the {job.get('title', 'open')} role at {company}. I bring {exp}"
        f"{' as ' + profile['headline'] if profile.get('headline') else ''}, with strengths in {skills}.\n\n"
        f"{profile.get('summary', '')}\n\n"
        f"I'd welcome the chance to discuss how I can contribute to {company}.\n\n"
        f"Best regards,\n{name}"
    ).strip()


ANSWER_PROMPT = """Answer this job-application form question for the candidate, truthfully, using only the CV.
Keep it short: a number, yes/no, or 1-3 sentences. If the CV cannot answer it, reply exactly: UNKNOWN

Question: {question}
Options (if any): {options}
Job: {title} at {company}
CV:
\"\"\"{cv}\"\"\""""


def answer_question(question: str, profile: dict, cv_text: str, job: dict, options: list[str] | None = None,
                    client: LLM | None = None) -> str | None:
    text = (client or llm).chat(ANSWER_PROMPT.format(
        question=question, options=", ".join(options or []) or "free text",
        title=job.get("title", ""), company=job.get("company", ""), cv=cv_text[:7000],
    ), temperature=0.1, max_tokens=200)
    if not text or "UNKNOWN" in text:
        return None
    return text.strip().strip('"')
