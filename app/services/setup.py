"""Default settings seeding and snapshot helpers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..defaults import DEFAULT_RULES, DEFAULT_VARIABLES
from ..models import ConfigVersion, FactorModel, LingVar, Rule, RuleBase, Term


def variables_payload(variables: list[dict]) -> dict:
    return {
        "variables": [
            {
                "code": v["code"],
                "name": v["name"],
                "range_min": v["range_min"],
                "range_max": v["range_max"],
                "is_output": v["is_output"],
                "terms": [
                    {"name": t["name"], "mf_type": t["mf_type"], "params": list(t["params"])}
                    for t in v["terms"]
                ],
            }
            for v in variables
        ]
    }


def snapshot_variables(db: Session, note: str = "") -> ConfigVersion:
    from .fuzzy_engine import variables_from_db

    vars_db = variables_from_db(db)
    latest = db.scalar(
        select(ConfigVersion).where(ConfigVersion.kind == "variables").order_by(ConfigVersion.version.desc()).limit(1)
    )
    version = (latest.version + 1) if latest else 1
    cv = ConfigVersion(
        kind="variables",
        version=version,
        note=note,
        payload=variables_payload(vars_db),
    )
    db.add(cv)
    return cv


def seed_defaults(db: Session) -> None:
    """Create default linguistic variables, rule base and recipe if missing."""
    has_vars = db.scalar(select(LingVar.id).limit(1))
    if not has_vars:
        for v in DEFAULT_VARIABLES:
            var = LingVar(
                code=v["code"],
                name=v["name"],
                range_min=v["range_min"],
                range_max=v["range_max"],
                is_output=v["is_output"],
            )
            var.terms = [
                Term(name=t["name"], mf_type=t["mf_type"], params=list(t["params"]))
                for t in v["terms"]
            ]
            db.add(var)
        db.flush()
        snapshot_variables(db, note="Начальная конфигурация лингвистических переменных")

    has_rules = db.scalar(select(RuleBase.id).limit(1))
    if not has_rules:
        base = RuleBase(name="База продукционных правил", version=1, is_active=True)
        base.rules = [
            Rule(
                antecedent=r["antecedent"],
                consequent=r["consequent"],
                weight=r["weight"],
            )
            for r in DEFAULT_RULES
        ]
        db.add(base)

    has_recipe = db.scalar(select(FactorModel.id).limit(1))
    if not has_recipe:
        db.add(
            FactorModel(
                method="pca",
                n_factors=settings.default_n_factors,
                rotation="varimax",
                diversity=settings.default_diversity,
                horizon=settings.default_horizon,
                interval_step=settings.default_interval_step,
                is_active=True,
            )
        )
    db.commit()


def get_active_recipe(db: Session) -> FactorModel:
    recipe = db.scalar(
        select(FactorModel).where(FactorModel.is_active.is_(True)).order_by(FactorModel.id.desc()).limit(1)
    )
    if recipe is None:
        seed_defaults(db)
        recipe = db.scalar(
            select(FactorModel).where(FactorModel.is_active.is_(True)).order_by(FactorModel.id.desc()).limit(1)
        )
    return recipe


def get_active_rule_base(db: Session) -> RuleBase:
    base = db.scalar(
        select(RuleBase)
        .options(selectinload(RuleBase.rules))
        .where(RuleBase.is_active.is_(True))
        .order_by(RuleBase.id.desc())
        .limit(1)
    )
    if base is None:
        seed_defaults(db)
        base = db.scalar(
            select(RuleBase)
            .options(selectinload(RuleBase.rules))
            .where(RuleBase.is_active.is_(True))
            .order_by(RuleBase.id.desc())
            .limit(1)
        )
    return base
