# Проверка работоспособности (сквозной сценарий)

Проверка выполнена на локальной SQLite-БД после `scripts/seed_demo.py --reset`
(64 синтетических + 6 реальных публикаций Orbita, 70 публикаций в зеркале,
10 недель активности для пользователей 2 и 3).

## 1. Сквозной сценарий `scripts/demo_scenario.py`

| Шаг | Запрос | Результат |
|---|---|---|
| Доступность | `GET /api/v1/health` | `200`, `status=ok`, `orbita_source.available=true`, `read_only=true` |
| Событие активности | `POST /api/v1/activity` `{user_id:2, post_id:112, type:"like", occurred_at:"2026-12-12T19:30:00"}` | `202`, `event_id=220`, `duplicate=false`, `job_id=1` |
| Идемпотентность | повтор того же события | `202`, `event_id=220`, `duplicate=true`, без новой задачи |
| Корпус | `GET /api/v1/jobs/1` | `done`: `corpus_id=1`, `size=54`, период `2026-10-05T08:13:00` — `2026-12-12T20:00:00`, `cleaning_version=1.1` |
| Запрос прогноза | `POST /api/v1/forecast` `{user_id:2, horizon:4}` | `202`, `job_id=2` |
| Расчёт | `GET /api/v1/jobs/2` | `done`: `status=ready`, `profile_id=1`, `topics=8`, `factors=3`, `corpus_size=54`, `explained_variance=0.772` |
| Портрет | `GET /api/v1/profile/2` | `200`, `status=ready`, `sufficient=true` |
| Темы | `GET /api/v1/topics/2` | `200`, 8 тем, `recommendations.topics` |
| PDF-отчёт | `GET /api/v1/profile/2/report?format=pdf` | `200`, `application/pdf`, 54,7 КБ, 2 страницы, кириллица корректна |
| HTML-отчёт | `GET /api/v1/profile/2/report?format=html` | `200`, `text/html`, 8,1 КБ |
| Метрики | `GET /api/v1/admin/metrics` | `200`: `profiles_total=1`, `profiles_ready=1`, `forecasts_total=8`, `jobs_failed=0` |
| Журнал | `GET /api/v1/admin/logs?limit=30` | `200`, 6 записей |
| CSV | `GET /api/v1/admin/export/logs.csv?limit=100` | `200`, `text/csv`, UTF-8 BOM |

### Портрет пользователя 2 (фрагмент)

Период: 10 недель (`2026-10-05` — `2026-12-07`, шаг `week`, 10 интервалов).
Модель: `pca`, 3 фактора, `varimax`, `diversity=0.35`, горизонт 4, объяснённая
дисперсия `0.772`, устойчивость профиля `0.3286`.

| Тема | Вес | Тренд | Увер. | Устойч. | Напр. | Δ, % |
|---|---:|---:|---:|---:|---|---:|
| Животные: животное, парк, кот | 0.208 | 71.6 | 0.85 | 0.35 | рост | +134.0 |
| Книги: книга, рассказ, автор | 0.183 | 62.6 | 0.79 | 0.22 | снижение | -42.7 |
| Технологии: технология, нейросеть, сервер | 0.148 | 49.1 | 0.73 | 0.66 | рост | +110.8 |
| Образование: образование, экзамен, курс | 0.127 | 40.0 | 0.57 | 0.03 | рост | +13.7 |
| Кино: кино, фильм, кадр | 0.095 | 22.0 | 0.52 | 0.45 | рост | +92.4 |
| Здоровье: здоровье, сон, восстановление | 0.090 | 28.5 | 0.62 | 0.18 | снижение | -39.4 |
| Путешествия: путешествие, маршрут, поезд | 0.078 | 25.5 | 0.58 | 0.65 | снижение | -84.1 |
| Лайфстайл: лайфстайл, уют, порядок | 0.072 | 23.8 | 0.44 | 0.07 | рост | +45.9 |

Факторы: F1 (доля 0.319, тренд 17.9), F2 (0.277, 76.2, уверенность 0.88),
F3 (0.176, 18.5). Пользователь 3 (другой профиль активности) также получает
готовый портрет: 8 тем, 3 фактора, корпус 52 публикации, объяснённая дисперсия
≈0.74.

## 2. Проверка администрирования и разграничения доступа

| Проверка | Результат |
|---|---|
| Запрос без `X-API-Key` | `401` |
| Сервисный ключ с `X-User-Id: 3` на `/profile/2` | `403` |
| `GET /api/v1/admin/settings/recipe` | `200`, активный рецепт `id=1` |
| `PUT /api/v1/admin/settings/recipe` (`n_factors=4`, `diversity=0.5`, `horizon=3`) | `200`, создан рецепт `id=2` |
| `GET /api/v1/profile/2` после смены рецепта | `202`, `status=pending`, `job_id` |
| Фоновый пересчёт | `done`: профиль `status=ready`, `model.id=2`, `n_factors=4`, дисперсия `0.8712` |
| Повторный `GET /api/v1/profile/2` | `200`, новый портрет |
| `GET /api/v1/admin/settings/variables/history` | версия 1 |
| `PUT /api/v1/admin/settings/variables` (изменено имя `growth`) | версия 3, изменение отражено |
| `POST /api/v1/admin/settings/variables/rollback/{version_id}` | `200`, `rolled_back_to=1`, имя восстановлено |
| `POST /api/v1/admin/rule-bases` (2 правила) | `201`, версия 2, `is_active=true` |
| `POST /api/v1/admin/rule-bases/1/rollback` | `200`, активна версия 1, событие `rule_base_rollback` |
| `POST /api/v1/admin/rule-bases` с неизвестным термом | `422` с указанием правила и терма |
| Журнал после действий | содержит `settings_changed`, `variables_changed`, `settings_rollback`, `rules_changed`, `rule_base_rollback`, `forecast_built`, `topics_built`, `corpus_built` |

