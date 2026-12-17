"""Pydantic request/response schemas and validation rules."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Activity
# ---------------------------------------------------------------------------
class ActivityEventIn(BaseModel):
    user_id: int = Field(gt=0)
    post_id: int = Field(gt=0)
    type: Literal["view", "like", "read"] = Field(
        validation_alias=AliasChoices("type", "kind"),
        description="Тип события: просмотр (view/read) или отметка «нравится» (like)",
    )
    occurred_at: datetime | None = Field(default=None, description="Метка времени события (UTC при отсутствии зоны)")

    model_config = ConfigDict(populate_by_name=True)


class ActivityAccepted(BaseModel):
    status: str = "accepted"
    event_id: int
    duplicate: bool = False
    job_id: int | None = None
    status_url: str | None = None


# ---------------------------------------------------------------------------
# Forecast / jobs
# ---------------------------------------------------------------------------
class ForecastRequest(BaseModel):
    user_id: int = Field(gt=0)
    horizon: int | None = Field(default=None, ge=1, le=6)


class ForecastQueued(BaseModel):
    status: str = "queued"
    job_id: int
    user_id: int
    horizon: int
    status_url: str


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    status: str
    user_id: int | None = None
    attempts: int = 0
    error: str | None = None
    result: dict | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


# ---------------------------------------------------------------------------
# Admin: recipe
# ---------------------------------------------------------------------------
class RecipeUpdate(BaseModel):
    method: Literal["pca", "paf"] = "pca"
    n_factors: int = Field(default=3, ge=1, le=10)
    rotation: Literal["none", "varimax"] = "varimax"
    diversity: float = Field(default=0.35, ge=0.0, le=1.0)
    horizon: int = Field(default=4, ge=1, le=6)
    interval_step: Literal["day", "week", "month"] = "week"


class RecipeRead(RecipeUpdate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    created_at: datetime | None = None


# ---------------------------------------------------------------------------
# Admin: linguistic variables, terms, rules
# ---------------------------------------------------------------------------
class TermIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    mf_type: Literal["tri", "trap"] = "tri"
    params: list[float]

    @model_validator(mode="after")
    def validate_params(self):
        expected = 3 if self.mf_type == "tri" else 4
        if len(self.params) != expected:
            raise ValueError(f"Для функции membership типа {self.mf_type} нужно {expected} параметра")
        if any(self.params[i] > self.params[i + 1] for i in range(len(self.params) - 1)):
            raise ValueError("Параметры функции принадлежности должны быть неубывающими")
        return self


class VariableIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    range_min: float
    range_max: float
    is_output: bool = False
    terms: list[TermIn] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_variable(self):
        if self.range_max <= self.range_min:
            raise ValueError("range_max должен быть больше range_min")
        names = [t.name.strip().lower() for t in self.terms]
        if len(set(names)) != len(names):
            raise ValueError("Имена термов внутри переменной должны быть уникальны")
        eps = 1e-9
        for term in self.terms:
            if term.params[0] < self.range_min - eps or term.params[-1] > self.range_max + eps:
                raise ValueError(
                    f"Терм «{term.name}» выходит за диапазон переменной "
                    f"[{self.range_min}; {self.range_max}]"
                )
        return self


class VariablesUpdate(BaseModel):
    variables: list[VariableIn] = Field(min_length=1)


class VariablesRead(BaseModel):
    version: int | None = None
    rolled_back_to: int | None = None
    variables: list[VariableIn]


class RuleIn(BaseModel):
    antecedent: str = Field(min_length=3, max_length=500)
    consequent: str = Field(min_length=3, max_length=200)
    weight: float = Field(default=1.0, ge=0.05, le=1.0)


class RuleBaseCreate(BaseModel):
    name: str = Field(default="База продукционных правил", min_length=1, max_length=200)
    activate: bool = True
    rules: list[RuleIn] = Field(min_length=1)


class RuleRead(RuleIn):
    model_config = ConfigDict(from_attributes=True)

    id: int


class RuleBaseRead(BaseModel):
    id: int
    name: str
    version: int
    is_active: bool
    created_at: datetime | None = None
    rules: list[RuleRead] = Field(default_factory=list)


class RollbackRequest(BaseModel):
    version_id: int


# ---------------------------------------------------------------------------
# Journal
# ---------------------------------------------------------------------------
class LogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    level: str
    event: str
    user_id: int | None = None
    message: str
    details: dict | None = None
    created_at: datetime | None = None


class ConfigVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    version: int
    note: str
    created_at: datetime | None = None
