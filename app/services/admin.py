"""Administration service: recipe, variables/terms, rule bases, journal."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..cache import profile_cache
from ..models import (
    ConfigVersion,
    EventLog,
    FactorModel,
    LingVar,
    Rule,
    RuleBase,
    Term,
)
from ..schemas import RuleBaseCreate, VariablesUpdate
from .errors import NotFoundError, ValidationError
from .fuzzy_engine import validate_rules, variables_from_db
from .journal import log_event
from .setup import snapshot_variables

REQUIRED_VARIABLES = {"growth", "stability", "activity", "trend_power"}


def recipe_dict(recipe: FactorModel) -> dict:
    return {
        "id": recipe.id,
        "method": recipe.method,
        "n_factors": recipe.n_factors,
        "rotation": recipe.rotation,
        "diversity": recipe.diversity,
        "horizon": recipe.horizon,
        "interval_step": recipe.interval_step,
        "is_active": recipe.is_active,
        "created_at": recipe.created_at,
    }


def update_recipe(db: Session, payload) -> FactorModel:
    db.execute(
        FactorModel.__table__.update().where(FactorModel.is_active.is_(True)).values(is_active=False)
    )
    recipe = FactorModel(
        method=payload.method,
        n_factors=payload.n_factors,
        rotation=payload.rotation,
        diversity=payload.diversity,
        horizon=payload.horizon,
        interval_step=payload.interval_step,
        is_active=True,
    )
    db.add(recipe)
    db.flush()
    log_event(
        db,
        "settings_changed",
        f"Обновлён рецепт расчёта: метод={recipe.method}, факторов={recipe.n_factors}, "
        f"вращение={recipe.rotation}, диверсификация={recipe.diversity}, горизонт={recipe.horizon}, "
        f"шаг={recipe.interval_step}",
        details={
            "id": recipe.id,
            "method": recipe.method,
            "n_factors": recipe.n_factors,
            "rotation": recipe.rotation,
            "diversity": recipe.diversity,
            "horizon": recipe.horizon,
            "interval_step": recipe.interval_step,
            "is_active": recipe.is_active,
        },
    )
    profile_cache.invalidate_all()
    db.commit()
    db.refresh(recipe)
    return recipe


def recipe_history(db: Session) -> list[FactorModel]:
    return list(db.scalars(select(FactorModel).order_by(FactorModel.id.desc())).all())


def _apply_variables(db: Session, variables: list[dict]) -> None:
    existing = {
        v.code: v
        for v in db.scalars(select(LingVar).options(selectinload(LingVar.terms))).all()
    }
    for item in variables:
        code = item["code"]
        var = existing.get(code)
        if var is None:
            var = LingVar(code=code)
            db.add(var)
            db.flush()
        var.name = item["name"]
        var.range_min = float(item["range_min"])
        var.range_max = float(item["range_max"])
        var.is_output = bool(item.get("is_output", False))
        # Remove old terms first to avoid unique constraint collisions.
        for term in list(var.terms):
            db.delete(term)
        db.flush()
        var.terms.clear()
        for term_data in item["terms"]:
            var.terms.append(
                Term(
                    name=str(term_data["name"]).strip(),
                    mf_type=term_data["mf_type"],
                    params=[float(p) for p in term_data["params"]],
                )
            )
        db.flush()


def update_variables(db: Session, payload: VariablesUpdate) -> dict:
    data = payload.model_dump()
    codes = {v["code"] for v in data["variables"]}
    missing = REQUIRED_VARIABLES - codes
    if missing:
        raise ValidationError(
            "Нельзя удалить обязательные лингвистические переменные: " + ", ".join(sorted(missing))
        )
    outputs = [v["code"] for v in data["variables"] if v.get("is_output")]
    if outputs != ["trend_power"]:
        raise ValidationError(
            "Выходной лингвистической переменной должна оставаться только trend_power"
        )
    _apply_variables(db, data["variables"])
    snapshot = snapshot_variables(db, note="Редактирование лингвистических переменных и термов")
    log_event(
        db,
        "variables_changed",
        f"Обновлены лингвистические переменные и термы (версия {snapshot.version})",
        details={"version": snapshot.version, "codes": sorted(codes)},
    )
    profile_cache.invalidate_all()
    db.commit()
    return {"version": snapshot.version, "variables": variables_from_db(db)}


def variables_history(db: Session) -> list[ConfigVersion]:
    return list(
        db.scalars(
            select(ConfigVersion)
            .where(ConfigVersion.kind == "variables")
            .order_by(ConfigVersion.id.desc())
        ).all()
    )


def rollback_variables(db: Session, version_id: int) -> dict:
    version = db.get(ConfigVersion, version_id)
    if version is None or version.kind != "variables":
        raise NotFoundError(f"Версия настроек variables #{version_id} не найдена")
    raw_variables = (version.payload or {}).get("variables", [])
    if not raw_variables:
        raise ValidationError("Снимок настроек не содержит переменных")
    try:
        parsed = VariablesUpdate.model_validate({"variables": raw_variables})
    except Exception as exc:  # noqa: BLE001
        raise ValidationError(f"Некорректный снимок настроек: {exc}") from exc
    _apply_variables(db, parsed.model_dump()["variables"])
    snapshot = snapshot_variables(db, note=f"Откат к версии variables v{version.version} (id={version.id})")
    log_event(
        db,
        "settings_rollback",
        f"Выполнен откат лингвистических переменных к версии v{version.version} (id={version.id})",
        details={"source_version_id": version.id, "new_version": snapshot.version},
    )
    profile_cache.invalidate_all()
    db.commit()
    return {"version": snapshot.version, "rolled_back_to": version.version, "variables": variables_from_db(db)}


def _rule_base_dict(base: RuleBase) -> dict:
    return {
        "id": base.id,
        "name": base.name,
        "version": base.version,
        "is_active": base.is_active,
        "created_at": base.created_at,
        "rules": [
            {
                "id": r.id,
                "antecedent": r.antecedent,
                "consequent": r.consequent,
                "weight": r.weight,
            }
            for r in base.rules
        ],
    }


def list_rule_bases(db: Session) -> list[RuleBase]:
    return list(
        db.scalars(
            select(RuleBase)
            .options(selectinload(RuleBase.rules))
            .order_by(RuleBase.version.desc(), RuleBase.id.desc())
        ).all()
    )


def create_rule_base(db: Session, payload: RuleBaseCreate) -> RuleBase:
    variables = variables_from_db(db)
    rules_payload = [r.model_dump() for r in payload.rules]
    validate_rules(rules_payload, variables)
    latest = db.scalar(select(RuleBase).order_by(RuleBase.version.desc()).limit(1))
    version = (latest.version + 1) if latest else 1
    if payload.activate:
        db.execute(RuleBase.__table__.update().values(is_active=False))
    base = RuleBase(name=payload.name, version=version, is_active=payload.activate)
    base.rules = [
        Rule(antecedent=r["antecedent"], consequent=r["consequent"], weight=r["weight"])
        for r in rules_payload
    ]
    db.add(base)
    db.flush()
    log_event(
        db,
        "rules_changed",
        f"Создана база правил v{version} ({len(rules_payload)} правил)"
        + (" и сделана активной" if payload.activate else ""),
        details={"rule_base_id": base.id, "version": version, "is_active": base.is_active},
    )
    profile_cache.invalidate_all()
    db.commit()
    db.refresh(base)
    return base


def activate_rule_base(db: Session, base_id: int) -> RuleBase:
    base = db.scalar(
        select(RuleBase).options(selectinload(RuleBase.rules)).where(RuleBase.id == base_id)
    )
    if base is None:
        raise NotFoundError(f"База правил #{base_id} не найдена")
    previous = db.scalar(select(RuleBase).where(RuleBase.is_active.is_(True)).limit(1))
    db.execute(RuleBase.__table__.update().values(is_active=False))
    base.is_active = True
    action = "rollback" if previous and base.version < previous.version else "activate"
    log_event(
        db,
        "rule_base_rollback" if action == "rollback" else "rule_base_activated",
        f"Активна база правил v{base.version} (id={base.id})",
        details={
            "rule_base_id": base.id,
            "version": base.version,
            "previous_version": previous.version if previous else None,
        },
    )
    profile_cache.invalidate_all()
    db.commit()
    db.refresh(base)
    return base


def rule_base_dict(base: RuleBase) -> dict:
    return _rule_base_dict(base)


def list_logs(db: Session, limit: int = 100, level: str | None = None) -> list[EventLog]:
    stmt = select(EventLog).order_by(EventLog.id.desc()).limit(max(1, min(limit, 500)))
    if level:
        stmt = stmt.where(EventLog.level == level)
    return list(db.scalars(stmt).all())
