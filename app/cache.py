"""Short-lived in-process profile cache keyed by recipe/rule version."""

from __future__ import annotations

import threading
import time
from typing import Any


class ProfileCache:
    def __init__(self, ttl_seconds: int = 60):
        self.ttl = ttl_seconds
        self._data: dict[tuple, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()
        self.version: int = 1  # bumped on recipe/rules/variables change

    def _key(self, user_id: int, model_id: int | None, rule_base_id: int | None) -> tuple:
        return (user_id, model_id, rule_base_id, self.version)

    def get(self, user_id: int, model_id: int | None, rule_base_id: int | None) -> dict[str, Any] | None:
        now = time.monotonic()
        with self._lock:
            item = self._data.get(self._key(user_id, model_id, rule_base_id))
            if not item:
                return None
            expires_at, payload = item
            if expires_at < now:
                self._data.pop(self._key(user_id, model_id, rule_base_id), None)
                return None
            return payload

    def set(
        self,
        user_id: int,
        model_id: int | None,
        rule_base_id: int | None,
        payload: dict[str, Any],
    ) -> None:
        with self._lock:
            self._data[self._key(user_id, model_id, rule_base_id)] = (
                time.monotonic() + self.ttl,
                payload,
            )

    def invalidate_user(self, user_id: int) -> None:
        with self._lock:
            for key in [k for k in self._data if k[0] == user_id]:
                self._data.pop(key, None)

    def invalidate_all(self, bump_version: bool = True) -> None:
        with self._lock:
            self._data.clear()
            if bump_version:
                self.version += 1


profile_cache = ProfileCache()
