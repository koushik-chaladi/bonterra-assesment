"""Standalone reference SQLite rate limiter for the local MCP MVP.

Atomic across processes that share one SQLite database file. This is not an HTTP
production distributed rate limiter: use Redis for separate hosts/replicas.
"""

from __future__ import annotations

import math
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal


Kind = Literal["read", "write"]


@dataclass(frozen=True)
class RatePolicy:
    actor_read: int = 60
    actor_write: int = 12
    tenant_read: int = 300
    tenant_write: int = 60
    global_read: int = 1000
    global_write: int = 1000
    window_seconds: int = 60

    def __post_init__(self) -> None:
        if self.window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        for name in (
            "actor_read", "actor_write", "tenant_read", "tenant_write",
            "global_read", "global_write",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")


class RateLimitExceeded(Exception):
    code = "RATE_LIMITED"

    def __init__(self, retry_after_seconds: int, exceeded_scope: str):
        self.retry_after_seconds = retry_after_seconds
        self.exceeded_scope = exceeded_scope
        super().__init__(
            f"Rate limit exceeded: {exceeded_scope}; retry after "
            f"{retry_after_seconds} seconds"
        )


class SQLiteFixedWindowRateLimiter:
    def __init__(
        self,
        db_path: str | Path,
        policy: RatePolicy | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.db_path = str(db_path)
        self.policy = policy or RatePolicy()
        self.clock = clock or time.time

    def _connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5, isolation_level=None)
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def initialize(self) -> None:
        """Used by explicit setup, never as a reset on normal server startup."""
        conn = self._connection()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS rate_limit_counters (
                scope_type TEXT NOT NULL CHECK
                    (scope_type IN ('actor','tenant','global')),
                scope_id TEXT NOT NULL,
                bucket_name TEXT NOT NULL CHECK
                    (bucket_name IN ('read','write')),
                window_start_epoch INTEGER NOT NULL,
                request_count INTEGER NOT NULL CHECK(request_count >= 0),
                PRIMARY KEY(scope_type,scope_id,bucket_name,window_start_epoch)
                )"""
            )
        finally:
            conn.close()

    def allow(self, *, actor_id: str, tenant_id: str, kind: Kind) -> None:
        """Atomically consume all 3 quota buckets or none; raise when blocked.

        Call after server-side identity resolution, before any business operation.
        If the database is unavailable, propagate the error (fail closed).
        """
        if not actor_id or not tenant_id:
            raise ValueError("Trusted actor_id and tenant_id are required")
        if kind not in ("read", "write"):
            raise ValueError("kind must be 'read' or 'write'")

        now = self.clock()
        window = self.policy.window_seconds
        window_start = math.floor(now / window) * window
        quotas = [
            ("actor", f"{tenant_id}:{actor_id}", getattr(self.policy, f"actor_{kind}")),
            ("tenant", tenant_id, getattr(self.policy, f"tenant_{kind}")),
            ("global", "*", getattr(self.policy, f"global_{kind}")),
        ]
        conn = self._connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            for scope_type, scope_id, limit in quotas:
                row = conn.execute(
                    """SELECT request_count FROM rate_limit_counters
                    WHERE scope_type=? AND scope_id=? AND bucket_name=?
                      AND window_start_epoch=?""",
                    (scope_type, scope_id, kind, window_start),
                ).fetchone()
                if row is not None and row[0] >= limit:
                    conn.rollback()
                    remaining = max(1, math.ceil(window_start + window - now))
                    raise RateLimitExceeded(remaining, scope_type)

            for scope_type, scope_id, _ in quotas:
                conn.execute(
                    """INSERT INTO rate_limit_counters
                    (scope_type,scope_id,bucket_name,window_start_epoch,request_count)
                    VALUES (?,?,?,?,1)
                    ON CONFLICT(scope_type,scope_id,bucket_name,window_start_epoch)
                    DO UPDATE SET request_count=request_count+1""",
                    (scope_type, scope_id, kind, window_start),
                )
            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def prune_expired(self, *, keep_completed_windows: int = 2) -> int:
        """Optional explicit maintenance; never clears the current window."""
        if keep_completed_windows < 0:
            raise ValueError("keep_completed_windows must be nonnegative")
        now = self.clock()
        window = self.policy.window_seconds
        current_start = math.floor(now / window) * window
        cutoff = current_start - keep_completed_windows * window
        conn = self._connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "DELETE FROM rate_limit_counters WHERE window_start_epoch < ?",
                (cutoff,),
            )
            count = cursor.rowcount
            conn.commit()
            return count
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()