## 3. Проверка интеграции с реальной базой Orbita

На отдельной временной БД (`scripts/import_orbita.py --with-activity` из
`orbita_course_work/backend/orbita.db`):

- импортировано 2 пользователя, 6 публикаций, 6 событий активности (лайки,
  закладки, комментарии);
- у пользователя 2 корпус содержит 3 публикации;
- `run_forecast` вернул `status=insufficient_data`, `sufficient=false`,
  `reason="В корпусе 3 публикаций, для устойчивого профиля требуется не менее 30"`,
  `corpus_size=3`, `required_posts=30`.

Это подтверждает корректную обработку недостаточного объёма данных по п. 5.3 ТЗ и
чтение базы блога без записи в неё.

## 4. Дополнительные проверки

- `run_factor_analysis`: протестированы комбинации `pca`/`paf` ×
  `none`/`varimax`; размерности нагрузок и оценок совпадают, доли дисперсии
  положительны и в сумме < 1 (например, 0.709 для PCA с 2 факторами).
- Alembic: `alembic revision --autogenerate` создан
  `migrations/versions/b70a72c8abdd_initial_schema.py`;
  `alembic upgrade head` на пустой БД создаёт 20 таблиц (16 доменных + 3 служебные
  + `alembic_version`).
- `docker compose config` — валидная конфигурация (PostgreSQL 16 + сервис
  `trends` с read-only монтированием каталога Orbita).
- PDF: открыт через PyMuPDF, 2 страницы, текст на кириллице извлекается и
  отображается корректно; таблицы не обрезаны.

## 5. Демонстрация зависимости от данных БД Orbita

Проверено 21.12.2026 на текущей `orbita_course_work/backend/orbita.db`
(2 пользователя, 6 публикаций, 3 лайка, 1 закладка, 2 комментария).

### 5.1. Только реальные данные

```bash
rm -f data/real_only.db*
DATABASE_URL=sqlite:///./data/real_only.db \
ORBITA_DB_PATH=../orbita_course_work/backend/orbita.db \
.venv/Scripts/python.exe scripts/import_orbita.py --with-activity
```

Вывод: `users_added=2`, `posts_added=6`, `activity: added=6, skipped=0`
(3 события `like`, 3 — `view`: закладка и комментарии). При расчёте профиля
пользователя 2:

- корпус — 3 публикации;
- результат — `insufficient_data`, `sufficient=false`,
  причина «В корпусе 3 публикаций, для устойчивого профиля требуется не менее 30».

Это показывает, что сервис читает реальные публикации и реакции из `orbita.db`, не
подменяет их и честно отказывается строить профиль при нехватке корпуса.

### 5.2. Полный цикл с реальными реакциями

```bash
rm -f data/trends_demo.db*
DATABASE_URL=sqlite:///./data/trends_demo.db \
ORBITA_DB_PATH=../orbita_course_work/backend/orbita.db \
.venv/Scripts/python.exe scripts/seed_demo.py --reset --with-activity
```

Контрольный вывод:

```text
orbita import: {'users_added': 2, 'posts_added': 6, ...}
seeded: users=3, demo_posts=64, orbita_posts=6, activity_events=225, total_posts=70
orbita activity: added=6 (likes/bookmarks/comments)
user 2: events=126, distinct_posts=54
```

После seed профиль пользователя 2 готов: 8 тем, 3 фактора, 54 публикации в
корпусе; за счёт реальных дат активности объяснённая дисперсия равна 0.7331
(в базовом seed без реальных реакций — 0.772). Это количественное подтверждение
зависимости расчёта от сохранённых в БД лайков, закладок и комментариев.

### 5.3. Новый лайк в БД меняет профиль

Чтобы не менять реальную базу блога, действия выполняются на её копии:

```bash
cp ../orbita_course_work/backend/orbita.db data/orbita_demo.db
sqlite3 data/orbita_demo.db \
  "INSERT INTO likes(user_id, post_id, created_at) VALUES (2, 4, '2026-12-21 12:00:00');"
DATABASE_URL=sqlite:///./data/trends_demo.db \
  .venv/Scripts/python.exe scripts/import_orbita.py \
  --orbita-db data/orbita_demo.db --with-activity
```

Импорт печатает `activity: added=1, skipped=6`; `import_orbita.py` читает `likes`
в режиме `mode=ro` и создаёт событие `like` (вес 2.2 против 1.0 у `view`).
Следующий `GET /api/v1/profile/2` определяет, что профиль устарел из-за нового
события, возвращает `202` и пересчитывает профиль фоновой задачей; меняются
отпечаток корпуса и метрики профиля.

## 6. Артефакты

| Файл | Содержимое |
|---|---|
| `docs/demo-output.json` | полный JSON портрета интересов пользователя 2 |
| `docs/demo-topics.json` | ответ `/api/v1/topics/2` |
| `docs/demo-profile.pdf` | PDF-отчёт пользователя |
| `docs/demo-profile.html` | HTML-отчёт пользователя |
| `docs/demo-admin-metrics.json` | служебные метрики |
| `docs/demo-logs.csv` | выгрузка журнала |
