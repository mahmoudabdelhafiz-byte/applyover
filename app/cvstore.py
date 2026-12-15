"""CV files are stored encrypted on disk (data/cv/u<id>.<ext>.enc)."""
from __future__ import annotations

import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .security import decrypt_bytes, encrypt_bytes, new_token
from .settings import DATA_DIR

ALLOWED = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
           ".txt": "text/plain"}
MAX_BYTES = 5 * 1024 * 1024


def store_cv(user_id: int, raw: bytes, ext: str) -> str:
    for old in (DATA_DIR / "cv").glob(f"u{user_id}_*"):
        old.unlink(missing_ok=True)
    path = DATA_DIR / "cv" / f"u{user_id}_{new_token(8)}{ext}.enc"
    path.write_bytes(encrypt_bytes(raw))
    return str(path)


def read_cv(profile: dict) -> bytes:
    return decrypt_bytes(Path(profile["cv_path"]).read_bytes())


def cv_ext(profile: dict) -> str:
    return Path(profile["cv_path"]).suffixes[-2] if profile.get("cv_path") else ".pdf"


@contextmanager
def decrypted_cv_tempfile(profile: dict):
    """Short-lived plaintext copy (e.g. to attach to an email) in a private temp dir; always removed afterwards."""
    d = tempfile.mkdtemp(prefix="cv_")
    name = re.sub(r"[^\w .-]", "", profile.get("cv_name") or "") or f"CV{cv_ext(profile)}"
    path = Path(d) / name
    try:
        path.write_bytes(read_cv(profile))
        yield str(path)
    finally:
        shutil.rmtree(d, ignore_errors=True)
