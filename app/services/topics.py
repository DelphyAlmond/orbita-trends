"""Topic analysis: TF-IDF + KMeans clustering and interest time series."""

from __future__ import annotations

import calendar
from collections import Counter
from datetime import datetime, timedelta

import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import ActivityEvent, Corpus, CorpusPost, PostTopic, Topic, TopicSeries
from .errors import InsufficientData
from .journal import log_event

CATEGORY_TITLES = {
    "health": "Здоровье",
    "travel": "Путешествия",
    "books": "Книги",
    "art": "Искусство",
    "cinema": "Кино",
    "animals": "Животные",
    "extreme": "Экстрим",
    "lifestyle": "Лайфстайл",
    "edu": "Образование",
    "games": "Игры",
    "tech": "Технологии",
    "science": "Наука",
    "music": "Музыка",
    "food": "Еда",
}


def floor_to_interval(dt: datetime, step: str) -> datetime:
    dt = dt.replace(tzinfo=None)
    if step == "day":
        return datetime(dt.year, dt.month, dt.day)
    if step == "week":
        day = dt.replace(hour=0, minute=0, second=0, microsecond=0)
        return day - timedelta(days=day.weekday())
    if step == "month":
        return datetime(dt.year, dt.month, 1)
    raise ValueError(f"Неизвестный шаг интервала: {step}")


def next_interval(start: datetime, step: str) -> datetime:
    if step == "day":
        return start + timedelta(days=1)
    if step == "week":
        return start + timedelta(days=7)
    if step == "month":
        year = start.year + (1 if start.month == 12 else 0)
        month = 1 if start.month == 12 else start.month + 1
        return datetime(year, month, 1)
    raise ValueError(f"Неизвестный шаг интервала: {step}")


def build_intervals(period_from: datetime, period_to: datetime, step: str) -> list[dict]:
    start = floor_to_interval(period_from, step)
    intervals: list[dict] = []
    while start <= period_to:
        end = next_interval(start, step)
        intervals.append(
            {
                "label": start.date().isoformat(),
                "start": start,
                "end": end,
            }
        )
        start = end
        if len(intervals) > 400:  # safety guard for pathological ranges
            break
    return intervals


def _relabel(labels: np.ndarray) -> np.ndarray:
    mapping: dict[int, int] = {}
    result = np.empty_like(labels)
    for i, value in enumerate(labels):
        if value not in mapping:
            mapping[value] = len(mapping)
        result[i] = mapping[value]
    return result


def _merge_small_clusters(X, labels: np.ndarray, min_posts: int = 3) -> np.ndarray:
    """Merge clusters smaller than min_posts into the closest large cluster."""
    labels = _relabel(labels)
    while True:
        counts = Counter(labels.tolist())
        active = sorted(counts)
        if not active:
            return labels
        small = [c for c in active if counts[c] < min_posts]
        if not small:
            return labels
        large = [c for c in active if counts[c] >= min_posts]
        if not large:
            # Everything is small: keep the largest cluster only; caller decides.
            biggest = max(active, key=lambda c: counts[c])
            return np.zeros_like(labels)
        # Merge one smallest cluster at a time into the nearest large center.
        victim = min(small, key=lambda c: counts[c])
        centers = []
        for c in large:
            idx = np.where(labels == c)[0]
            center = np.asarray(X[idx].mean(axis=0)).ravel()
            centers.append(center)
        centers_arr = np.vstack(centers)
        victim_idx = np.where(labels == victim)[0]
        sims = cosine_similarity(X[victim_idx], centers_arr)
        target = np.argmax(sims, axis=1)
        for row, idx in enumerate(victim_idx):
            labels[idx] = large[int(target[row])]
        labels = _relabel(labels)


