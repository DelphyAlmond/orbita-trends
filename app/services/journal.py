"""Event journal helper."""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import EventLog


def log_event(
    db: Session,
    event: str,
    message: str,
    *,
    level: str = "info",
    user_id: int | None = None,
    details: dict | None = None,
) -> EventLog:
    entry = EventLog(level=level, event=event, user_id=user_id, message=message, details=details)
    db.add(entry)
    return entry
