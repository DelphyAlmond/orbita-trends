# REST API Orbita Trends

Базовый URL локально: `http://127.0.0.1:8090`. Формат — JSON UTF-8.
Интерактивная документация — `/docs` (Swagger UI), `/redoc`.

## Аутентификация и лимиты

| Заголовок | Назначение |
|---|---|
| `X-API-Key` | обязательный ключ: `TRENDS_API_KEY` (сервис) или `TRENDS_ADMIN_KEY` (администратор) |
| `X-User-Id` | идентификатор владельца профиля; обязателен для сервисного ключа на пользовательских операциях |
| `X-Account-Id` | необязательный идентификатор сервисной учётной записи для раздельного лимита частоты |

- Неверный/отсутствующий ключ → `401`.
- Сервисный ключ с чужим или отсутствующим `X-User-Id` → `403`.
- Административный ключ имеет доступ ко всем пользователям и настройкам.
- Превышение `TRENDS_RATE_LIMIT_PER_MINUTE` → `429` с `Retry-After`.
- Администратор настраивает систему, читатель видит только собственный профиль.

## Публичные и сервисные эндпоинты

### GET `/api/v1/health`

Без ключа. Возвращает доступность БД, фонового worker и read-only коннектора Orbita.

### POST `/api/v1/activity`

Принимает событие активности. Ответ `202 Accepted`.

```json
{
  "user_id": 2,
  "post_id": 112,
  "type": "like",
  "occurred_at": "2026-12-12T19:30:00"
}
```

`type`: `view` | `like` | `read` (`read` нормализуется в `view`). `occurred_at`
необязателен (по умолчанию текущее UTC), будущее время отклоняется.

Ответ:

```json
{
  "status": "accepted",
  "event_id": 220,
  "duplicate": false,
  "job_id": 1,
  "status_url": "/api/v1/jobs/1"
}
```

Повтор с теми же `user_id`, `post_id`, `type`, `occurred_at` возвращает тот же
`event_id` с `duplicate: true`, не создавая новую запись и новую задачу.

### POST `/api/v1/forecast`

```json
{"user_id": 2, "horizon": 4}
```

`horizon` — от 1 до 6 интервалов; если не задан, берётся из активного рецепта.
Ответ `202 Accepted`:

```json
{
  "status": "queued",
  "job_id": 2,
  "user_id": 2,
  "horizon": 4,
  "status_url": "/api/v1/jobs/2"
}
```

### GET `/api/v1/jobs/{job_id}`

Статус фоновой задачи: `queued`, `running`, `done`, `failed`. В `result` — краткий
итог (`profile_id`, `run_id`, `status`, `topics`, `corpus_size`, `explained_variance`
или причина `insufficient_data`); в `error` — текст ошибки.

### GET `/api/v1/profile/{user_id}`

- `200` — готовый портрет (`status = "ready"`) или честный отказ
  (`status = "insufficient_data"`, `sufficient = false`, `reason`, `corpus_size`,
  `required_posts`, `period`).
- `202` — профиль ещё не готов или устарел (новое событие/изменение рецепта/правил):

```json
{
  "status": "pending",
  "job_id": 3,
  "status_url": "/api/v1/jobs/3",
  "message": "Профиль рассчитывается в фоновом режиме; повторите запрос позже"
}
```

Структура готового профиля (сокращённо):

```json
{
  "status": "ready",
  "sufficient": true,
  "user_id": 2,
  "run_id": "…",
  "period": {"from": "…", "to": "…", "interval_step": "week", "intervals": ["2026-10-05", "…"]},
  "corpus": {"id": 1, "size": 54, "cleaning_version": "1.1"},
  "model": {"id": 1, "method": "pca", "n_factors": 3, "rotation": "varimax", "diversity": 0.35,
            "horizon": 4, "interval_step": "week", "explained_variance": 0.78, "rule_base_version": 1},
  "metrics": {"corpus_size": 54, "topics_count": 8, "factors_count": 3,
              "explained_variance": 0.78, "intervals_count": 10},
  "topics": [
    {
      "topic_id": 1, "name": "…", "keywords": ["…"], "post_count": 7,
      "weight": 0.237, "stability": 0.03, "trend_score": 60.8, "confidence": 0.45,
      "direction": "up", "slope": 0.053, "projected_change_pct": 13.7,
      "forecast_value": 69.1, "forecast_id": 1, "recent_share": 0.115,
      "factor_loadings": {"F1": 0.0, "F2": 0.0, "F3": 0.93},
      "series": [0.826, 2.591, "…"]
    }
  ],
  "factors": [
    {"id": 1, "code": "F1", "variance_share": 0.325, "interpretation": "…",
     "loadings": {"1": 0.0, "2": 0.147}, "trend_score": 17.9, "confidence": 0.59,
     "dynamics": -1.0, "stability": 0.59, "activity": 1.0}
  ],
  "recommendations": {
    "topics": [{"topic_id": 1, "name": "…", "weight": 0.237}],
    "posts": []
  },
  "stability": 0.334,
  "summary": {"top_topic_id": 1, "top_topic_name": "…", "top_topic_weight": 0.237}
}
```

`topics` отсортированы по `weight` (убывание). `direction`: `up` | `down` |
`stable`. Поле `series` — значения ряда интереса по интервалам `period.intervals`
для построения диаграмм.

