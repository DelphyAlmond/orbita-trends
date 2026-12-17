"""Forecast pipeline: corpus -> topics -> factors -> Mamdani fuzzy -> profile."""

from __future__ import annotations

import uuid
from datetime import timedelta

import numpy as np
import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..cache import profile_cache
from ..config import settings
from ..models import (
    ActivityEvent,
    Corpus,
    Factor,
    Forecast,
    InterestProfile,
    Post,
    PostTopic,
    Topic,
)
from .corpus import build_corpus
from .errors import InsufficientData, NoActivityError, NotFoundError
from .factor_analysis import run_factor_analysis
from .fuzzy_engine import (
    FuzzyEngine,
    evaluate_factor_series,
    rules_from_db,
    series_statistics,
    variables_from_db,
)
from .journal import log_event
from .setup import get_active_recipe, get_active_rule_base
from .topics import cluster_topics


def _lock_user(db: Session, user_id: int) -> None:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_lock(:key)"), {"key": 700_000_000 + int(user_id)})
        db.commit()


def _unlock_user(db: Session, user_id: int) -> None:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        try:
            db.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": 700_000_000 + int(user_id)})
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()


def _save_insufficient(
    db: Session,
    *,
    user_id: int,
    run_id: str,
    reason: str,
    recipe_id: int | None,
    rule_version: int | None,
    corpus=None,
    corpus_size: int | None = None,
) -> dict:
    payload = {
        "status": "insufficient_data",
        "sufficient": False,
        "user_id": user_id,
        "run_id": run_id,
        "reason": reason,
        "corpus_size": corpus_size if corpus_size is not None else (corpus.size if corpus else 0),
        "required_posts": settings.min_corpus_posts,
        "period": {
            "from": corpus.period_from.isoformat() if corpus else None,
            "to": corpus.period_to.isoformat() if corpus else None,
        }
        if corpus
        else None,
    }
    profile = InterestProfile(
        run_id=run_id,
        user_id=user_id,
        status="insufficient_data",
        stability=0.0,
        period_from=corpus.period_from if corpus else None,
        period_to=corpus.period_to if corpus else None,
        corpus_id=corpus.id if corpus else None,
        model_id=recipe_id,
        rule_base_version=rule_version,
        payload=payload,
    )
    db.add(profile)
    log_event(
        db,
        "forecast_insufficient",
        f"Профиль пользователя {user_id} не построен: {reason}",
        level="warning",
        user_id=user_id,
        details={"run_id": run_id, "corpus_size": payload["corpus_size"]},
    )
    db.commit()
    db.refresh(profile)
    return {
        "profile_id": profile.id,
        "run_id": run_id,
        "status": "insufficient_data",
        "sufficient": False,
        "reason": reason,
        "corpus_size": payload["corpus_size"],
    }


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def run_forecast(db: Session, user_id: int, horizon: int | None = None) -> dict:
    """Execute the full calculation for a user and store the interest profile."""
    _lock_user(db, user_id)
    try:
        return _run_forecast_locked(db, user_id, horizon)
    finally:
        _unlock_user(db, user_id)


