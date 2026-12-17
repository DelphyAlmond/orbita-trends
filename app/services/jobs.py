"""Persistent background job queue stored in the database (no external broker)."""

from __future__ import annotations

import logging
import threading
import time
import traceback

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..database import SessionLocal
from ..models import BackgroundJob, utcnow
from .corpus import build_corpus
from .journal import log_event

logger = logging.getLogger("orbita_trends.jobs")


def find_pending_job(db: Session, kind: str, user_id: int | None) -> BackgroundJob | None:
    stmt = select(BackgroundJob).where(
        BackgroundJob.kind == kind,
        BackgroundJob.status.in_(("queued", "running")),
    )
    if user_id is not None:
        stmt = stmt.where(BackgroundJob.user_id == user_id)
    return db.scalar(stmt.order_by(BackgroundJob.id.asc()).limit(1))


def enqueue_job(
    db: Session,
    kind: str,
    user_id: int | None,
    payload: dict | None = None,
    *,
    commit: bool = True,
) -> tuple[BackgroundJob, bool]:
    existing = find_pending_job(db, kind, user_id)
    if existing is not None:
        return existing, False
    job = BackgroundJob(kind=kind, user_id=user_id, status="queued", payload=payload or {})
    db.add(job)
    if commit:
        db.commit()
        db.refresh(job)
    else:
        db.flush()
    return job, True


def _claim_next(db: Session) -> BackgroundJob | None:
    stmt = (
        select(BackgroundJob)
        .where(BackgroundJob.status == "queued")
        .order_by(BackgroundJob.id.asc())
        .limit(1)
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = db.scalar(stmt)
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    job.started_at = utcnow()
    db.commit()
    db.refresh(job)
    return job


def _process_job(db: Session, job: BackgroundJob) -> None:
    job_id = job.id
    kind = job.kind
    user_id = job.user_id
    payload = dict(job.payload or {})
    try:
        if kind == "refresh_corpus":
            if user_id is None:
                raise ValueError("refresh_corpus требует user_id")
            corpus = build_corpus(db, user_id)
            result = {
                "corpus_id": corpus.id,
                "size": corpus.size,
                "period_from": corpus.period_from.isoformat(),
                "period_to": corpus.period_to.isoformat(),
                "cleaning_version": corpus.cleaning_version,
            }
        elif kind == "forecast":
            if user_id is None:
                raise ValueError("forecast требует user_id")
            from .forecast import run_forecast

            result = run_forecast(db, user_id, payload.get("horizon"))
        else:
            raise ValueError(f"Неизвестный тип задания: {kind}")
        current = db.get(BackgroundJob, job_id)
        current.status = "done"
        current.result = result
        current.error = None
        current.finished_at = utcnow()
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        tb = traceback.format_exc(limit=6)
        logger.exception("Job %s failed", job_id)
        current = db.get(BackgroundJob, job_id)
        if current is not None:
            current.status = "failed"
            current.error = f"{type(exc).__name__}: {exc}"
            current.finished_at = utcnow()
            log_event(
                db,
                "job_failed",
                f"Задание #{job_id} ({kind}) завершилось ошибкой: {exc}",
                level="error",
                user_id=user_id,
                details={"job_id": job_id, "kind": kind, "traceback": tb[-1200:]},
            )
            db.commit()


def recover_stale_jobs(db: Session) -> int:
    """Requeue jobs that were left in 'running' after a service restart."""
    result = db.execute(
        update(BackgroundJob)
        .where(BackgroundJob.status == "running")
        .values(status="queued", error="Перезапуск сервиса: задание возвращено в очередь")
    )
    db.commit()
    return int(result.rowcount or 0)


class JobWorker:
    def __init__(self):
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not settings.worker_enabled or (self._thread and self._thread.is_alive()):
            return
        with SessionLocal() as db:
            recovered = recover_stale_jobs(db)
            if recovered:
                logger.info("Recovered %s stale jobs", recovered)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="trends-job-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            worked = False
            try:
                with SessionLocal() as db:
                    job = _claim_next(db)
                    if job is not None:
                        worked = True
                        _process_job(db, job)
            except Exception:  # noqa: BLE001
                logger.exception("Worker loop error")
                time.sleep(min(2.0, settings.worker_poll_seconds * 2))
            if not worked:
                self._stop.wait(settings.worker_poll_seconds)


worker = JobWorker()
