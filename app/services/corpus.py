"""Personal corpus builder."""

from __future__ import annotations

import hashlib
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import ActivityEvent, Corpus, CorpusPost, utcnow
from .content import resolve_post
from .errors import NoActivityError
from .journal import log_event
from .text_prep import CLEANING_VERSION, preprocess_text


def corpus_fingerprint(events: list[ActivityEvent]) -> str:
    raw = "|".join(
        f"{e.id}:{e.user_id}:{e.post_id}:{e.kind}:{e.occurred_at.isoformat()}" for e in events
    ) + "|" + CLEANING_VERSION
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _latest_corpus(db: Session, user_id: int) -> Corpus | None:
    return db.scalar(
        select(Corpus).where(Corpus.user_id == user_id).order_by(Corpus.id.desc()).limit(1)
    )


def build_corpus(db: Session, user_id: int) -> Corpus:
    """Build (or reuse) the user's corpus for the last <= 365 days of activity."""
    all_events = list(
        db.scalars(
            select(ActivityEvent)
            .where(ActivityEvent.user_id == user_id)
            .order_by(ActivityEvent.occurred_at.asc(), ActivityEvent.id.asc())
        ).all()
    )
    if not all_events:
        raise NoActivityError("Для пользователя ещё нет событий активности")

    period_to = max(e.occurred_at for e in all_events)
    earliest = min(e.occurred_at for e in all_events)
    period_from = max(earliest, period_to - timedelta(days=settings.max_period_days))
    # The analysis period must cover at least one week.
    if period_to - period_from < timedelta(days=7):
        period_from = period_to - timedelta(days=7)

    events = [e for e in all_events if period_from <= e.occurred_at <= period_to]
    fingerprint = corpus_fingerprint(events)

    latest = _latest_corpus(db, user_id)
    if (
        latest is not None
        and latest.events_fingerprint == fingerprint
        and latest.cleaning_version == CLEANING_VERSION
        and abs((latest.period_from - period_from).total_seconds()) < 1
        and abs((latest.period_to - period_to).total_seconds()) < 1
    ):
        log_event(
            db,
            "corpus_reused",
            f"Корпус пользователя {user_id} не изменился, используется версия #{latest.id}",
            user_id=user_id,
            details={"corpus_id": latest.id, "size": latest.size},
        )
        db.commit()
        return latest

    post_ids: list[int] = []
    seen: set[int] = set()
    for event in events:
        if event.post_id not in seen:
            seen.add(event.post_id)
            post_ids.append(event.post_id)

    corpus = Corpus(
        user_id=user_id,
        period_from=period_from,
        period_to=period_to,
        size=0,
        cleaning_version=CLEANING_VERSION,
        events_fingerprint=fingerprint,
    )
    db.add(corpus)
    db.flush()

    saved = 0
    skipped: list[int] = []
    for post_id in post_ids:
        try:
            post = resolve_post(db, post_id)
        except Exception as exc:  # noqa: BLE001
            skipped.append(post_id)
            log_event(
                db,
                "post_skipped",
                f"Публикация {post_id} пропущена: {exc}",
                level="warning",
                user_id=user_id,
            )
            continue
        clean_text, lemmas = preprocess_text(post.body_md or "")
        if not lemmas:
            skipped.append(post_id)
            continue
        db.add(
            CorpusPost(
                corpus_id=corpus.id,
                post_id=post.id,
                clean_text=clean_text,
                lemmas=lemmas,
            )
        )
        saved += 1

    corpus.size = saved
    log_event(
        db,
        "corpus_built",
        f"Корпус пользователя {user_id}: {saved} публикаций за период "
        f"{period_from.date().isoformat()}–{period_to.date().isoformat()}",
        user_id=user_id,
        details={
            "corpus_id": corpus.id,
            "size": saved,
            "skipped": len(skipped),
            "cleaning_version": CLEANING_VERSION,
            "fingerprint": fingerprint[:16],
        },
    )
    db.commit()
    db.refresh(corpus)
    return corpus


def latest_corpus_for_period(db: Session, user_id: int) -> Corpus | None:
    return _latest_corpus(db, user_id)


def clean_post_for_user(raw: str) -> tuple[str, list[str]]:
    """Convenience wrapper used by demo/import tools."""
    return preprocess_text(raw)


__all__ = [
    "CLEANING_VERSION",
    "build_corpus",
    "latest_corpus_for_period",
    "corpus_fingerprint",
    "clean_post_for_user",
    "utcnow",
]
