"""Stable error codes exposed by MCP; internal details are never leaked."""
from __future__ import annotations
from dataclasses import dataclass

@dataclass
class DomainError(Exception):
    code: str
    message: str
    retryable: bool = False
    retry_after_seconds: int | None = None

    def __str__(self) -> str:
        return self.message


def fail(code: str, message: str, *, retryable: bool = False) -> DomainError:
    return DomainError(code, message, retryable)


def success(data: dict) -> dict:
    return {"ok": True, "data": data, "error": None}


def error_result(exc: DomainError) -> dict:
    error = {"code": exc.code, "message": exc.message, "retryable": exc.retryable}
    if exc.retry_after_seconds is not None:
        error["retry_after_seconds"] = exc.retry_after_seconds
    return {"ok": False, "data": None, "error": error}
