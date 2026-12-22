"""Seed a deterministic demonstration dataset (for local SQLite mode).

Run:
    .venv/Scripts/python scripts/seed_demo.py --reset

Creates 64 synthetic publications across 8 topics, imports the read-only Orbita
blog posts if available, and generates 10 weeks of view/like activity for two
demo readers with different trend profiles.
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import settings  # noqa: E402
from app.database import Base, SessionLocal, engine, init_db  # noqa: E402
from app.models import ActivityEvent, Post, User, utcnow  # noqa: E402
from app.services.activity import event_uid  # noqa: E402
from app.services.content import import_orbita_reference  # noqa: E402
from app.services.orbita import OrbitaSource  # noqa: E402
from app.services.setup import seed_defaults  # noqa: E402

TOPICS = {
    "tech": {
        "title": "Технологии",
        "keywords": ["нейросеть", "алгоритм", "код", "разработка", "сервер", "данные", "интерфейс", "модель"],
        "titles": [
            "Как нейросети меняют разработку интерфейсов",
            "Алгоритмы рекомендаций: от данных к модели",
            "Инженерная культура: сервер, код и наблюдаемость",
            "Пять инструментов для быстрой разработки",
            "От прототипа модели к продукту",
            "Данные и интерфейс: как не потерять пользователя",
            "Архитектура сервиса для научного эксперимента",
            "Нейросеть в редакции: ограничения и польза",
        ],
    },
    "cinema": {
        "title": "Кино",
        "keywords": ["фильм", "режиссёр", "кадр", "кино", "сценарий", "актёр", "съёмка", "монтаж"],
        "titles": [
            "Как смотреть кино внимательнее: язык кадра",
            "Режиссёр и сценарий: рождение фильма",
            "Монтаж как способ думать о времени",
            "Пять фильмов о медленном взгляде",
            "Актёрская игра: детали, которые замечаешь позже",
            "Съёмка на цифру и плёнку: разница фактур",
            "Кино о городе: улица как персонаж",
            "Как пересматривать фильм и находить новое",
        ],
    },
    "books": {
        "title": "Книги",
        "keywords": ["книга", "чтение", "роман", "библиотека", "текст", "автор", "рассказ", "страница"],
        "titles": [
            "Книги, которые переживают переезды",
            "Чтение без спешки: заметки на полях",
            "Как собрать личную библиотеку",
            "Роман и рассказ: разная длина дыхания",
            "Автор, текст и читатель",
            "Пять книг о привычках чтения",
            "Зачем вести читательский дневник",
            "Библиотека дома: полка как карта памяти",
        ],
    },
    "travel": {
        "title": "Путешествия",
        "keywords": ["путешествие", "маршрут", "город", "поезд", "дорога", "остров", "билет", "вокзал"],
        "titles": [
            "Почему медленные путешествия меняют больше",
            "Маршрут по маленьким городам",
            "Поезд вместо самолёта: дорога как часть пути",
            "Как планировать путешествие без спешки",
            "Остров зимой: тишина и ветер",
            "Билет, вокзал и немного свободы",
            "Городские прогулки: маршрут на один день",
            "Что взять в дорогу: честный список",
        ],
    },
    "health": {
        "title": "Здоровье",
        "keywords": ["сон", "движение", "здоровье", "прогулка", "привычка", "восстановление", "ритм", "дыхание"],
        "titles": [
            "Утро, которое начинается с движения",
            "Сон и восстановление: режим без стресса",
            "Короткая прогулка и ясность мыслей",
            "Привычки здоровья: маленькие шаги",
            "Дыхание и ритм рабочего дня",
            "Как отдыхать, чтобы восстанавливаться",
            "Движение после работы: простой план",
            "Здоровье без подвигов: система и мера",
        ],
    },
    "edu": {
        "title": "Образование",
        "keywords": ["учёба", "знание", "курс", "практика", "задача", "навык", "заметка", "экзамен"],
        "titles": [
            "Учёба без выгорания: система маленьких шагов",
            "Практика и знание: как учиться на задачах",
            "Курс, конспект и заметки",
            "Навык формируется повторением",
            "Как готовиться к экзамену спокойно",
            "Учебный проект как способ понять тему",
            "Заметки, которые помогают думать",
            "Пять правил самостоятельной учёбы",
        ],
    },
    "animals": {
        "title": "Животные",
        "keywords": ["животное", "кот", "собака", "птица", "двор", "парк", "наблюдение", "природа"],
        "titles": [
            "Городские животные: соседи, которых мы не замечаем",
            "Кот на окне: наблюдение за городом",
            "Собака в парке: прогулка и доверие",
            "Птицы во дворе: маленький определитель",
            "Как животные осваивают город",
            "Наблюдение за природой без спешки",
            "Домашний питомец и распорядок дня",
            "Парк утром: кто здесь живёт",
        ],
    },
    "lifestyle": {
        "title": "Лайфстайл",
        "keywords": ["дом", "вечер", "уют", "музыка", "стол", "свет", "привычка", "порядок"],
        "titles": [
            "Уютный вечер без экрана",
            "Дом, свет и немного порядка",
            "Музыка на кухне: плейлист для готовки",
            "Стол у окна: как обустроить рабочее место",
            "Маленькие ритуалы большого дня",
            "Порядок в вещах и ясность в голове",
            "Вечерние привычки для спокойного сна",
            "Дом как место для восстановления",
        ],
    },
}

# trend multiplier by week (10 weeks): rising / stable / falling profiles
USER_PROFILES = {
    2: {
        "login": "read8r",
        "role": "reader",
        "trends": {
            "cinema": ("rise", 0.45, 2.2),
            "tech": ("rise", 0.6, 1.9),
            "books": ("flat", 1.35, 1.25),
            "travel": ("fall", 2.1, 0.35),
            "health": ("flat", 1.0, 0.95),
            "edu": ("rise", 0.7, 1.35),
            "animals": ("low", 0.25, 0.25),
            "lifestyle": ("low", 0.2, 0.2),
        },
    },
    3: {
        "login": "alina",
        "role": "reader",
        "trends": {
            "travel": ("rise", 0.4, 2.1),
            "animals": ("rise", 0.7, 1.6),
            "health": ("rise", 0.65, 1.5),
            "books": ("fall", 1.9, 0.4),
            "cinema": ("flat", 0.9, 0.9),
            "lifestyle": ("flat", 0.8, 1.0),
            "tech": ("low", 0.25, 0.3),
            "edu": ("low", 0.3, 0.3),
        },
    },
}


def _make_post(topic: str, index: int, title: str) -> str:
    info = TOPICS[topic]
    kw = info["keywords"]
    random.seed(f"{topic}-{index}")
    a, b, c, d = random.sample(kw, 4)
    return (
        f"# {title}\n\n"
        f"## {info['title']}\n\n"
        f"Когда речь заходит о теме «{info['title']}», на первый план выходит {a}. "
        f"Мы разбираем, как {b} связан с {c}, и почему {d} меняет привычный взгляд на ситуацию. "
        f"Практика показывает: небольшие наблюдения вокруг {a} помогают лучше понять {b}.\n\n"
        f"Во второй части текста поговорим о том, как {c} и {d} работают вместе. "
        f"Важно не торопиться: {a} раскрывается через детали, а {b} — через регулярность. "
        f"Читателю предлагается проверить это на собственном опыте и сделать заметки.\n\n"
        f"> {info['title']} — это не только факты, но и способ смотреть внимательнее.\n\n"
        f"- Начните с наблюдения за {a}.\n"
        f"- Сравните {b} и {c} в двух разных ситуациях.\n"
        f"- Запишите вывод о {d}.\n\n"
        f"Подробнее о теме: [{info['title']}](https://example.org/{topic}/{index}). "
        f"Материал носит ознакомительный характер и не заменяет консультацию специалиста.\n"
    )


def seed(reset: bool = False, include_orbita: bool = True, with_activity: bool = False) -> None:
    if reset:
        Base.metadata.drop_all(bind=engine)
    init_db()
    with SessionLocal() as db:
        seed_defaults(db)
        existing_demo = db.query(Post).filter(Post.source == "demo").count()
        if existing_demo and not reset:
            print(f"demo posts already exist: {existing_demo}; use --reset")
            return

        orbita_added = 0
        orbita_path = ROOT.parent / "orbita_course_work" / "backend" / "orbita.db"
        if include_orbita and orbita_path.exists():
            result = import_orbita_reference(db, OrbitaSource(str(orbita_path)))
            orbita_added = result["posts_added"]
            print("orbita import:", result)

        # Ensure users exist (Orbita import may already have created ids 1 and 2).
        for uid, login, role in (
            (1, "valin3story", "author"),
            (2, "read8r", "reader"),
            (3, "alina", "reader"),
        ):
            if db.get(User, uid) is None:
                db.add(User(id=uid, login=login, role=role))
        db.flush()

        random.seed(42)
        week_start = datetime(2026, 10, 5, 0, 0, 0)  # Monday, 10 weeks up to 2026-12-13
        post_ids_by_topic: dict[str, list[int]] = {}
        next_id = 101
        for topic, info in TOPICS.items():
            post_ids_by_topic[topic] = []
            for i, title in enumerate(info["titles"]):
                published = datetime(2026, 8, 1 + i, 10, 0, 0) + timedelta(days=TOPICS_ORDER.index(topic) * 2)
                post = Post(
                    id=next_id,
                    author_id=1,
                    title=title,
                    body_md=_make_post(topic, i, title),
                    category=topic,
                    status="published",
                    published_at=published,
                    source="demo",
                )
                db.add(post)
                post_ids_by_topic[topic].append(next_id)
                next_id += 1
        db.flush()

        seen_uids: set[str] = set()
        events = 0

        def add_event(uid: int, pid: int, kind: str, when: datetime) -> None:
            nonlocal events
            fingerprint = event_uid(uid, pid, kind, when)
            if fingerprint in seen_uids:
                return
            seen_uids.add(fingerprint)
            db.add(
                ActivityEvent(
                    user_id=uid,
                    post_id=pid,
                    kind=kind,
                    occurred_at=when,
                    event_uid=fingerprint,
                    created_at=utcnow(),
                )
            )
            events += 1

        for uid, profile in USER_PROFILES.items():
            rnd = random.Random(1000 + uid)
            for topic, (_kind, start, end) in profile["trends"].items():
                pids = post_ids_by_topic[topic]
                used_indices: set[int] = set()
                for week in range(10):
                    frac = week / 9.0
                    multiplier = start + (end - start) * frac
                    # deterministic but varied count: 0-3 base events per week
                    count = int(max(0, round((0.55 + rnd.random() * 0.9) * multiplier)))
                    if multiplier >= 0.8:
                        count = max(count, 1)
                    for _ in range(count):
                        post_idx = rnd.randrange(len(pids))
                        used_indices.add(post_idx)
                        pid = pids[post_idx]
                        day = rnd.randrange(7)
                        hour = rnd.randrange(8, 22)
                        occurred = week_start + timedelta(days=week * 7 + day, hours=hour, minutes=rnd.randrange(60))
                        add_event(uid, pid, "view", occurred)
                        like_prob = 0.18 + 0.35 * frac if end > start else 0.30
                        if rnd.random() < like_prob:
                            add_event(uid, pid, "like", occurred + timedelta(minutes=rnd.randrange(2, 45)))
                # guarantee at least 4 distinct posts per involved topic
                while len(used_indices) < min(4, len(pids)):
                    post_idx = rnd.randrange(len(pids))
                    if post_idx in used_indices:
                        continue
                    used_indices.add(post_idx)
                    pid = pids[post_idx]
                    occurred = week_start + timedelta(days=rnd.randrange(70), hours=rnd.randrange(8, 22))
                    add_event(uid, pid, "view", occurred)
            # Add a few interactions with the real Orbita posts if imported (ids 1..6).
            if orbita_added:
                for j in range(6):
                    occurred = week_start + timedelta(days=(j * 9 + uid) % 70, hours=10 + j)
                    add_event(uid, j + 1, "view", occurred)
                    if j in (0, 1, 2):
                        add_event(uid, j + 1, "like", occurred + timedelta(minutes=7))

        # Optionally add the real likes/bookmarks/comments stored in the Orbita DB.
        # They are read read-only via the same importer used in production-like checks.
        orbita_activity_added = 0
        if include_orbita and orbita_added and with_activity and orbita_path.exists():
            from scripts.import_orbita import _read_activity_from_orbita

            before_events = events
            for uid, pid, kind, when in _read_activity_from_orbita(orbita_path):
                if db.get(User, uid) is None or db.get(Post, pid) is None:
                    continue
                add_event(uid, pid, kind, when)
            orbita_activity_added = events - before_events

        db.commit()
        for uid in USER_PROFILES:
            n_posts = db.query(Post).count()
        print(
            f"seeded: users=3, demo_posts={len(TOPICS) * 8}, orbita_posts={orbita_added}, "
            f"activity_events={events}, total_posts={db.query(Post).count()}"
        )
        if with_activity:
            print(f"orbita activity: added={orbita_activity_added} (likes/bookmarks/comments)")
        for uid in USER_PROFILES:
            n_events = db.query(ActivityEvent).filter(ActivityEvent.user_id == uid).count()
            n_distinct = db.query(ActivityEvent.post_id).filter(ActivityEvent.user_id == uid).distinct().count()
            print(f"user {uid}: events={n_events}, distinct_posts={n_distinct}")


TOPICS_ORDER = list(TOPICS.keys())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="пересоздать таблицы и данные")
    parser.add_argument("--no-orbita", action="store_true", help="не импортировать реальные посты Orbita")
    parser.add_argument(
        "--with-activity",
        action="store_true",
        help="добавить реальные лайки, закладки и комментарии из БД Orbita",
    )
    args = parser.parse_args()
    print(f"DATABASE_URL={settings.database_url}")
    seed(reset=args.reset, include_orbita=not args.no_orbita, with_activity=args.with_activity)


if __name__ == "__main__":
    main()
