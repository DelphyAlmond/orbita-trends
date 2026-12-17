"""Runtime configuration loaded from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Orbita Trends API"
    version: str = "0.1.0"
    environment: str = "development"

    database_url: str = f"sqlite:///{(DATA_DIR / 'trends.db').as_posix()}"

    # Service-to-service authentication (blog platform) and administrator access.
    trends_api_key: str = "orbita-trends-dev-key"
    trends_admin_key: str = "orbita-trends-admin-dev-key"

    rate_limit_per_minute: int = 240

    # Blog storage integration: SQLite file of the Orbita blog, opened read-only.
    orbita_db_path: str = str((BASE_DIR.parent / "orbita_course_work" / "backend" / "orbita.db").resolve())

    worker_enabled: bool = True
    worker_poll_seconds: float = 0.5
    cache_ttl_seconds: int = 60

    min_corpus_posts: int = 30
    max_period_days: int = 365

    # Defaults for the model recipe (used when no active recipe exists yet).
    default_n_factors: int = 3
    default_diversity: float = 0.35
    default_horizon: int = 4
    default_interval_step: str = "week"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
