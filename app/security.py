"""API-key authentication, user scope checks and in-process rate limiting."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Literal

from fastapi import Depends, Header, HTTPException, Request, status

from .config import settings


@dataclass(frozen=True)
class AuthContext:
    role: Literal["service", "admin"]
    account_id: str
    header_user_id: int | None


class SlidingWindowRateLimiter:
    """Application-level rate limiter keyed by service account identifier."""

    def __init__(self, limit_per_minute: int, window_seconds: float = 60.0):
        self.limit = limit_per_minute
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, account_id: str) -> tuple[bool, float]:
        now = time.monotonic()
        with self._lock:
            q = self._hits[account_id]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                retry_after = max(1.0, self.window - (now - q[0]))
                return False, retry_after
            q.append(now)
            return True, 0.0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter(settings.rate_limit_per_minute)


def _build_auth(
    x_api_key: str | None,
    x_user_id: str | None,
    x_account_id: str | None,
    request: Request,
) -> AuthContext:
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется заголовок X-API-Key сервисной или административной учётной записи",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    if x_api_key == settings.trends_admin_key:
        role: Literal["service", "admin"] = "admin"
    elif x_api_key == settings.trends_api_key:
        role = "service"
    else:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный API-ключ")

    header_user_id: int | None = None
    if x_user_id:
        try:
            header_user_id = int(x_user_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="X-User-Id должен быть целым числом"
            ) from None

    account_id = x_account_id or f"{role}:{x_api_key[:8]}"
    ok, retry_after = rate_limiter.check(account_id)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Превышен лимит запросов сервисной учётной записи",
            headers={"Retry-After": str(int(retry_after) + 1)},
        )
    request.state.account_id = account_id
    return AuthContext(role=role, account_id=account_id, header_user_id=header_user_id)


def get_auth(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_account_id: str | None = Header(default=None, alias="X-Account-Id"),
) -> AuthContext:
    return _build_auth(x_api_key, x_user_id, x_account_id, request)


def require_admin(auth: AuthContext = Depends(get_auth)) -> AuthContext:
    if auth.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Действие доступно только администратору блога",
        )
    return auth


def ensure_user_scope(auth: AuthContext, user_id: int) -> None:
    """A reader/service may access only the profile of the user in X-User-Id."""
    if auth.role == "admin":
        return
    if auth.header_user_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Для доступа к профилю передайте X-User-Id владельца профиля",
        )
    if auth.header_user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Пользователь может видеть только собственный профиль",
        )
