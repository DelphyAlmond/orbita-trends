"""Domain exceptions mapped to HTTP responses."""

from __future__ import annotations


class TrendsError(Exception):
    """Base error."""


class NotFoundError(TrendsError):
    pass


class InsufficientData(TrendsError):
    """Raised when corpus/period structure is insufficient for a stable profile."""

    def __init__(self, reason: str, *, corpus_size: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.corpus_size = corpus_size


class ValidationError(TrendsError):
    pass


class NoActivityError(TrendsError):
    pass
