# Orbita Trends — прогнозирование персональных тематических трендов

Отдельный сервис к блог-платформе **Orbita**, реализующий систему прогнозирования
тематических трендов интересов читателя на основе факторного анализа и аппарата
нечёткой логики. Проект выполнен по ТЗ «Разработка системы прогнозирования
тематических трендов на основе факторного анализа и аппарата нечёткой логики»
(файлы ТЗ и комплект диаграмм приложены в `docs/source/` и `docs/diagrams/`).

Сервис встраивается рядом с блогом: читает публикации Orbita из SQLite-базы блога
**только на чтение**, принимает события просмотров/лайков по REST API, строит
персональный корпус, выделяет темы, считает ряды интереса, факторную модель,
нечёткий вывод Мамдани и отдаёт портрет интересов, темы с весами, рекомендации и
PDF/HTML-отчёт.

> Репозиторий поставлен **без тестов** (по требованию заказчика). Работоспособность
> подтверждается сквозным демо-сценарием `scripts/demo_scenario.py`, артефакты
> которого лежат в `docs/` (`demo-output.json`, `demo-profile.pdf`,
> `demo-profile.html`, `demo-admin-metrics.json`, `demo-logs.csv`).

## Быстрый старт (локальный режим, SQLite)

```bash
cd orbita_trends
uv venv .venv --python 3.12
uv pip install -r requirements.txt --python .venv/Scripts/python.exe
cp .env.example .env          # при необходимости отредактируйте ORBITA_DB_PATH

# 1. Демонстрационные данные: 64 синтетических поста + 20 реальных постов Orbita + 10 недель активности
.venv/Scripts/python scripts/seed_demo.py --reset

# 2. Запуск API и фонового обработчика заданий
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8090

# 3. В другом терминале — сквозной сценарий: активность → корпус → прогноз → отчёт
.venv/Scripts/python scripts/demo_scenario.py --base-url http://127.0.0.1:8090 --user-id 2 --horizon 4
```

Swagger UI: `http://127.0.0.1:8090/docs`.

## Запуск в Docker с PostgreSQL 16

```bash
cp .env.example .env
docker compose up -d --build
curl http://127.0.0.1:8090/api/v1/health
```

`docker-compose.yml` поднимает `postgres:16-alpine` и контейнер приложения
(`python:3.11-slim`, FastAPI + Uvicorn). Миграции схемы выполняются Alembic при
старте контейнера (`alembic upgrade head`). Секреты и ключи передаются через
переменные окружения, в репозитории их нет.

## Ключевые возможности

- Приём событий активности `view`/`like` с проверкой ссылок на пользователя и
  публикацию, идемпотентностью (SHA-256 от `user_id|post_id|kind|occurred_at`) и
  кодом `202 Accepted`.
- Очистка markdown/HTML, удаление стоп-слов и служебных токенов, токенизация и
  лемматизация `pymorphy3`; версия правил очистки (`CLEANING_VERSION`) входит в
  корпус и не искажает ранее построенные корпуса.
- Персональный корпус за период от 1 недели до года; при числе публикаций меньше
  30 возвращается признак `insufficient_data` вместо прогноза.
- Тематический анализ: TF-IDF + KMeans, не менее трёх публикаций на тему, малые
  кластеры объединяются с ближайшими устойчивыми; веса публикаций — косинусная
  близость к центру темы.
- Ряды интереса «тема × интервал» с настраиваемым шагом (`day`/`week`/`month`).
- Факторный анализ: PCA или principal axis factoring, вращение Varimax/none,
  доли объяснённой дисперсии, факторные нагрузки и оценки.
- Нечёткий вывод: лингвистические переменные «динамика», «устойчивость»,
  «интенсивность» → «сила тренда», треугольные и трапециевидные функции
  принадлежности, продукционные правила с весами, алгоритм Мамдани,
  дефаззификация центром тяжести, степень уверенности.
- Коэффициент диверсификации снижает вес темы, доминирующей в последних
  интервалах.
- Портрет интересов: темы с весами, устойчивостью, силой тренда, уверенностью,
  направлением и прогнозом изменения на горизонт 1–6 интервалов.
- Рекомендации платформе: перечень тем и весов; PDF- и HTML-отчёт пользователя.
- Администрирование: рецепт расчёта, лингвистические переменные и термы,
  версионируемая база правил с откатом, журнал событий, CSV-выгрузка, метрики.
