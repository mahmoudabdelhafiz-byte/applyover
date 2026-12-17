"""Command-line tasks (cron on the VPS or cPanel).

    python cli.py check              # test the server setup (run once after uploading)
    python cli.py stats [email]      # job pool, matches and recent runs (add an email for one user's top matches)
    python cli.py build-extension    # zip the extension for the Chrome Web Store and the dashboard download
    python cli.py search             # fetch the shared job pool for all active users   (daily)
    python cli.py match              # create per-user matches from new pool jobs        (after search)
    python cli.py score              # score new matches: as a half-price Gemini batch when possible   (nightly)
    python cli.py collect            # pick up finished batch AI scores                                (every 15-30 min)
    python cli.py email              # send approved email applications                  (every 30 min)
    python cli.py all                # search + match + score + email
    python cli.py user <id>          # 'Find jobs now' for one user
    python cli.py create-admin <email>   # create or promote an admin (asks for a password)
    python cli.py gen-keys           # print fresh SECRET_KEY / ENCRYPTION_KEY values for .env
    python cli.py backup             # safe copy of the database to data/backups/ (keeps one per weekday)
"""
from __future__ import annotations

import getpass
import json
import logging
import sys
from pathlib import Path

from app import db, pipeline
from app.settings import DATA_DIR, ROOT

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                    handlers=[logging.FileHandler(DATA_DIR / "cron.log"), logging.StreamHandler()])


def _lock(name: str):
    """One copy of each task at a time (fcntl on Linux; skipped on Windows dev machines)."""
    f = open(DATA_DIR / f".{name}.lock", "w")
    try:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError:
        pass
    except OSError:
        print(f"{name} already running")
        sys.exit(0)
    return f


def send_emails() -> dict:
    from app.apply.engine import apply_email
    from app.apply.filler import Applicant
    sent = 0
    for uid in db.users_with_status("approved", "email"):
        prof = db.get_profile(uid)
        if not prof["cv_path"] or not Path(prof["cv_path"]).exists():
            continue
        from app.plans import limits_for
        while db.applied_today(uid) < limits_for(db.get_user(uid))["applications_per_day"]:
            m = db.claim_next(uid, only_types={"email"})
            if not m:
                break
            from app.cvstore import decrypted_cv_tempfile
            with decrypted_cv_tempfile(prof) as cv_file:
                a = Applicant(prof["data"], prof["cv_text"], cv_file, m.get("cover_letter") or "", m)
                try:
                    status, note = apply_email(m, a)
                except Exception as e:  # noqa: BLE001
                    status, note = "failed", str(e)[:300]
            db.update_match(m["id"], status=status, error=note or None,
                            **({"applied_at": db.now()} if status == "applied" else {}))
            sent += status == "applied"
    return {"emails_sent": sent}


def create_admin(email: str) -> None:
    from app.security import hash_password
    u = db.get_user_by_email(email)
    if u:
        db.update_user(u["id"], role="admin", verified=1)
        print(f"{email} is now an admin")
        return
    pw = getpass.getpass("Password for the new admin: ")
    if len(pw) < 10:
        sys.exit("Use at least 10 characters")
    db.create_user(email, hash_password(pw), role="admin", verified=True)
    print(f"Admin {email} created")


