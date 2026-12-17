"""Mamdani fuzzy inference over factor dynamics using scikit-fuzzy."""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import skfuzzy as fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..defaults import DEFAULT_RULES, DEFAULT_VARIABLES
from ..models import LingVar, RuleBase
from .errors import ValidationError

CONDITION_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$")


@dataclass
class FuzzyResult:
    score: float
    confidence: float
    fired_rules: int
    max_strength: float


def parse_expression(expression: str, *, is_consequent: bool = False) -> list[tuple[str, str]]:
    if is_consequent:
        text = expression.strip()
        match = CONDITION_RE.match(text)
        if not match:
            raise ValidationError(f"Следствие должно иметь вид variable=term: «{expression}»")
        return [(match.group(1), match.group(2))]
    parts = re.split(r"\s+(?:AND|И)\s+", expression.strip(), flags=re.IGNORECASE)
    conditions: list[tuple[str, str]] = []
    for part in parts:
        match = CONDITION_RE.match(part)
        if not match:
            raise ValidationError(f"Условие должно иметь вид variable=term: «{part}»")
        conditions.append((match.group(1), match.group(2)))
    if not conditions:
        raise ValidationError("Пустое условие правила")
    return conditions


def validate_rules(rules: list[dict], variables: list[dict]) -> None:
    by_code = {v["code"]: v for v in variables}
    output_codes = {v["code"] for v in variables if v.get("is_output")}
    input_codes = {v["code"] for v in variables if not v.get("is_output")}
    if not output_codes:
        raise ValidationError("Не задана выходная лингвистическая переменная")
    for index, rule in enumerate(rules, 1):
        for code, term in parse_expression(rule["antecedent"]):
            if code not in input_codes:
                raise ValidationError(f"Правило {index}: неизвестная входная переменная «{code}»")
            terms = {t["name"].lower() for t in by_code[code]["terms"]}
            if term.lower() not in terms:
                raise ValidationError(f"Правило {index}: у переменной «{code}» нет терма «{term}»")
        consequent = parse_expression(rule["consequent"], is_consequent=True)[0]
        code, term = consequent
        if code not in output_codes:
            raise ValidationError(f"Правило {index}: неизвестная выходная переменная «{code}»")
        terms = {t["name"].lower() for t in by_code[code]["terms"]}
        if term.lower() not in terms:
            raise ValidationError(f"Правило {index}: у переменной «{code}» нет терма «{term}»")


def variables_from_db(db: Session) -> list[dict]:
    rows = list(
        db.scalars(select(LingVar).options(selectinload(LingVar.terms)).order_by(LingVar.id)).all()
    )
    return [
        {
            "id": v.id,
            "factor_id": v.factor_id,
            "code": v.code,
            "name": v.name,
            "range_min": v.range_min,
            "range_max": v.range_max,
            "is_output": v.is_output,
            "terms": [
                {"id": t.id, "name": t.name, "mf_type": t.mf_type, "params": list(t.params)}
                for t in v.terms
            ],
        }
        for v in rows
    ]


def active_rule_base(db: Session) -> RuleBase | None:
    return db.scalar(
        select(RuleBase)
        .options(selectinload(RuleBase.rules))
        .where(RuleBase.is_active.is_(True))
        .order_by(RuleBase.id.desc())
        .limit(1)
    )


def rules_from_db(db: Session) -> list[dict]:
    base = active_rule_base(db)
    if base is None:
        return [dict(r) for r in DEFAULT_RULES]
    return [
        {"id": r.id, "antecedent": r.antecedent, "consequent": r.consequent, "weight": r.weight}
        for r in base.rules
    ]


def default_variables() -> list[dict]:
    return [
        {
            "code": v["code"],
            "name": v["name"],
            "range_min": v["range_min"],
            "range_max": v["range_max"],
            "is_output": v["is_output"],
            "terms": [dict(t) for t in v["terms"]],
        }
        for v in DEFAULT_VARIABLES
    ]