- Внутренние механизмы без внешних брокеров/кэшей: очередь заданий в таблице
  `background_jobs`, кэш профилей в памяти с привязкой к версии рецепта,
  блокировка пересчёта пользователя через `pg_advisory_lock`, ограничение частоты
  запросов по идентификатору сервисной учётной записи.

## Архитектура

Логические сервисы ТЗ реализованы как изолированные модули `app/services/` с
чистыми функциями и собственными контрактами; они развёрнуты одним сервисом
(требование п. 3.8 ТЗ) и могут быть вынесены в отдельные контейнеры без
изменения расчётного кода:

| Сервис ТЗ | Модуль | Назначение |
|---|---|---|
| Приём активности | `services/activity.py`, `routers/public.py` | валидация, идемпотентность, запись событий, постановка задачи |
| Подготовка текста | `services/text_prep.py`, `services/corpus.py`, `services/orbita.py` | чтение текстов Orbita (read-only), очистка, лемматизация, корпус |
| Тематический анализ | `services/topics.py` | TF-IDF + KMeans, темы, веса, ряды интереса |
| Факторный анализ | `services/factor_analysis.py` | PCA/PAF, Varimax, нагрузки, дисперсия |
| Нечёткий вывод | `services/fuzzy_engine.py` | термы, правила, Мамдани, центр тяжести, уверенность |
| Визуализация и отчётность | `services/reporting.py`, `templates/report.html` | данные рядов, HTML/PDF-отчёт, рекомендации |
| Администрирование | `services/admin.py`, `routers/admin.py` | рецепт, переменные/термы, правила, журнал |
| Фоновая обработка | `services/jobs.py` | очередь `background_jobs`, worker, восстановление после перезапуска |
| Интеграция с Orbita | `services/orbita.py`, `services/content.py`, `scripts/import_orbita.py` | чтение SQLite блога в режиме `mode=ro`, импорт постов/пользователей/активности |

Подробнее: [`docs/architecture.md`](docs/architecture.md), [`docs/api.md`](docs/api.md),
[`docs/orbita-integration.md`](docs/orbita-integration.md).

## REST API (основное)

Все служебные запросы требуют заголовок `X-API-Key`. Сервисный ключ
(`TRENDS_API_KEY`, по умолчанию `orbita-trends-dev-key`) используется платформой
блога и передаёт `X-User-Id` владельца профиля; административный ключ
(`TRENDS_ADMIN_KEY`, по умолчанию `orbita-trends-admin-dev-key`) даёт доступ к
настройкам и профилям всех пользователей.

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/v1/health` | доступность сервиса и источник Orbita (без ключа) |
| POST | `/api/v1/activity` | событие активности, `202`; повтор не создаёт дубль |
| POST | `/api/v1/forecast` | постановка расчёта профиля, `202` |
| GET | `/api/v1/jobs/{job_id}` | статус и результат фонового задания |
| GET | `/api/v1/profile/{user_id}` | портрет интересов; `202` и `job_id`, пока не готов |
| GET | `/api/v1/topics/{user_id}` | темы, веса и рекомендации платформе |
| GET | `/api/v1/profile/{user_id}/report?format=pdf\|html` | PDF/HTML-отчёт пользователя |
| GET/PUT | `/api/v1/admin/settings/recipe` | рецепт расчёта |
| GET/PUT | `/api/v1/admin/settings/variables` | лингвистические переменные и термы |
| GET | `/api/v1/admin/settings/variables/history` | версии настроек переменных |
| POST | `/api/v1/admin/settings/variables/rollback/{version_id}` | откат переменных |
| GET/POST | `/api/v1/admin/rule-bases` | список/создание версии базы правил |
| POST | `/api/v1/admin/rule-bases/{id}/activate` (и `/rollback`) | активация/откат версии правил |
| GET | `/api/v1/admin/logs` | журнал событий |
| GET | `/api/v1/admin/export/logs.csv` | служебная выгрузка CSV |
| GET | `/api/v1/admin/metrics` | метрики расчётов |

Пример сквозного сценария:

```bash
KEY=orbita-trends-dev-key
BASE=http://127.0.0.1:8090

curl -X POST "$BASE/api/v1/activity" -H "X-API-Key: $KEY" -H "X-User-Id: 2" \
  -H "Content-Type: application/json" \
  -d '{"user_id":2,"post_id":112,"type":"like","occurred_at":"2026-12-12T19:30:00"}'

