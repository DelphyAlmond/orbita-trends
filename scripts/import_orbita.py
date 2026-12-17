"""Import Orbita users/posts (read-only) and optionally its likes/bookmarks/comments.

Usage:
    .venv/Scripts/python scripts/import_orbita.py --orbita-db ../orbita_course_work/backend/orbita.db
    .venv/Scripts/python scripts/import_orbita.py --with-activity

The source SQLite database is opened with URI mode=ro; the script never writes
to the blog database. Target database is selected by DATABASE_URL.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import settings  # noqa: E402
from app.database import SessionLocal, init_db  # noqa: E402
from app.models import ActivityEvent, Post, User, utcnow  # noqa: E402
from app.services.activity import event_uid  # noqa: E402
from app.services.content import import_orbita_reference  # noqa: E402
from app.services.orbita import OrbitaSource, _parse_dt  # noqa: E402
from app.services.setup import seed_defaults  # noqa: E402


def _read_activity_from_orbita(path: Path) -> list[tuple[int, int, str, datetime]]:
    uri = f"{path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    items: list[tuple[int, int, str, datetime]] = []
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "likes" in tables:
            for row in conn.execute("SELECT user_id, post_id, created_at FROM likes"):
                when = _parse_dt(row["created_at"]) or utcnow()
                items.append((int(row["user_id"]), int(row["post_id"]), "like", when))
        if "bookmarks" in tables:
            for row in conn.execute("SELECT user_id, post_id, created_at FROM bookmarks"):
                when = _parse_dt(row["created_at"]) or utcnow()
                items.append((int(row["user_id"]), int(row["post_id"]), "view", when))
        if "comments" in tables:
            for row in conn.execute("SELECT user_id, post_id, created_at FROM comments"):
                when = _parse_dt(row["created_at"]) or utcnow()
                items.append((int(row["user_id"]), int(row["post_id"]), "view", when))
    finally:
        conn.close()
    return items


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orbita-db", default=settings.orbita_db_path)
    parser.add_argument("--with-activity", action="store_true", help="перенести лайки/закладки/комментарии")
    args = parser.parse_args()
    path = Path(args.orbita_db).expanduser().resolve()
    print(f"source: {path}")
    print(f"target: {settings.database_url}")
    init_db()
    with SessionLocal() as db:
        seed_defaults(db)
        result = import_orbita_reference(db, OrbitaSource(str(path)))
        print("reference import:", result)
        if args.with_activity:
            added = 0
            skipped = 0
            seen: set[str] = set()
            for user_id, post_id, kind, when in _read_activity_from_orbita(path):
                if db.get(User, user_id) is None or db.get(Post, post_id) is None:
                    skipped += 1
                    continue
                uid = event_uid(user_id, post_id, kind, when)
                if uid in seen or db.query(ActivityEvent).filter(ActivityEvent.event_uid == uid).first():
                    skipped += 1
                    continue
                seen.add(uid)
                db.add(
                    ActivityEvent(
                        user_id=user_id,
                        post_id=post_id,
                        kind=kind,
                        occurred_at=when,
                        event_uid=uid,
                        created_at=utcnow(),
                    )
                )
                added += 1
            db.commit()
            print(f"activity: added={added}, skipped={skipped}")


if __name__ == "__main__":
    main()
