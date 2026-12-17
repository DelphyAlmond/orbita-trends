"""Read-only connector to the Orbita blog SQLite database."""

from __future__ import annotations

import html
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..config import settings


@dataclass
class OrbitaPost:
    id: int
    author_id: int | None
    title: str
    body_md: str
    category: str | None
    status: str
    published_at: datetime | None


@dataclass
class OrbitaUser:
    id: int
    login: str
    role: str


def html_to_text(value: str) -> str:
    value = value or ""
    value = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", value, flags=re.IGNORECASE | re.DOTALL)
    value = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", value, flags=re.IGNORECASE)
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value)
    return re.sub(r"[ \t]+", " ", value).strip()


def _parse_dt(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


class OrbitaSource:
    """Reads users/posts from the blog database using SQLite URI mode=ro.

    The connector never executes INSERT/UPDATE/DELETE against the blog file.
    """

    def __init__(self, path: str | None = None):
        self.path = Path(path or settings.orbita_db_path).expanduser()

    @property
    def available(self) -> bool:
        return bool(str(self.path)) and self.path.exists() and self.path.is_file()

    def _connect(self) -> sqlite3.Connection:
        uri = f"{self.path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn

    def fetch_user(self, user_id: int) -> OrbitaUser | None:
        if not self.available:
            return None
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT id, username, role FROM users WHERE id = ?", (user_id,)).fetchone()
        except sqlite3.Error:
            return None
        if not row:
            return None
        return OrbitaUser(id=int(row["id"]), login=row["username"] or "", role=row["role"] or "reader")

    def list_users(self) -> list[OrbitaUser]:
        if not self.available:
            return []
        try:
            with self._connect() as conn:
                rows = conn.execute("SELECT id, username, role FROM users ORDER BY id").fetchall()
        except sqlite3.Error:
            return []
        return [OrbitaUser(int(r["id"]), r["username"] or "", r["role"] or "reader") for r in rows]

    def fetch_post(self, post_id: int) -> OrbitaPost | None:
        if not self.available:
            return None
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        except sqlite3.Error:
            return None
        if not row:
            return None
        keys = set(row.keys())
        text = ""
        if "content_text" in keys and row["content_text"]:
            text = row["content_text"]
        elif "content_html" in keys and row["content_html"]:
            text = html_to_text(row["content_html"])
        elif "content" in keys and row["content"]:
            text = row["content"]
        published = _parse_dt(row["published_at"]) if "published_at" in keys else None
        if published is None and "created_at" in keys:
            published = _parse_dt(row["created_at"])
        return OrbitaPost(
            id=int(row["id"]),
            author_id=int(row["author_id"]) if "author_id" in keys and row["author_id"] is not None else None,
            title=(row["title"] if "title" in keys else "") or "",
            body_md=text or "",
            category=(row["category"] if "category" in keys else None),
            status=(row["status"] if "status" in keys else "published") or "published",
            published_at=published,
        )

    def list_posts(self) -> list[OrbitaPost]:
        if not self.available:
            return []
        try:
            with self._connect() as conn:
                rows = conn.execute("SELECT id FROM posts ORDER BY id").fetchall()
        except sqlite3.Error:
            return []
        result: list[OrbitaPost] = []
        for row in rows:
            post = self.fetch_post(int(row["id"]))
            if post:
                result.append(post)
        return result


orbita_source = OrbitaSource()