curl -X POST "$BASE/api/v1/forecast" -H "X-API-Key: $KEY" -H "X-User-Id: 2" \
  -H "Content-Type: application/json" -d '{"user_id":2,"horizon":4}'

curl "$BASE/api/v1/profile/2" -H "X-API-Key: $KEY" -H "X-User-Id: 2"
curl "$BASE/api/v1/profile/2/report?format=pdf" -H "X-API-Key: $KEY" -H "X-User-Id: 2" -o profile.pdf
```

## Адаптация под текущую блог-платформу Orbita

- `ORBITA_DB_PATH` указывает на `orbita_course_work/backend/orbita.db`. Коннектор
  `OrbitaSource` открывает файл через SQLite URI `file:...?mode=ro` и не выполняет
  записи в базу блога.
- При первом обращении к `post_id`/`user_id`, отсутствующему в локальном зеркале,
  сервис подтягивает запись из Orbita и сохраняет локальную копию (`posts.source =
  'orbita'`).
- `scripts/import_orbita.py --with-activity` переносит пользователей, публикации и
  существующие лайки/закладки/комментарии Orbita в локальную БД сервиса.
- Если реальных данных мало (в текущей базе Orbita 20 публикаций, но у отдельного
  пользователя их меньше 30), прогноз честно
  возвращает `insufficient_data` с указанием нехватки корпуса; для демонстрации
  `scripts/seed_demo.py --reset --with-activity` добавляет 64 тематических поста,
  сохраняет 20 реальных постов Orbita и переносит реальные лайки, закладки и
  комментарии из `orbita.db` (в текущем seed Orbita — 80 событий: 32 лайка,
  24 закладки, 24 комментария; всего 299 событий, у пользователя 2 — 132).
  Без флага `--with-activity` генерируется 219 событий на 84 публикациях.
- Результат для Orbita — `recommendations.topics` (темы и веса) и
  `recommendations.topics` в `GET /api/v1/topics/{user_id}`; платформа использует
  их для подбора публикаций.

## Данные и миграции

- 16 сущностей предметной области из ER-диаграммы (`users`, `posts`,
  `activity_events`, `corpora`, `corpus_posts`, `topics`, `post_topics`,
  `topic_series`, `factor_models`, `factors`, `ling_vars`, `terms`, `rule_bases`,
  `rules`, `forecasts`, `interest_profiles`) + служебные `background_jobs`,
  `event_log`, `config_versions`.
- Миграция: `migrations/versions/b70a72c8abdd_initial_schema.py` (Alembic).
- Локально допускается SQLite для разработки; продуктовый режим — PostgreSQL 16.

## Переменные окружения

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `DATABASE_URL` | строка подключения SQLAlchemy | `sqlite:///./data/trends.db` |
| `TRENDS_API_KEY` | ключ сервисной учётной записи | `orbita-trends-dev-key` |
| `TRENDS_ADMIN_KEY` | ключ администратора | `orbita-trends-admin-dev-key` |
| `ORBITA_DB_PATH` | путь к SQLite-базе Orbita (read-only) | `../orbita_course_work/backend/orbita.db` |
| `TRENDS_RATE_LIMIT_PER_MINUTE` | лимит запросов на сервисный аккаунт | `240` |
| `TRENDS_WORKER_ENABLED` | запускать фоновый worker | `true` |
| `TRENDS_MIN_CORPUS_POSTS` | минимум публикаций для профиля | `30` |
| `TRENDS_MAX_PERIOD_DAYS` | максимум глубины периода | `365` |

## Документация

- [`docs/architecture.md`](docs/architecture.md) — архитектура, этапы расчёта, алгоритмы.
- [`docs/api.md`](docs/api.md) — контракты REST API и примеры.
- [`docs/orbita-integration.md`](docs/orbita-integration.md) — подключение к Orbita.
- [`docs/verification.md`](docs/verification.md) — результаты сквозной проверки и демо.
- `docs/source/` — исходные ТЗ и комплект диаграмм; `docs/diagrams/` — диаграммы.
- `docs/demo-output.json`, `docs/demo-profile.pdf`, `docs/demo-profile.html`,
  `docs/demo-topics.json`, `docs/demo-admin-metrics.json`, `docs/demo-logs.csv` —
  артефакты последнего демо-прогона.
