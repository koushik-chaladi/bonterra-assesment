"""Pydantic validation independent from MCP wire serialization."""
from __future__ import annotations
import re
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class Keyed(StrictModel):
    idempotency_key: str = Field(min_length=16, max_length=128)

    @field_validator('idempotency_key')
    @classmethod
    def verify_key(cls, value: str) -> str:
        if not re.fullmatch(r'[!-~]{16,128}', value):
            raise ValueError('must be 16-128 printable non-whitespace ASCII characters')
        return value

class CreateRequest(Keyed):
    participant_id: str = Field(min_length=1, max_length=100)
    fund_id: str = Field(min_length=1, max_length=100)
    purpose: str = Field(min_length=1, max_length=500)
    amount_cents: StrictInt = Field(gt=0, le=9_000_000_000_000_000)

    @field_validator('purpose')
    @classmethod
    def check_purpose(cls, purpose: str) -> str:
        if not purpose.strip():
            raise ValueError('purpose cannot be blank')
        return purpose.strip()

class RequestAction(Keyed):
    request_id: str = Field(min_length=1, max_length=100)

class ListPage(StrictModel):
    limit: StrictInt = Field(default=20, ge=1, le=50)
    cursor: str | None = Field(default=None, max_length=1500)

class ListRequests(ListPage):
    participant_id: str | None = Field(default=None, min_length=1, max_length=100)
    fund_id: str | None = Field(default=None, min_length=1, max_length=100)
    status: Literal['PENDING', 'APPROVED', 'REJECTED', 'PAID'] | None = None

COMMAND_MODELS = {
    'create_request': CreateRequest,
    'approve_request': RequestAction,
    'reject_request': RequestAction,
    'record_payment': RequestAction,
}


class ToolError(StrictModel):
    code: Literal[
        'ALREADY_PAID', 'FORBIDDEN', 'IDEMPOTENCY_CONFLICT',
        'INSUFFICIENT_FUNDS', 'INTERNAL_ERROR', 'INVALID_TRANSITION',
        'NOT_FOUND', 'RATE_LIMITED', 'TEMPORARILY_UNAVAILABLE',
        'UNAUTHENTICATED', 'VALIDATION_ERROR'
    ]
    message: str
    retryable: bool
    retry_after_seconds: int | None = None

class ToolResponse(StrictModel):
    ok: bool
    data: dict[str, Any] | None
    error: ToolError | None