def _run_forecast_locked(db: Session, user_id: int, horizon: int | None) -> dict:
    run_id = uuid.uuid4().hex
    recipe = get_active_recipe(db)
    rule_base = get_active_rule_base(db)
    recipe_id = recipe.id
    rule_version = rule_base.version if rule_base else None
    horizon = int(horizon or recipe.horizon)
    if not 1 <= horizon <= 6:
        raise ValueError("Горизонт прогноза должен быть от 1 до 6 интервалов")

    try:
        corpus = build_corpus(db, user_id)
    except NoActivityError as exc:
        return _save_insufficient(
            db,
            user_id=user_id,
            run_id=run_id,
            reason=str(exc),
            recipe_id=recipe_id,
            rule_version=rule_version,
        )
    except NotFoundError:
        raise

    if corpus.size < settings.min_corpus_posts:
        return _save_insufficient(
            db,
            user_id=user_id,
            run_id=run_id,
            reason=(
                f"В корпусе {corpus.size} публикаций, для устойчивого профиля требуется "
                f"не менее {settings.min_corpus_posts}"
            ),
            recipe_id=recipe_id,
            rule_version=rule_version,
            corpus=corpus,
            corpus_size=corpus.size,
        )

    corpus_id = corpus.id
    corpus_size = corpus.size
    try:
        topics, intervals, series_values = cluster_topics(
            db, corpus, interval_step=recipe.interval_step
        )
        if len(topics) < 2:
            raise InsufficientData("Выделено менее двух устойчивых тем", corpus_size=corpus.size)
        label_to_index = {interval["label"]: i for i, interval in enumerate(intervals)}
        matrix = pd.DataFrame(
            [series_values[t.id] for t in topics],
            index=[t.id for t in topics],
            columns=[interval["label"] for interval in intervals],
            dtype=float,
        )
        fa = run_factor_analysis(
            matrix,
            n_factors=recipe.n_factors,
            method=recipe.method,
            rotation=recipe.rotation,
        )
    except InsufficientData as exc:
        db.rollback()
        fresh_corpus = db.get(Corpus, corpus_id) if corpus_id else None
        return _save_insufficient(
            db,
            user_id=user_id,
            run_id=run_id,
            reason=exc.reason,
            recipe_id=recipe_id,
            rule_version=rule_version,
            corpus=fresh_corpus,
            corpus_size=exc.corpus_size if exc.corpus_size is not None else corpus_size,
        )

    topic_by_id = {t.id: t for t in topics}
    factor_codes = list(fa["scores"].columns)
    factor_scores = {
        code: [float(v) for v in fa["scores"][code].tolist()] for code in factor_codes
    }
    fuzzy_inputs = variables_from_db(db)
    fuzzy_rules = rules_from_db(db)
    engine = FuzzyEngine(fuzzy_inputs, fuzzy_rules)
    factor_fuzzy = evaluate_factor_series(factor_scores, engine)

    factor_rows: dict[str, Factor] = {}
    for code in factor_codes:
        loadings_series = fa["loadings"][code]
        top_topic_ids = loadings_series.abs().sort_values(ascending=False).index.tolist()[:3]
        interpretation = "; ".join(
            f"{topic_by_id[int(tid)].name} ({loadings_series.loc[tid]:+.2f})"
            for tid in top_topic_ids
            if int(tid) in topic_by_id
        )
        f_row = Factor(
            model_id=recipe_id,
            run_id=run_id,
            code=code,
            variance_share=_round(fa["variance_share"][code]),
            interpretation=interpretation[:500],
            loadings={str(int(tid)): _round(float(val), 5) for tid, val in loadings_series.items()},
            trend_score=_round(factor_fuzzy[code]["trend_score"], 3),
            confidence=_round(factor_fuzzy[code]["confidence"]),
            dynamics=_round(factor_fuzzy[code]["dynamics"]),
            stability=_round(factor_fuzzy[code]["stability"]),
            activity=_round(factor_fuzzy[code]["activity"]),
        )
        db.add(f_row)
        factor_rows[code] = f_row
    db.flush()

    # Aggregate factor trends to topics by absolute loadings.
    topic_metrics: dict[int, dict] = {}
    for topic in topics:
        loadings = {code: float(fa["loadings"].loc[topic.id, code]) for code in factor_codes}
        total_abs = sum(abs(v) for v in loadings.values()) or 1.0
        score = sum(abs(loadings[c]) * factor_fuzzy[c]["trend_score"] for c in factor_codes) / total_abs
        confidence = sum(abs(loadings[c]) * factor_fuzzy[c]["confidence"] for c in factor_codes) / total_abs
        raw_series = series_values[topic.id]
        stats = series_statistics(raw_series)
        slope_rel = stats["slope"] / (abs(stats["mean"]) + 1e-6)
        if slope_rel > 0.03:
            direction = "up"
        elif slope_rel < -0.03:
            direction = "down"
        else:
            direction = "stable"
        projected_change = float(np.clip(slope_rel * horizon * 100.0, -95.0, 250.0))
        forecast_value = float(
            np.clip(score * (1.0 + float(np.clip(slope_rel * horizon, -0.5, 0.5))), 0.0, 100.0)
        )
        topic_metrics[topic.id] = {
            "topic": topic,
            "loadings": loadings,
            "score": score,
            "confidence": confidence,
            "stability": stats["stability"],
            "slope": stats["slope"],
            "direction": direction,
            "projected_change_pct": projected_change,
            "forecast_value": forecast_value,
            "series": [float(v) for v in raw_series],
        }

    # Diversification: penalize a topic dominating the latest intervals.
    recent_len = min(2, len(intervals))
    recent_sum = {tid: sum(m["series"][-recent_len:]) for tid, m in topic_metrics.items()}
    total_recent = sum(recent_sum.values())
    n_topics = len(topic_metrics)
    share = {
        tid: (recent_sum[tid] / total_recent if total_recent > 0 else 1.0 / n_topics)
        for tid in topic_metrics
    }
    max_share = max(share.values()) or 1.0
    raw_weights: dict[int, float] = {}
    for tid, metric in topic_metrics.items():
        dominance = share[tid] / max_share
        raw = 0.45 * share[tid] + 0.55 * (metric["score"] / 100.0)
        raw_weights[tid] = raw * (1.0 - recipe.diversity * dominance)
    total_weight = sum(raw_weights.values())
    weights = {
        tid: (value / total_weight if total_weight > 0 else 1.0 / n_topics)
        for tid, value in raw_weights.items()
    }
    overall_stability = sum(weights[tid] * topic_metrics[tid]["stability"] for tid in topic_metrics)

    # Persist forecasts; remember the one for the top-weighted topic.
    ordered_ids = sorted(weights, key=lambda tid: weights[tid], reverse=True)
    forecast_rows: dict[int, Forecast] = {}
    for tid in ordered_ids:
        metric = topic_metrics[tid]
        row = Forecast(
            run_id=run_id,
            topic_id=tid,
            model_id=recipe_id,
            horizon=horizon,
            value=_round(metric["forecast_value"], 3),
            base_score=_round(metric["score"], 3),
            confidence=_round(metric["confidence"]),
            stability=_round(metric["stability"]),
            direction=metric["direction"],
            slope=_round(metric["slope"], 6),
            projected_change_pct=_round(metric["projected_change_pct"], 2),
        )
        db.add(row)
        forecast_rows[tid] = row
    db.flush()

    # Recommendation posts: unread publications weighted by topic relevance.
    read_post_ids = {cp.post_id for cp in corpus.posts}
    candidate_scores: dict[int, float] = {}
    for tid, metric in topic_metrics.items():
        post_rows = db.scalars(
            select(PostTopic).where(
                PostTopic.corpus_id == corpus.id,
                PostTopic.topic_id == tid,
            )
        ).all()
        for pt in post_rows:
            if pt.post_id in read_post_ids:
                continue
            candidate_scores[pt.post_id] = candidate_scores.get(pt.post_id, 0.0) + weights[tid] * pt.weight
    recommendations_posts = []
    top_post_ids = sorted(candidate_scores, key=lambda pid: candidate_scores[pid], reverse=True)[:8]
    if top_post_ids:
        posts = db.scalars(select(Post).where(Post.id.in_(top_post_ids))).all()
        title_map = {p.id: p.title for p in posts}
        for pid in top_post_ids:
            recommendations_posts.append(
                {
                    "post_id": int(pid),
                    "title": title_map.get(int(pid), ""),
                    "score": _round(candidate_scores[pid]),
                }
            )

    topics_payload = []
    for tid in ordered_ids:
        metric = topic_metrics[tid]
        topic = metric["topic"]
        forecast = forecast_rows[tid]
        topics_payload.append(
            {
                "topic_id": topic.id,
                "name": topic.name,
                "keywords": list(topic.keywords or []),
                "post_count": topic.post_count,
                "weight": _round(weights[tid]),
                "stability": _round(metric["stability"]),
                "trend_score": _round(metric["score"], 2),
                "confidence": _round(metric["confidence"]),
                "direction": metric["direction"],
                "slope": _round(metric["slope"], 6),
                "projected_change_pct": _round(metric["projected_change_pct"], 2),
                "forecast_value": _round(metric["forecast_value"], 2),
                "forecast_id": forecast.id,
                "recent_share": _round(share[tid]),
                "factor_loadings": {k: _round(v, 4) for k, v in metric["loadings"].items()},
                "series": [_round(v, 3) for v in metric["series"]],
            }
        )

    factors_payload = [
        {
            "id": factor_rows[c].id,
            "code": c,
            "variance_share": _round(fa["variance_share"][c]),
            "interpretation": factor_rows[c].interpretation,
            "loadings": factor_rows[c].loadings,
            "trend_score": factor_rows[c].trend_score,
            "confidence": factor_rows[c].confidence,
            "dynamics": factor_rows[c].dynamics,
            "stability": factor_rows[c].stability,
            "activity": factor_rows[c].activity,
        }
        for c in factor_codes
    ]

    top_topic = topic_metrics[ordered_ids[0]]["topic"]
    payload = {
        "status": "ready",
        "sufficient": True,
        "user_id": int(user_id),
        "run_id": run_id,
        "created_at": pd.Timestamp.utcnow().isoformat(),
        "period": {
            "from": corpus.period_from.isoformat(),
            "to": corpus.period_to.isoformat(),
            "interval_step": recipe.interval_step,
            "intervals": [interval["label"] for interval in intervals],
        },
        "corpus": {
            "id": corpus.id,
            "size": corpus.size,
            "cleaning_version": corpus.cleaning_version,
        },
        "model": {
            "id": recipe.id,
            "method": recipe.method,
            "n_factors": fa["n_factors"],
            "requested_factors": recipe.n_factors,
            "rotation": recipe.rotation,
            "diversity": recipe.diversity,
            "horizon": horizon,
            "interval_step": recipe.interval_step,
            "explained_variance": _round(fa["explained_total"]),
            "rule_base_version": rule_version,
        },
        "metrics": {
            "corpus_size": corpus.size,
            "topics_count": len(topics_payload),
            "factors_count": len(factors_payload),
            "explained_variance": _round(fa["explained_total"]),
            "intervals_count": len(intervals),
        },
        "top_topics": [
            {"topic_id": t["topic_id"], "name": t["name"], "weight": t["weight"]}
            for t in topics_payload[:5]
        ],
        "topics": topics_payload,
        "factors": factors_payload,
        "recommendations": {
            "topics": [
                {"topic_id": t["topic_id"], "name": t["name"], "weight": t["weight"]}
                for t in topics_payload
            ],
            "posts": recommendations_posts,
        },
        "stability": _round(overall_stability),
        "summary": {
            "top_topic_id": top_topic.id,
            "top_topic_name": top_topic.name,
            "top_topic_weight": _round(weights[top_topic.id]),
        },
    }

    profile = InterestProfile(
        run_id=run_id,
        user_id=user_id,
        forecast_id=forecast_rows[ordered_ids[0]].id,
        status="ready",
        stability=_round(overall_stability),
        period_from=corpus.period_from,
        period_to=corpus.period_to,
        corpus_id=corpus.id,
        model_id=recipe_id,
        rule_base_version=rule_version,
        payload=payload,
    )
    db.add(profile)
    log_event(
        db,
        "forecast_built",
        f"Профиль пользователя {user_id} рассчитан: тем {len(topics_payload)}, "
        f"факторов {len(factors_payload)}, дисперсия {fa['explained_total']:.2f}",
        user_id=user_id,
        details={
            "run_id": run_id,
            "corpus_size": corpus.size,
            "topics": len(topics_payload),
            "factors": len(factors_payload),
            "explained_variance": _round(fa["explained_total"]),
            "model_id": recipe.id,
            "rule_base_version": rule_version,
            "horizon": horizon,
        },
    )
    db.commit()
    db.refresh(profile)
    profile_cache.set(user_id, recipe_id, rule_base.id if rule_base else None, payload)
    return {
        "profile_id": profile.id,
        "run_id": run_id,
        "status": "ready",
        "sufficient": True,
        "topics": len(topics_payload),
        "factors": len(factors_payload),
        "corpus_size": corpus.size,
        "explained_variance": _round(fa["explained_total"]),
        "top_topic": payload["summary"]["top_topic_name"],
        "horizon": horizon,
    }


def latest_profile(db: Session, user_id: int) -> InterestProfile | None:
    return db.scalar(
        select(InterestProfile)
        .where(InterestProfile.user_id == user_id)
        .order_by(InterestProfile.id.desc())
        .limit(1)
    )


def profile_is_stale(db: Session, profile: InterestProfile, user_id: int) -> bool:
    if profile.status != "ready":
        return False
    newest_event = db.scalar(
        select(ActivityEvent.id)
        .where(ActivityEvent.user_id == user_id, ActivityEvent.created_at > profile.created_at)
        .limit(1)
    )
    return newest_event is not None
