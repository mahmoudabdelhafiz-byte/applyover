"""Service email (verification, password reset, talent-pool contact, email applications)."""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from .settings import env

log = logging.getLogger("mailer")


def configured() -> bool:
    return bool(env("SMTP_HOST") and env("SMTP_USER") and env("SMTP_PASSWORD"))


def send(to: str, subject: str, body: str, reply_to: str | None = None, from_name: str | None = None,
         attachment: str | None = None) -> bool:
    if not configured():
        log.warning("SMTP not configured — email to %s not sent: %s", to, subject)
        return False
    msg = EmailMessage()
    sender = env("SMTP_FROM") or env("SMTP_USER")
    msg["From"] = formataddr((from_name or env("SERVICE_NAME", "ApplyOver"), sender))
    msg["To"] = to
    msg["Subject"] = subject
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    if attachment:
        p = Path(attachment)
        sub = {".pdf": "pdf", ".docx": "vnd.openxmlformats-officedocument.wordprocessingml.document"}.get(p.suffix.lower(), "octet-stream")
        msg.add_attachment(p.read_bytes(), maintype="application", subtype=sub, filename=p.name)
    port = int(env("SMTP_PORT", "587"))
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(env("SMTP_HOST"), port, context=ctx, timeout=30) as s:
            s.login(env("SMTP_USER"), env("SMTP_PASSWORD"))
            s.send_message(msg)
    else:
        with smtplib.SMTP(env("SMTP_HOST"), port, timeout=30) as s:
            s.starttls(context=ctx)
            s.login(env("SMTP_USER"), env("SMTP_PASSWORD"))
            s.send_message(msg)
    return True
