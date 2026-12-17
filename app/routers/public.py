"""Public service endpoints: health, activity, forecast, profile, topics, report."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy.orm import Session

from ..cache import profile_cache
from ..config import settings
from ..database import get_db
from ..models import BackgroundJob, utcnow
from ..schemas import (
    ActivityAccepted,
    ActivityEventIn,
    ForecastQueued,
    ForecastRequest,
    JobRead,
)
from ..security import AuthContext, ensure_user_scope, get_auth
from ..services.activity import accept_activity
from ..services.content import resolve_user
from ..services.errors import NotFoundError, TrendsError, ValidationError
from ..services.forecast import latest_profile, profile_is_stale
from ..services.jobs import enqueue_job
from ..services.orbita import orbita_source
from ..services.reporting import build_report_pdf, render_report_html
from ..services.setup import get_active_recipe, get_active_rule_base

router = APIRouter(prefix="/api/v1", tags=["trends"])


def _status_url(job_id: int | None) -> str | None:
    return f"/api/v1/jobs/{job_id}" if job_id is not None else None


@router.get("/health", summary="Контроль доступности сервиса")
def health(db: Session = Depends(get_db)) -> dict:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.version,
        "time": utcnow().isoformat() + "Z",
        "database": "ok",
        "worker_enabled": settings.worker_enabled,
        "orbita_source": {
            "available": orbita_source.available,
            "read_only": True,
            "path": str(orbita_source.path),
        },
    }


@router.post(
    "/activity",
    response_model=ActivityAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Передача события активности (просмотр/лайк)",
)
def post_activity(
    payload: ActivityEventIn,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    ensure_user_scope(auth, payload.user_id)
    try:
        event, duplicate, job_id = accept_activity(db, payload)
    except NotFoundError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    body = ActivityAccepted(
        event_id=event.id,
        duplicate=duplicate,
        job_id=job_id,
        status_url=_status_url(job_id),
    )
    return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=body.model_dump())


@router.post(
    "/forecast",
    response_model=ForecastQueued,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Запрос расчёта профиля интересов",
)
def request_forecast(
    payload: ForecastRequest,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    ensure_user_scope(auth, payload.user_id)
    try:
        resolve_user(db, payload.user_id)
        db.commit()
    except NotFoundError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    recipe = get_active_recipe(db)
    horizon = int(payload.horizon or recipe.horizon)
    if not 1 <= horizon <= 6:
        raise HTTPException(status_code=422, detail="Горизонт прогноза должен быть от 1 до 6 интервалов")
    job, _created = enqueue_job(db, "forecast", payload.user_id, {"horizon": horizon})
    body = ForecastQueued(
        job_id=job.id,
        user_id=payload.user_id,
        horizon=horizon,
        status_url=f"/api/v1/jobs/{job.id}",
    )
    return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=body.model_dump())


@router.get("/jobs/{job_id}", response_model=JobRead, summary="Статус фонового задания")
def get_job(
    job_id: int,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> JobRead:
    job = db.get(BackgroundJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    if job.user_id is not None:
        ensure_user_scope(auth, job.user_id)
    return JobRead.model_validate(job)


def _pending_response(job: BackgroundJob) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "status": "pending",
            "job_id": job.id,
            "status_url": f"/api/v1/jobs/{job.id}",
            "message": "Профиль рассчитывается в фоновом режиме; повторите запрос позже",
        },
    )


def _profile_needs_recalc(db: Session, profile, user_id: int) -> bool:
    if profile_is_stale(db, profile, user_id):
        return True
    recipe = get_active_recipe(db)
    rule_base = get_active_rule_base(db)
    if profile.model_id is not None and profile.model_id != recipe.id:
        return True
    if profile.rule_base_version is not None and rule_base and profile.rule_base_version != rule_base.version:
        return True
    return False


@router.get("/profile/{user_id}", summary="Портрет интересов пользователя")
def get_profile(
    user_id: int,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    ensure_user_scope(auth, user_id)
    try:
        resolve_user(db, user_id)
        db.commit()
    except NotFoundError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    profile = latest_profile(db, user_id)
    recipe = get_active_recipe(db)
    rule_base = get_active_rule_base(db)
    if profile is None or _profile_needs_recalc(db, profile, user_id):
        job, _created = enqueue_job(db, "forecast", user_id, {"horizon": recipe.horizon})
        return _pending_response(job)
    if profile.status == "insufficient_data":
        return profile.payload
    cached = profile_cache.get(user_id, recipe.id, rule_base.id if rule_base else None)
    if cached is not None and cached.get("run_id") == profile.run_id:
        return cached
    profile_cache.set(user_id, recipe.id, rule_base.id if rule_base else None, profile.payload)
    return profile.payload


@router.get("/topics/{user_id}", summary="Темы и веса для рекомендаций")
def get_topics(
    user_id: int,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    ensure_user_scope(auth, user_id)
    try:
        resolve_user(db, user_id)
        db.commit()
    except NotFoundError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    profile = latest_profile(db, user_id)
    recipe = get_active_recipe(db)
    if profile is None or _profile_needs_recalc(db, profile, user_id):
        job, _created = enqueue_job(db, "forecast", user_id, {"horizon": recipe.horizon})
        return _pending_response(job)
    if profile.status != "ready":
        return {
            "status": profile.status,
            "sufficient": False,
            "user_id": user_id,
            "reason": (profile.payload or {}).get("reason"),
            "topics": [],
            "recommendations": {"topics": [], "posts": []},
        }
    payload = profile.payload
    topics = [
        {
            "topic_id": t["topic_id"],
            "name": t["name"],
            "keywords": t.get("keywords", []),
            "weight": t["weight"],
            "stability": t["stability"],
            "trend_score": t["trend_score"],
            "confidence": t["confidence"],
            "direction": t["direction"],
            "projected_change_pct": t["projected_change_pct"],
        }
        for t in payload.get("topics", [])
    ]
    return {
        "status": "ready",
        "sufficient": True,
        "user_id": user_id,
        "run_id": payload.get("run_id"),
        "period": payload.get("period"),
        "topics": topics,
        "recommendations": payload.get("recommendations", {"topics": [], "posts": []}),
    }


@router.get("/profile/{user_id}/report", summary="Отчёт пользователя (PDF/HTML)")
def get_profile_report(
    user_id: int,
    format: str = Query(default="pdf", pattern="^(pdf|html)$"),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
):
    ensure_user_scope(auth, user_id)
    profile = latest_profile(db, user_id)
    if profile is None or profile.status != "ready":
        detail = "Профиль интересов ещё не рассчитан"
        if profile is not None and profile.status == "insufficient_data":
            detail = (profile.payload or {}).get("reason", "Недостаточно данных для профиля")
        raise HTTPException(status_code=409, detail=detail)
    payload = profile.payload
    if format == "html":
        return HTMLResponse(render_report_html(payload), headers={"Content-Disposition": f'inline; filename="orbita-trends-{user_id}.html"'})
    pdf = build_report_pdf(payload)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="orbita-trends-profile-{user_id}.pdf"'},
    )
