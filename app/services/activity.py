"""Activity intake: validation, idempotency, persistence and enqueueing."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..cache import profile_cache
from ..models import ActivityEvent, utcnow
from ..schemas import ActivityEventIn
from .content import resolve_post, resolve_user
from .errors import ValidationError
from .journal import log_event
from .jobs import enqueue_job


def _normalize_time(value: datetime | None) -> datetime:
    if value is None:
        return utcnow()
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    if value > utcnow() + timedelta(minutes=5):
        raise ValidationError("Метка времени события не может быть в будущем")
    return value


def event_uid(user_id: int, post_id: int, kind: str, occurred_at: datetime) -> str:
    raw = f"{user_id}|{post_id}|{kind}|{occurred_at.isoformat()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def accept_activity(db: Session, payload: ActivityEventIn) -> tuple[ActivityEvent, bool, int | None]:
    """Validate and store one activity event.

    Returns (event, duplicate, job_id).  A duplicate event does not create a new
    row and does not enqueue a new corpus refresh.
    """
    user = resolve_user(db, payload.user_id)
    post = resolve_post(db, payload.post_id)
    occurred_at = _normalize_time(payload.occurred_at)
    kind = "view" if payload.type in ("view", "read") else "like"
    uid = event_uid(user.id, post.id, kind, occurred_at)

    existing = db.scalar(select(ActivityEvent).where(ActivityEvent.event_uid == uid))
    if existing is not None:
        # Report an existing pending job id, if any.
        from ..models import BackgroundJob

        job_row = db.scalar(
            select(BackgroundJob)
            .where(
                BackgroundJob.kind == "refresh_corpus",
                BackgroundJob.user_id == user.id,
                BackgroundJob.status.in_(("queued", "running")),
            )
            .order_by(BackgroundJob.id.asc())
            .limit(1)
        )
        job_id = job_row.id if job_row else None
        log_event(
            db,
            "activity_duplicate",
            f"Повторное событие {kind} пользователя {user.id} по публикации {post.id} проигнорировано",
            user_id=user.id,
            details={"event_id": existing.id, "kind": kind, "post_id": post.id},
        )
        db.commit()
        return existing, True, job_id

    event = ActivityEvent(
        user_id=user.id,
        post_id=post.id,
        kind=kind,
        occurred_at=occurred_at,
        event_uid=uid,
    )
    db.add(event)
    db.flush()
    log_event(
        db,
        "activity_accepted",
        f"Событие {kind} пользователя {user.id} по публикации {post.id}",
        user_id=user.id,
        details={"event_id": event.id, "post_id": post.id, "kind": kind},
    )
    profile_cache.invalidate_user(user.id)
    job, _created = enqueue_job(db, "refresh_corpus", user.id, {}, commit=False)
    # Enqueueing commits the event, the log entry and the job together.
    db.commit()
    db.refresh(event)
    db.refresh(job)
    return event, False, job.id
