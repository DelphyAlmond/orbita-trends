"""Default linguistic variables, terms and production rules."""

from __future__ import annotations

DEFAULT_VARIABLES: list[dict] = [
    {
        "code": "growth",
        "name": "Динамика фактора",
        "range_min": -1.0,
        "range_max": 1.0,
        "is_output": False,
        "terms": [
            {"name": "падение", "mf_type": "trap", "params": [-1.0, -1.0, -0.55, -0.15]},
            {"name": "стабильность", "mf_type": "tri", "params": [-0.35, 0.0, 0.35]},
            {"name": "рост", "mf_type": "trap", "params": [0.15, 0.55, 1.0, 1.0]},
        ],
    },
    {
        "code": "stability",
        "name": "Устойчивость фактора",
        "range_min": 0.0,
        "range_max": 1.0,
        "is_output": False,
        "terms": [
            {"name": "низкая", "mf_type": "trap", "params": [0.0, 0.0, 0.25, 0.5]},
            {"name": "средняя", "mf_type": "tri", "params": [0.25, 0.5, 0.75]},
            {"name": "высокая", "mf_type": "trap", "params": [0.5, 0.75, 1.0, 1.0]},
        ],
    },
    {
        "code": "activity",
        "name": "Интенсивность фактора",
        "range_min": 0.0,
        "range_max": 1.0,
        "is_output": False,
        "terms": [
            {"name": "низкая", "mf_type": "tri", "params": [0.0, 0.0, 0.4]},
            {"name": "средняя", "mf_type": "tri", "params": [0.25, 0.5, 0.75]},
            {"name": "высокая", "mf_type": "tri", "params": [0.6, 1.0, 1.0]},
        ],
    },
    {
        "code": "trend_power",
        "name": "Сила тренда",
        "range_min": 0.0,
        "range_max": 100.0,
        "is_output": True,
        "terms": [
            {"name": "слабый", "mf_type": "trap", "params": [0.0, 0.0, 25.0, 40.0]},
            {"name": "умеренный", "mf_type": "tri", "params": [25.0, 50.0, 70.0]},
            {"name": "сильный", "mf_type": "tri", "params": [55.0, 75.0, 90.0]},
            {"name": "очень сильный", "mf_type": "trap", "params": [80.0, 95.0, 100.0, 100.0]},
        ],
    },
]


DEFAULT_RULES: list[dict] = [
    {"antecedent": "growth=рост AND stability=высокая AND activity=высокая", "consequent": "trend_power=очень сильный", "weight": 1.0},
    {"antecedent": "growth=рост AND stability=высокая", "consequent": "trend_power=сильный", "weight": 0.95},
    {"antecedent": "growth=рост AND stability=средняя", "consequent": "trend_power=сильный", "weight": 0.85},
    {"antecedent": "growth=рост AND stability=низкая", "consequent": "trend_power=умеренный", "weight": 0.80},
    {"antecedent": "growth=рост AND activity=высокая", "consequent": "trend_power=очень сильный", "weight": 1.0},
    {"antecedent": "growth=рост AND activity=низкая", "consequent": "trend_power=умеренный", "weight": 0.75},
    {"antecedent": "growth=стабильность AND stability=высокая AND activity=высокая", "consequent": "trend_power=сильный", "weight": 0.80},
    {"antecedent": "growth=стабильность AND stability=высокая", "consequent": "trend_power=умеренный", "weight": 0.90},
    {"antecedent": "growth=стабильность AND stability=средняя", "consequent": "trend_power=умеренный", "weight": 0.75},
    {"antecedent": "growth=стабильность AND stability=низкая", "consequent": "trend_power=слабый", "weight": 0.80},
    {"antecedent": "growth=стабильность AND activity=низкая", "consequent": "trend_power=слабый", "weight": 0.85},
    {"antecedent": "growth=падение AND stability=высокая", "consequent": "trend_power=слабый", "weight": 0.85},
    {"antecedent": "growth=падение AND stability=средняя", "consequent": "trend_power=слабый", "weight": 0.90},
    {"antecedent": "growth=падение AND stability=низкая", "consequent": "trend_power=слабый", "weight": 0.95},
    {"antecedent": "growth=падение AND activity=низкая", "consequent": "trend_power=слабый", "weight": 0.95},
]