def choose_cluster_count(n_docs: int) -> int:
    if n_docs < 6:
        raise InsufficientData(
            "Недостаточно публикаций для выделения хотя бы двух устойчивых тем",
            corpus_size=n_docs,
        )
    k = max(2, n_docs // 8 + 2)
    k = min(k, 8, n_docs // 3)
    if k < 2:
        raise InsufficientData(
            "Недостаточно публикаций для выделения тем (нужно не менее трёх публикаций на тему)",
            corpus_size=n_docs,
        )
    return int(k)


def cluster_topics(
    db: Session,
    corpus: Corpus,
    interval_step: str = "week",
    min_posts_per_topic: int = 3,
) -> tuple[list[Topic], list[dict], dict[int, list[float]]]:
    """Cluster corpus posts into topics, save them and build interest series."""
    corpus = db.scalar(
        select(Corpus)
        .options(selectinload(Corpus.posts).selectinload(CorpusPost.post))
        .where(Corpus.id == corpus.id)
    )
    posts = [cp for cp in (corpus.posts if corpus else []) if cp.lemmas]
    n_docs = len(posts)
    k = choose_cluster_count(n_docs)

    token_lists = [list(cp.lemmas) for cp in posts]
    vectorizer = TfidfVectorizer(
        analyzer=lambda tokens: tokens,
        lowercase=False,
        min_df=1,
        max_df=1.0,
        sublinear_tf=True,
        max_features=4000,
    )
    try:
        X = vectorizer.fit_transform(token_lists)
    except ValueError as exc:
        raise InsufficientData(f"Не удалось построить тематическую модель: {exc}", corpus_size=n_docs) from exc

    km = KMeans(n_clusters=k, random_state=42, n_init=10)
    labels = km.fit_predict(X)
    labels = _merge_small_clusters(X, np.asarray(labels), min_posts=min_posts_per_topic)
    counts = Counter(labels.tolist())
    active = [c for c in sorted(counts) if counts[c] >= min_posts_per_topic]
    if len(active) < 2:
        raise InsufficientData(
            "После объединения малых кластеров осталось менее двух устойчивых тем",
            corpus_size=n_docs,
        )

    feature_names = vectorizer.get_feature_names_out()
    centers = []
    for c in active:
        idx = np.where(labels == c)[0]
        centers.append(np.asarray(X[idx].mean(axis=0)).ravel())
    centers_arr = np.vstack(centers)
    similarity = cosine_similarity(X, centers_arr)
    row_index = {c: i for i, c in enumerate(active)}

    topics: list[Topic] = []
    topic_post_weight: dict[int, list[tuple[int, float]]] = {}
    for c in active:
        col = row_index[c]
        idx = np.where(labels == c)[0]
        center = centers_arr[col]
        top_idx = np.argsort(center)[::-1]
        keywords: list[str] = []
        for fi in top_idx:
            if center[fi] <= 0:
                break
            word = str(feature_names[fi])
            if len(word) >= 3 and word not in keywords:
                keywords.append(word)
            if len(keywords) >= 5:
                break
        if not keywords:
            keywords = ["тема"]
        categories = [posts[i].post.category for i in idx if getattr(posts[i].post, "category", None)]
        dominant = None
        if categories:
            dominant, _ = Counter(categories).most_common(1)[0]
        category_title = CATEGORY_TITLES.get((dominant or "").lower(), dominant or "")
        if category_title and len(categories) >= max(1, int(len(idx) * 0.6)):
            name = f"{category_title}: {', '.join(keywords[:3])}"
        else:
            name = f"Тема: {', '.join(keywords[:4])}"
        centroid = {str(feature_names[i]): round(float(center[i]), 6) for i in top_idx[:12] if center[i] > 0}
        topic = Topic(
            corpus_id=corpus.id,
            name=name[:300],
            keywords=keywords,
            post_count=len(idx),
            centroid=centroid,
        )
        db.add(topic)
        db.flush()
        topics.append(topic)
        topic_post_weight[topic.id] = []
        for i in idx:
            weight = float(similarity[i, col])
            weight = round(min(1.0, max(0.05, weight)), 6)
            db.add(
                PostTopic(
                    corpus_id=corpus.id,
                    post_id=posts[i].post_id,
                    topic_id=topic.id,
                    weight=weight,
                )
            )
            topic_post_weight[topic.id].append((posts[i].post_id, weight))

    intervals = build_intervals(corpus.period_from, corpus.period_to, interval_step)
    if len(intervals) < 2:
        raise InsufficientData(
            "Период анализа содержит менее двух интервалов выбранного шага",
            corpus_size=n_docs,
        )

    events = list(
        db.scalars(
            select(ActivityEvent)
            .where(
                ActivityEvent.user_id == corpus.user_id,
                ActivityEvent.occurred_at >= corpus.period_from,
                ActivityEvent.occurred_at <= corpus.period_to,
            )
            .order_by(ActivityEvent.occurred_at.asc())
        ).all()
    )
    post_to_topic: dict[int, tuple[int, float]] = {}
    for tid, pairs in topic_post_weight.items():
        for pid, weight in pairs:
            post_to_topic[pid] = (tid, weight)

    series_values: dict[int, list[float]] = {t.id: [0.0] * len(intervals) for t in topics}
    for event in events:
        pair = post_to_topic.get(event.post_id)
        if pair is None:
            continue
        tid, post_weight = pair
        event_weight = 1.0 if event.kind == "view" else 2.2
        for index, interval in enumerate(intervals):
            if interval["start"] <= event.occurred_at < interval["end"]:
                series_values[tid][index] += post_weight * event_weight
                break

    for topic in topics:
        for interval, value in zip(intervals, series_values[topic.id]):
            db.add(
                TopicSeries(
                    topic_id=topic.id,
                    interval_label=interval["label"],
                    interval_start=interval["start"],
                    value=round(float(value), 4),
                )
            )

    log_event(
        db,
        "topics_built",
        f"Выделено тем: {len(topics)} (кластеров после объединения: {len(active)}, k={k})",
        user_id=corpus.user_id,
        details={
            "corpus_id": corpus.id,
            "topics": [{"id": t.id, "name": t.name, "post_count": t.post_count} for t in topics],
            "intervals": len(intervals),
        },
    )
    db.flush()
    return topics, intervals, series_values
