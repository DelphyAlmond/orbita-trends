# Интеграция с блог-платформой Orbita

Сервис Orbita Trends спроектирован как отдельный сервис рядом с блогом. Взаимодействие
идёт по HTTPS/REST с API-ключом сервисной учётной записи (в локальной разработке — HTTP
на `127.0.0.1`). Расчётные сервисы не знают о конкретной платформе: всё, что зависит от
блога, сосредоточено в коннекторе `app/services/orbita.py` и зеркале публикаций.

## 1. Источник публикаций — только чтение

`ORBITA_DB_PATH` указывает на SQLite-базу Orbita (`orbita_course_work/backend/orbita.db`).
Коннектор открывает файл в URI-режиме только чтения:

```python
uri = f"{self.path.resolve().as_uri()}?mode=ro"
conn = sqlite3.connect(uri, uri=True, timeout=5)
```

Поддерживаемое отображение полей:

| Orbita (`posts`) | Orbita Trends (`posts`) |
|---|---|
| `id` | `id` |
| `author_id` | `author_id` |
| `title` | `title` |
| `content_text` (или `content_html` → текст) | `body_md` |
| `category` | `category` |
| `published_at` / `created_at` | `published_at` |
| `status` | `status` |

Пользователи: `users.id`, `users.username` → `users.login`, `users.role` → `users.role`.

При поступлении события по новому `post_id`/`user_id` сервис дочитывает запись из
Orbita и сохраняет локальную копию (`source = "orbita"`). В базу Orbita записи
никогда не выполняются.

## 2. Перенос существующих данных

```bash
# Импортировать пользователей и публикации Orbita в локальную БД сервиса
.venv/Scripts/python scripts/import_orbita.py \
  --orbita-db ../orbita_course_work/backend/orbita.db \
  --with-activity
```

`--with-activity` дополнительно переносит:

- `likes` → события `like` с временем `created_at`;
- `bookmarks` → события `view`;
- `comments` → события `view`.

Повторный запуск идемпотентен: дубли отсекаются по `event_uid`.

Текущее состояние базы Orbita: 2 пользователя, 6 публикаций, 3 лайка, 1 закладка,
2 комментария. После импорта с активностью у пользователя `reader` образуется корпус
из 3 публикаций, поэтому прогноз честно вернёт:

```json
{
  "status": "insufficient_data",
  "sufficient": false,
  "reason": "В корпусе 3 публикаций, для устойчивого профиля требуется не менее 30",
  "corpus_size": 3,
  "required_posts": 30
}
```

Это соответствует п. 5.3 ТЗ. Для демонстрации полного цикла
`scripts/seed_demo.py` создаёт 64 синтетические публикации по 8 темам и 10 недель
активности, при этом 6 реальных публикаций Orbita также импортируются и участвуют
в корпусе (итого 70 публикаций в зеркале, 54 в корпусе пользователя 2).

Чтобы в полном демо-цикле участвовали и реальные реакции из БД Orbita, запустите
seed с флагом `--with-activity`:

```bash
.venv/Scripts/python scripts/seed_demo.py --reset --with-activity
```

Тогда к детерминированному набору добавляются 3 лайка, 1 закладка и 2 комментария
из таблиц `likes`, `bookmarks`, `comments` (читаются через `mode=ro`). В текущей
базе это даёт `activity_events=225`, у пользователя 2 — 126 событий, 54 публикации
в корпусе и готовый профиль (8 тем, 3 фактора); за счёт реальных дат активности
меняются интервалы и объяснённая дисперсия по сравнению с базовым seed (219 событий,
0.772 → 0.733). Проверить, что события действительно взялись из Orbita, можно по
выводу seed (`orbita activity: added=6`) и появлению записей с датами
`2026-12-15`/`2026-12-16` в `activity_events`.

## 3. Вызовы API из платформы Orbita

Платформа использует сервисный ключ `TRENDS_API_KEY` и передаёт `X-User-Id`
пользователя, от имени которого выполняется операция.

### 3.1 Отправка события при просмотре/лайке