class FuzzyEngine:
    def __init__(self, variables: list[dict], rules: list[dict]):
        if not variables:
            variables = default_variables()
        if not rules:
            rules = [dict(r) for r in DEFAULT_RULES]
        validate_rules(rules, variables)
        self.variables = {v["code"]: v for v in variables}
        self.output_code = next((c for c, v in self.variables.items() if v.get("is_output")), "trend_power")
        self.input_codes = [c for c, v in self.variables.items() if not v.get("is_output")]
        self.rules = rules
        self._universes: dict[str, np.ndarray] = {}
        self._mfs: dict[tuple[str, str], np.ndarray] = {}
        for code, var in self.variables.items():
            points = 201 if code == self.output_code else 151
            universe = np.linspace(float(var["range_min"]), float(var["range_max"]), points)
            self._universes[code] = universe
            for term in var["terms"]:
                params = [float(p) for p in term["params"]]
                if term["mf_type"] == "trap" and len(params) == 4:
                    mf = fuzz.trapmf(universe, params)
                elif len(params) == 3:
                    mf = fuzz.trimf(universe, params)
                else:
                    raise ValidationError(f"Некорректная функция принадлежности терма «{term['name']}»")
                self._mfs[(code, term["name"].lower())] = mf

    def _term_mf(self, code: str, term_name: str) -> np.ndarray:
        key = (code, term_name.lower())
        if key not in self._mfs:
            raise ValidationError(f"Неизвестный терм {term_name!r} переменной {code!r}")
        return self._mfs[key]

    def membership(self, code: str, term_name: str, value: float) -> float:
        var = self.variables[code]
        clipped = float(np.clip(value, var["range_min"], var["range_max"]))
        universe = self._universes[code]
        return float(fuzz.interp_membership(universe, self._term_mf(code, term_name), clipped))

    def evaluate(self, inputs: dict[str, float]) -> FuzzyResult:
        out_var = self.variables[self.output_code]
        out_universe = self._universes[self.output_code]
        aggregate = np.zeros_like(out_universe)
        strengths: list[float] = []
        max_strength = 0.0

        for rule in self.rules:
            conditions = parse_expression(rule["antecedent"])
            strength = 1.0
            for code, term in conditions:
                if code not in inputs:
                    strength = 0.0
                    break
                strength = min(strength, self.membership(code, term, inputs[code]))
                if strength <= 0.0:
                    break
            strength *= float(rule.get("weight", 1.0))
            if strength <= 0.0:
                continue
            out_code, out_term = parse_expression(rule["consequent"], is_consequent=True)[0]
            if out_code != self.output_code:
                continue
            clipped = np.minimum(self._term_mf(out_code, out_term), strength)
            aggregate = np.maximum(aggregate, clipped)
            strengths.append(strength)
            max_strength = max(max_strength, strength)

        if max_strength <= 1e-12 or not np.any(aggregate > 0):
            return FuzzyResult(score=50.0, confidence=0.0, fired_rules=0, max_strength=0.0)

        centroid = float(fuzz.defuzz(out_universe, aggregate, "centroid"))
        if not np.isfinite(centroid):
            centroid = 50.0
        score = float(np.clip(centroid, out_var["range_min"], out_var["range_max"]))
        top = sorted(strengths, reverse=True)[:3]
        support = min(1.0, sum(top) / 1.5)
        confidence = float(np.clip(0.75 * max_strength + 0.25 * support, 0.0, 1.0))
        return FuzzyResult(
            score=round(score, 3),
            confidence=round(confidence, 4),
            fired_rules=len(strengths),
            max_strength=round(max_strength, 4),
        )


def series_statistics(values: list[float] | np.ndarray) -> dict:
    series = np.asarray(values, dtype=float)
    n = len(series)
    if n == 0:
        return {"slope": 0.0, "mean": 0.0, "std": 0.0, "dynamics": 0.0, "stability": 1.0}
    if n == 1:
        return {
            "slope": 0.0,
            "mean": float(series[0]),
            "std": 0.0,
            "dynamics": 0.0,
            "stability": 1.0,
        }
    t = np.arange(n, dtype=float)
    slope = float(np.polyfit(t, series, 1)[0])
    mean = float(np.mean(series))
    std = float(np.std(series))
    max_abs = float(np.max(np.abs(series)))
    dynamics = float(np.clip(slope * (n - 1) / (max_abs + 1e-9), -1.0, 1.0))
    # Stability = R^2 of the linear trend (constant series are considered stable).
    variance = float(np.var(series))
    if variance <= 1e-12:
        stability = 1.0
    else:
        corr = float(np.corrcoef(t, series)[0, 1])
        if not np.isfinite(corr):
            stability = 1.0
        else:
            stability = float(np.clip(corr * corr, 0.0, 1.0))
    return {
        "slope": slope,
        "mean": mean,
        "std": std,
        "dynamics": dynamics,
        "stability": stability,
    }


def evaluate_factor_series(
    factor_scores: dict[str, list[float]],
    engine: FuzzyEngine,
) -> dict[str, dict]:
    """Compute fuzzy trend for every factor from its score series."""
    intensities = {
        code: float(np.mean(np.abs(np.asarray(series, dtype=float))))
        for code, series in factor_scores.items()
    }
    max_intensity = max(intensities.values()) if intensities else 0.0
    results: dict[str, dict] = {}
    for code, series in factor_scores.items():
        stats = series_statistics(series)
        activity = 0.0 if max_intensity <= 0 else intensities[code] / max_intensity
        inputs = {
            "growth": stats["dynamics"],
            "stability": stats["stability"],
            "activity": float(np.clip(activity, 0.0, 1.0)),
        }
        fuzzy_result = engine.evaluate(inputs)
        results[code] = {
            "trend_score": fuzzy_result.score,
            "confidence": fuzzy_result.confidence,
            "dynamics": round(stats["dynamics"], 4),
            "stability": round(stats["stability"], 4),
            "activity": round(inputs["activity"], 4),
            "slope": round(stats["slope"], 6),
            "fired_rules": fuzzy_result.fired_rules,
        }
    return results