def main(argv: list[str]) -> None:
    cmd = argv[1] if len(argv) > 1 else "all"
    db.init_db()
    if cmd == "stats":
        # quick health view of the job pool and matching (optionally for one user: python cli.py stats you@x.com)
        def rows(sql, *a):
            with db.tx() as c:
                return [tuple(r) for r in c.execute(sql, a).fetchall()]
        print("Jobs by source (total / added last 7 days):")
        for src, n, recent in rows("""SELECT source, COUNT(*), SUM(replace(substr(created_at,1,19),'T',' ') >= datetime('now','-7 days'))
                                       FROM jobs GROUP BY source ORDER BY 2 DESC"""):
            print(f"  {src:<12} {n:>6}  {recent or 0:>6}")
        uid = None
        if len(sys.argv) > 2:
            u = db.get_user_by_email(sys.argv[2])
            if not u:
                print(f"No user {sys.argv[2]}")
                return
            uid = u["id"]
        where, args = ("WHERE user_id=?", (uid,)) if uid else ("", ())
        print("\nMatches by status" + (f" for {sys.argv[2]}" if uid else " (all users)") + ":")
        for st, n in rows(f"SELECT status, COUNT(*) FROM matches {where} GROUP BY status ORDER BY 2 DESC", *args):
            print(f"  {st:<12} {n:>6}")
        if uid:
            print("\nTop scored jobs for this user:")
            for t, co, sc, st in rows("""SELECT j.title, j.company, m.score, m.status FROM matches m JOIN jobs j ON j.id=m.job_id
                                         WHERE m.user_id=? ORDER BY m.score DESC LIMIT 10""", uid):
                print(f"  {sc or 0:>5.0f}  {st:<10} {(t or '')[:50]} | {(co or '')[:30]}")
        print("\nLast runs:")
        for kind, st, at, summ in rows("SELECT kind, status, started_at, substr(summary,1,160) FROM runs ORDER BY id DESC LIMIT 8"):
            print(f"  {(at or '')[:16]}  {kind:<8} {st or '':<8} {summ or ''}")
        print(f"\nAI calls today: {db.ai_calls_global_today()}")
        return
    if cmd == "build-extension":
        import json as _j
        import zipfile
        src = ROOT / "extension"
        ver = _j.loads((src / "manifest.json").read_text())["version"]
        outs = [ROOT / "app" / "static" / "applyover-extension.zip", ROOT / "deploy" / "chrome-web-store" / f"applyover-extension-{ver}.zip"]
        for out in outs:
            out.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                for f in sorted(src.rglob("*")):
                    if f.is_file() and not f.name.startswith("."):
                        z.write(f, f.relative_to(src).as_posix())  # manifest.json at the zip root, as the store requires
            print(f"built {out.relative_to(ROOT)}")
        return
    if cmd == "check":
        from app import check
        sys.exit(check.run())
    if cmd == "gen-keys":
        import secrets

        from cryptography.fernet import Fernet
        print(f"SECRET_KEY={secrets.token_urlsafe(48)}\nENCRYPTION_KEY={Fernet.generate_key().decode()}")
        return
    if cmd == "backup":
        import sqlite3
        from datetime import date
        bdir = DATA_DIR / "backups"
        bdir.mkdir(exist_ok=True)
        dest = bdir / f"applyover-{date.today():%a}.db"
        src, dst = sqlite3.connect(db.settings.DB_PATH), sqlite3.connect(dest)
        src.backup(dst)
        dst.close()
        src.close()
        print(f"backup -> {dest}  (CVs in data/cv are encrypted: keep ENCRYPTION_KEY backed up separately)")
        return
    if cmd == "create-admin" and len(argv) > 2:
        create_admin(argv[2])
        return
    if cmd == "user" and len(argv) > 2:
        uid = int(argv[2])
        run = db.start_run("refresh", uid)
        try:
            out = pipeline.refresh_user(uid)
            db.finish_run(run, "done", out)
        except Exception as e:  # noqa: BLE001
            db.finish_run(run, "error", str(e))
            raise
        print(json.dumps(out))
        return
    if cmd not in ("search", "match", "score", "collect", "email", "all"):
        sys.exit(__doc__)
    _l = _lock(cmd)  # noqa: F841
    db.release_stuck()
    out = {}
    if cmd in ("search", "all"):
        out["search"] = pipeline.run_search()
    if cmd in ("search", "match", "all"):
        out["match"] = pipeline.match_all()
    if cmd in ("score", "all"):
        from app import batch
        out["score"] = batch.submit_scoring()  # falls back to instant scoring when batching isn't available
    if cmd in ("collect", "all"):
        from app import batch
        out["collect"] = batch.collect()
    if cmd in ("email", "all"):
        out["email"] = send_emails()
    print(json.dumps(out, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main(sys.argv)