```python
import httpx

TRENDS_URL = "http://127.0.0.1:8090"
TRENDS_KEY = settings.trends_api_key  # из окружения, не хранить в репозитории

async def send_activity(user_id: int, post_id: int, kind: str, occurred_at: str):
    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.post(
            f"{TRENDS_URL}/api/v1/activity",
            headers={"X-API-Key": TRENDS_KEY, "X-User-Id": str(user_id)},
            json={"user_id": user_id, "post_id": post_id, "type": kind, "occurred_at": occurred_at},
        )
        response.raise_for_status()
        return response.json()  # 202: event_id, duplicate, job_id
```

В бэкенде Orbita вызов удобно выполнить в обработчиках:
- `POST /api/posts/{slug}/like` — после фиксации лайка отправить `type="like"`;
- `GET /api/posts/{slug}` — после успешного открытия отправить `type="view"`.

Отправка асинхронная: код `202` не блокирует ответ Orbita. При недоступности сервиса
рекомендуется логировать ошибку и не откатывать действие пользователя в блоге.

### 3.2 Запрос расчёта профиля

```python
async def refresh_profile(user_id: int, horizon: int | None = None):
    payload = {"user_id": user_id}
    if horizon is not None:
        payload["horizon"] = horizon
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.post(
            f"{TRENDS_URL}/api/v1/forecast",
            headers={"X-API-Key": TRENDS_KEY, "X-User-Id": str(user_id)},
            json=payload,
        )
        r.raise_for_status()
        return r.json()["job_id"]  # далее можно опрашивать /api/v1/jobs/{job_id}
```

### 3.3 Получение портрета и рекомендаций

`GET /api/v1/profile/{user_id}` может вернуть `202` с `job_id` — тогда платформа
показывает «профиль обновляется» и повторяет запрос позже либо опрашивает задание.
`GET /api/v1/topics/{user_id}` отдаёт компактный список тем и весов для подбора
публикаций:

```json
{
  "status": "ready",
  "topics": [
    {"topic_id": 1, "name": "…", "weight": 0.237, "trend_score": 60.8, "direction": "up"}
  ],
  "recommendations": {"topics": [{"topic_id": 1, "name": "…", "weight": 0.237}]}
}
```

Использование в ленте Orbita: при ранжировании публикаций добавить к оценке поста
бонус `sum(weight_topic × similarity_post_to_topic)` по темам из `topics`; для
новых публикаций без готового `post_topics` можно сопоставить ключевые слова темы
из поля `keywords`.

## 4. Администрирование из панели Orbita

Администратор блога использует `TRENDS_ADMIN_KEY`:
- `GET/PUT /api/v1/admin/settings/recipe` — метод, число факторов, вращение,
  коэффициент диверсификации, горизонт и шаг интервалов;
- `GET/PUT /api/v1/admin/settings/variables` и rollback — лингвистические
  переменные, термы и функции принадлежности;
- `GET/POST /api/v1/admin/rule-bases` — версии продукционных правил, активация и
  откат;
- `GET /api/v1/admin/logs`, `/metrics`, `/export/logs.csv` — журнал и метрики.

Страница настроек может быть встроена в существующую админ-панель Orbita; отдельное
клиентское приложение не требуется (п. 3.8 ТЗ).

## 5. Развёртывание рядом с Orbita

Вариант Docker Compose (см. корневой `docker-compose.yml`):

- контейнер `trends` слушает `8090` (внутри `8000`);
- контейнер `db` — PostgreSQL 16;
- если нужно читать файл Orbita напрямую, смонтируйте каталог с `orbita.db` в
  контейнер **только для чтения** и задайте `ORBITA_DB_PATH`, например:

```yaml
services:
  trends:
    volumes:
      - ../orbita_course_work/backend:/orbita:ro
    environment:
      ORBITA_DB_PATH: /orbita/orbita.db
```

Либо импортируйте публикации один раз командой
`docker compose exec trends python scripts/import_orbita.py --orbita-db /orbita/orbita.db`
— дальше сервис работает с локальным зеркалом.

Секреты (`TRENDS_API_KEY`, `TRENDS_ADMIN_KEY`, `POSTGRES_PASSWORD`) задаются через
переменные окружения и не коммитятся в репозиторий.
