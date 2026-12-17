"""Administrator endpoints: recipe, variables/terms, rule bases, logs, CSV."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import BackgroundJob, ConfigVersion, EventLog, Forecast, InterestProfile
from ..schemas import (
    ConfigVersionRead,
    LogRead,
    RecipeRead,
    RecipeUpdate,
    RuleBaseCreate,
    RuleBaseRead,
    VariablesRead,
    VariablesUpdate,
)
from ..security import AuthContext, require_admin
from ..services import admin as admin_service
from ..services.errors import NotFoundError, ValidationError
from ..services.fuzzy_engine import variables_from_db
from ..services.setup import get_active_recipe

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/settings/recipe", response_model=RecipeRead, summary="Текущий рецепт расчёта")
def get_recipe(db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    return RecipeRead.model_validate(admin_service.recipe_dict(get_active_recipe(db)))


@router.put("/settings/recipe", response_model=RecipeRead, summary="Изменение рецепта расчёта")
def put_recipe(payload: RecipeUpdate, db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    recipe = admin_service.update_recipe(db, payload)
    return RecipeRead.model_validate(admin_service.recipe_dict(recipe))


@router.get("/settings/recipe/history", response_model=list[RecipeRead], summary="История рецептов")
def recipe_history(db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    return [RecipeRead.model_validate(admin_service.recipe_dict(r)) for r in admin_service.recipe_history(db)]


@router.get("/settings/variables", response_model=VariablesRead, summary="Лингвистические переменные и термы")
def get_variables(db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    latest = db.scalar(
        select(ConfigVersion).where(ConfigVersion.kind == "variables").order_by(ConfigVersion.version.desc()).limit(1)
    )
    return VariablesRead(version=latest.version if latest else None, variables=variables_from_db(db))


@router.put("/settings/variables", response_model=VariablesRead, summary="Редактирование переменных и термов")
def put_variables(payload: VariablesUpdate, db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    try:
        result = admin_service.update_variables(db, payload)
    except ValidationError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return VariablesRead(**result)


@router.get(
    "/settings/variables/history",
    response_model=list[ConfigVersionRead],
    summary="Версии настроек переменных",
)
def variables_history(db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    return [ConfigVersionRead.model_validate(v) for v in admin_service.variables_history(db)]


@router.post(
    "/settings/variables/rollback/{version_id}",
    response_model=VariablesRead,
    summary="Откат переменных и термов к предыдущей версии",
)
def rollback_variables(version_id: int, db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    try:
        result = admin_service.rollback_variables(db, version_id)
    except (NotFoundError, ValidationError) as exc:
        db.rollback()
        raise HTTPException(status_code=404 if isinstance(exc, NotFoundError) else 422, detail=str(exc)) from exc
    return VariablesRead(**result)


@router.get("/rule-bases", response_model=list[RuleBaseRead], summary="Базы продукционных правил")
def list_rule_bases(db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    return [RuleBaseRead(**admin_service.rule_base_dict(b)) for b in admin_service.list_rule_bases(db)]


@router.post(
    "/rule-bases",
    response_model=RuleBaseRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создание новой версии базы правил",
)
def create_rule_base(
    payload: RuleBaseCreate,
    db: Session = Depends(get_db),
    _: AuthContext = Depends(require_admin),
):
    try:
        base = admin_service.create_rule_base(db, payload)
    except ValidationError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return RuleBaseRead(**admin_service.rule_base_dict(base))


def _activate(base_id: int, db: Session):
    try:
        base = admin_service.activate_rule_base(db, base_id)
    except NotFoundError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return RuleBaseRead(**admin_service.rule_base_dict(base))


@router.post("/rule-bases/{base_id}/activate", response_model=RuleBaseRead, summary="Сделать версию правил активной")
def activate_rule_base(base_id: int, db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    return _activate(base_id, db)


@router.post("/rule-bases/{base_id}/rollback", response_model=RuleBaseRead, summary="Откат к предыдущей версии правил")
def rollback_rule_base(base_id: int, db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    return _activate(base_id, db)


@router.get("/logs", response_model=list[LogRead], summary="Журнал событий")
def get_logs(
    limit: int = Query(default=100, ge=1, le=500),
    level: str | None = Query(default=None, pattern="^(info|warning|error)$"),
    db: Session = Depends(get_db),
    _: AuthContext = Depends(require_admin),
):
    return [LogRead.model_validate(item) for item in admin_service.list_logs(db, limit=limit, level=level)]


@router.get("/export/logs.csv", summary="Служебная выгрузка журнала в CSV")
def export_logs_csv(
    limit: int = Query(default=500, ge=1, le=5000),
    db: Session = Depends(get_db),
    _: AuthContext = Depends(require_admin),
) -> Response:
    rows = list(db.scalars(select(EventLog).order_by(EventLog.id.desc()).limit(limit)).all())
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(["id", "created_at", "level", "event", "user_id", "message"])
    for row in rows:
        writer.writerow([row.id, row.created_at.isoformat(), row.level, row.event, row.user_id or "", row.message])
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="orbita-trends-logs.csv"'},
    )


@router.get("/metrics", summary="Служебные метрики расчётов")
def get_metrics(db: Session = Depends(get_db), _: AuthContext = Depends(require_admin)):
    profiles = db.scalars(select(InterestProfile).order_by(InterestProfile.id.desc())).all()
    ready = [p for p in profiles if p.status == "ready"]
    forecasts = db.scalar(select(func.count(Forecast.id))) or 0
    jobs_queued = db.scalar(select(func.count(BackgroundJob.id)).where(BackgroundJob.status == "queued")) or 0
    jobs_failed = db.scalar(select(func.count(BackgroundJob.id)).where(BackgroundJob.status == "failed")) or 0
    latest = ready[0] if ready else None
    return {
        "profiles_total": len(profiles),
        "profiles_ready": len(ready),
        "profiles_insufficient": sum(1 for p in profiles if p.status == "insufficient_data"),
        "forecasts_total": int(forecasts),
        "jobs_queued": int(jobs_queued),
        "jobs_failed": int(jobs_failed),
        "latest_ready_profile": {
            "id": latest.id,
            "user_id": latest.user_id,
            "run_id": latest.run_id,
            "stability": latest.stability,
            "corpus_size": (latest.payload or {}).get("metrics", {}).get("corpus_size"),
            "topics_count": (latest.payload or {}).get("metrics", {}).get("topics_count"),
            "explained_variance": (latest.payload or {}).get("metrics", {}).get("explained_variance"),
            "created_at": latest.created_at.isoformat(),
        }
        if latest
        else None,
    }
