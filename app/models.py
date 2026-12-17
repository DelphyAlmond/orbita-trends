"""SQLAlchemy models: 16 subject-domain entities plus service tables.

The subject-domain tables follow the infological model of the TR:
users, posts, activity_events, corpora, corpus_posts, topics, post_topics,
topic_series, factor_models, factors, ling_vars, terms, rule_bases, rules,
forecasts, interest_profiles.  Service tables (background_jobs, event_log,
config_versions) implement the internal queue, journal and settings history.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    """Naive UTC timestamp used consistently in SQLite and PostgreSQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    login: Mapped[str] = mapped_column(String(120), default="", index=True)
    role: Mapped[str] = mapped_column(String(30), default="reader")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    events: Mapped[list["ActivityEvent"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    corpora: Mapped[list["Corpus"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    profiles: Mapped[list["InterestProfile"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Post(Base):
    __tablename__ = "posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    author_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(500), default="")
    body_md: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="published")
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="local")
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    events: Mapped[list["ActivityEvent"]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )
    corpus_posts: Mapped[list["CorpusPost"]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )


class ActivityEvent(Base):
    __tablename__ = "activity_events"
    __table_args__ = (
        UniqueConstraint("event_uid", name="uq_activity_event_uid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # view | like
    occurred_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    event_uid: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped[User] = relationship(back_populates="events")
    post: Mapped[Post] = relationship(back_populates="events")


class Corpus(Base):
    __tablename__ = "corpora"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    period_from: Mapped[datetime] = mapped_column(DateTime)
    period_to: Mapped[datetime] = mapped_column(DateTime)
    size: Mapped[int] = mapped_column(Integer, default=0)
    cleaning_version: Mapped[str] = mapped_column(String(20), default="1.0")
    events_fingerprint: Mapped[str] = mapped_column(String(64), default="", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped[User] = relationship(back_populates="corpora")
    posts: Mapped[list["CorpusPost"]] = relationship(
        back_populates="corpus", cascade="all, delete-orphan"
    )
    topics: Mapped[list["Topic"]] = relationship(
        back_populates="corpus", cascade="all, delete-orphan"
    )


class CorpusPost(Base):
    __tablename__ = "corpus_posts"
    __table_args__ = (
        UniqueConstraint("corpus_id", "post_id", name="uq_corpus_post"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    corpus_id: Mapped[int] = mapped_column(ForeignKey("corpora.id", ondelete="CASCADE"), index=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    clean_text: Mapped[str] = mapped_column(Text, default="")
    lemmas: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    corpus: Mapped[Corpus] = relationship(back_populates="posts")
    post: Mapped[Post] = relationship(back_populates="corpus_posts")


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    corpus_id: Mapped[int] = mapped_column(ForeignKey("corpora.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    keywords: Mapped[list] = mapped_column(JSON, default=list)
    post_count: Mapped[int] = mapped_column(Integer, default=0)
    centroid: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    corpus: Mapped[Corpus] = relationship(back_populates="topics")
    post_topics: Mapped[list["PostTopic"]] = relationship(
        back_populates="topic", cascade="all, delete-orphan"
    )
    series: Mapped[list["TopicSeries"]] = relationship(
        back_populates="topic", cascade="all, delete-orphan"
    )
    forecasts: Mapped[list["Forecast"]] = relationship(
        back_populates="topic", cascade="all, delete-orphan"
    )


class PostTopic(Base):
    __tablename__ = "post_topics"
    __table_args__ = (
        UniqueConstraint("corpus_id", "post_id", "topic_id", name="uq_post_topic"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    corpus_id: Mapped[int] = mapped_column(ForeignKey("corpora.id", ondelete="CASCADE"), index=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id", ondelete="CASCADE"), index=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0)

    topic: Mapped[Topic] = relationship(back_populates="post_topics")


class TopicSeries(Base):
    __tablename__ = "topic_series"
    __table_args__ = (
        UniqueConstraint("topic_id", "interval_label", name="uq_topic_interval"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id", ondelete="CASCADE"), index=True)
    interval_label: Mapped[str] = mapped_column(String(40))
    interval_start: Mapped[datetime] = mapped_column(DateTime)
    value: Mapped[float] = mapped_column(Float, default=0.0)

    topic: Mapped[Topic] = relationship(back_populates="series")


class FactorModel(Base):
    """Version of the calculation recipe. One row is active at a time."""

    __tablename__ = "factor_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    method: Mapped[str] = mapped_column(String(20), default="pca")
    n_factors: Mapped[int] = mapped_column(Integer, default=3)
    rotation: Mapped[str] = mapped_column(String(20), default="varimax")
    diversity: Mapped[float] = mapped_column(Float, default=0.35)
    horizon: Mapped[int] = mapped_column(Integer, default=4)
    interval_step: Mapped[str] = mapped_column(String(20), default="week")
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    factors: Mapped[list["Factor"]] = relationship(
        back_populates="model", cascade="all, delete-orphan"
    )


class Factor(Base):
    __tablename__ = "factors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("factor_models.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    code: Mapped[str] = mapped_column(String(20))
    variance_share: Mapped[float] = mapped_column(Float, default=0.0)
    interpretation: Mapped[str] = mapped_column(String(500), default="")
    loadings: Mapped[dict] = mapped_column(JSON, default=dict)
    trend_score: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    dynamics: Mapped[float] = mapped_column(Float, default=0.0)
    stability: Mapped[float] = mapped_column(Float, default=0.0)
    activity: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    model: Mapped[FactorModel] = relationship(back_populates="factors")


class LingVar(Base):
    __tablename__ = "ling_vars"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    factor_id: Mapped[int | None] = mapped_column(
        ForeignKey("factors.id", ondelete="SET NULL"), nullable=True, index=True
    )
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    range_min: Mapped[float] = mapped_column(Float)
    range_max: Mapped[float] = mapped_column(Float)
    is_output: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    terms: Mapped[list["Term"]] = relationship(
        back_populates="var", cascade="all, delete-orphan", order_by="Term.id"
    )


class Term(Base):
    __tablename__ = "terms"
    __table_args__ = (
        UniqueConstraint("var_id", "name", name="uq_var_term_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    var_id: Mapped[int] = mapped_column(ForeignKey("ling_vars.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    mf_type: Mapped[str] = mapped_column(String(10), default="tri")  # tri | trap
    params: Mapped[list] = mapped_column(JSON, default=list)

    var: Mapped[LingVar] = relationship(back_populates="terms")


class RuleBase(Base):
    __tablename__ = "rule_bases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="База продукционных правил")
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    rules: Mapped[list["Rule"]] = relationship(
        back_populates="base", cascade="all, delete-orphan", order_by="Rule.id"
    )


class Rule(Base):
    __tablename__ = "rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    base_id: Mapped[int] = mapped_column(ForeignKey("rule_bases.id", ondelete="CASCADE"), index=True)
    antecedent: Mapped[str] = mapped_column(String(500))
    consequent: Mapped[str] = mapped_column(String(200))
    weight: Mapped[float] = mapped_column(Float, default=1.0)

    base: Mapped[RuleBase] = relationship(back_populates="rules")


class Forecast(Base):
    __tablename__ = "forecasts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id", ondelete="CASCADE"), index=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("factor_models.id", ondelete="CASCADE"), index=True)
    horizon: Mapped[int] = mapped_column(Integer, default=4)
    value: Mapped[float] = mapped_column(Float, default=0.0)
    base_score: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    stability: Mapped[float] = mapped_column(Float, default=0.0)
    direction: Mapped[str] = mapped_column(String(20), default="stable")
    slope: Mapped[float] = mapped_column(Float, default=0.0)
    projected_change_pct: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    topic: Mapped[Topic] = relationship(back_populates="forecasts")


class InterestProfile(Base):
    __tablename__ = "interest_profiles"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_profile_run"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    forecast_id: Mapped[int | None] = mapped_column(
        ForeignKey("forecasts.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(30), default="ready")
    stability: Mapped[float] = mapped_column(Float, default=0.0)
    period_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    period_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    corpus_id: Mapped[int | None] = mapped_column(
        ForeignKey("corpora.id", ondelete="SET NULL"), nullable=True
    )
    model_id: Mapped[int | None] = mapped_column(
        ForeignKey("factor_models.id", ondelete="SET NULL"), nullable=True
    )
    rule_base_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped[User] = relationship(back_populates="profiles")


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)  # refresh_corpus | forecast
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EventLog(Base):
    __tablename__ = "event_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    level: Mapped[str] = mapped_column(String(20), default="info", index=True)
    event: Mapped[str] = mapped_column(String(80), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    message: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ConfigVersion(Base):
    """Snapshot of editable settings (variables/terms) for rollback."""

    __tablename__ = "config_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)  # variables | recipe
    version: Mapped[int] = mapped_column(Integer, default=1)
    note: Mapped[str] = mapped_column(String(300), default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