### GET `/api/v1/topics/{user_id}`

Перечень тем с весами для рекомендаций платформе блога. Если профиль не готов —
`202` с `job_id`; если данных недостаточно — `200` с `status = "insufficient_data"`
и пустыми списками.

```json
{
  "status": "ready",
  "sufficient": true,
  "user_id": 2,
  "run_id": "…",
  "period": {"from": "…", "to": "…", "interval_step": "week", "intervals": ["…"]},
  "topics": [
    {"topic_id": 1, "name": "…", "keywords": ["…"], "weight": 0.237,
     "stability": 0.03, "trend_score": 60.8, "confidence": 0.45,
     "direction": "up", "projected_change_pct": 13.7}
  ],
  "recommendations": {"topics": [{"topic_id": 1, "name": "…", "weight": 0.237}], "posts": []}
}
```

### GET `/api/v1/profile/{user_id}/report?format=pdf|html`

`format=pdf` (по умолчанию) — `application/pdf` с `Content-Disposition:
attachment; filename="orbita-trends-profile-{user_id}.pdf"`. `format=html` —
HTML-версия отчёта. Содержит период, число публикаций, состав тем, факторы,
рекомендации и описание методики. Если профиль не готов — `409` с причиной.

## Административные эндпоинты

Требуют `X-API-Key = TRENDS_ADMIN_KEY`.

### Рецепт расчёта

`GET /api/v1/admin/settings/recipe` → активный рецепт:

```json
{"id": 1, "method": "pca", "n_factors": 3, "rotation": "varimax",
 "diversity": 0.35, "horizon": 4, "interval_step": "week", "is_active": true,
 "created_at": "2026-12-17T21:41:11"}
```

`PUT /api/v1/admin/settings/recipe` принимает те же поля (кроме `id`, `is_active`,
`created_at`). Создаётся новая версия `factor_models`; предыдущая деактивируется;
кэш профилей сбрасывается; профили помечаются устаревшими и пересчитываются при
следующем запросе. `GET /api/v1/admin/settings/recipe/history` — все версии.

Допустимые значения: `method` = `pca` | `paf`; `n_factors` 1–10; `rotation` =
`none` | `varimax`; `diversity` 0–1; `horizon` 1–6; `interval_step` = `day` |
`week` | `month`.

### Переменные и термы

`GET /api/v1/admin/settings/variables` → `{version, variables:[…]}`.
`PUT` принимает `{"variables":[…]}`; обязательные переменные `growth`, `stability`,
`activity`, `trend_power` (единственная выходная) удалить нельзя. Терм: `name`,
`mf_type` (`tri` — 3 параметра, `trap` — 4 неубывающих параметра в диапазоне
переменной). Каждое изменение создаёт снимок в `config_versions`.

- `GET /api/v1/admin/settings/variables/history` — версии настроек.
- `POST /api/v1/admin/settings/variables/rollback/{version_id}` — откат к снимку
  (создаётся новая версия с `rolled_back_to`).

### База правил

- `GET /api/v1/admin/rule-bases` — все версии (новые сверху).
- `POST /api/v1/admin/rule-bases` — новая версия:

```json
{
  "name": "База правил v2",
  "activate": true,
  "rules": [
    {"antecedent": "growth=рост AND stability=высокая", "consequent": "trend_power=сильный", "weight": 0.95}
  ]
}
```

Условия разделяются `AND`; формат `переменная=терм`. Неизвестные переменные/термы
отклоняются с `422`. `activate=true` делает версию активной.
- `POST /api/v1/admin/rule-bases/{id}/activate` — активация версии.
- `POST /api/v1/admin/rule-bases/{id}/rollback` — синоним активации предыдущей
  версии (в журнал пишется `rule_base_rollback`).

При изменении правил кэш профилей сбрасывается, а актуальные профили
пересчитываются при следующем запросе.

### Журнал, CSV, метрики

- `GET /api/v1/admin/logs?limit=100&level=info|warning|error` — журнал событий:
  `activity_accepted`, `activity_duplicate`, `corpus_built`, `corpus_reused`,
  `topics_built`, `forecast_built`, `forecast_insufficient`, `job_failed`,
  `settings_changed`, `settings_rollback`, `variables_changed`, `rules_changed`,
  `rule_base_activated`, `rule_base_rollback`.
- `GET /api/v1/admin/export/logs.csv?limit=500` — CSV (`;`, UTF-8 BOM) для Excel.
- `GET /api/v1/admin/metrics` — счётчики профилей, прогнозов, очередей и метрики
  последнего готового профиля (объём корпуса, число тем, объяснённая дисперсия).

## Коды ошибок

| Код | Ситуация |
|---|---|
| 401 | нет/неверный `X-API-Key` |
| 403 | сервисный ключ обращается к чужому профилю; сервисный ключ в admin-эндпоинте |
| 404 | пользователь/публикация/задание/версия не найдены |
| 409 | запрошен отчёт при отсутствии готового профиля |
| 422 | ошибка валидации тела запроса, правила или настроек |
| 429 | превышен лимит запросов сервисной учётной записи |
| 500 | внутренняя ошибка (подробности в журнале и логах) |
