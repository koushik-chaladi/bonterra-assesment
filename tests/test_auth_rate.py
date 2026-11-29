from __future__ import annotations
import os
from concurrent.futures import ThreadPoolExecutor
import pytest
from bonterra.auth import resolve_actor
from bonterra.errors import DomainError
from bonterra.rate_limit import RatePolicy, RateLimitExceeded, SQLiteFixedWindowRateLimiter


def test_identity_required(db, monkeypatch):
    monkeypatch.delenv('MCP_ACTOR_ID', raising=False)
    with pytest.raises(DomainError, match='identity') as e:
        resolve_actor(db)
    assert e.value.code == 'UNAUTHENTICATED'


def test_unknown_identity(db, monkeypatch):
    monkeypatch.setenv('MCP_ACTOR_ID', 'does_not_exist')
    with pytest.raises(DomainError) as e:
        resolve_actor(db)
    assert e.value.code == 'UNAUTHENTICATED'


def test_fixture_identity_resolution(db, monkeypatch):
    monkeypatch.setenv('MCP_ACTOR_ID', 'bridge_case')
    actor = resolve_actor(db)
    assert (actor.nonprofit_id, actor.role) == ('bridge', 'case_worker')


def policy(**kw):
    return RatePolicy(**{**dict(actor_read=2, actor_write=2, tenant_read=3,
                               tenant_write=3, global_read=4, global_write=4,
                               window_seconds=60), **kw})


def test_rate_limit_exceeded_actor(db):
    lim = SQLiteFixedWindowRateLimiter(db, policy(), clock=lambda: 120.0)
    lim.allow(actor_id='a', tenant_id='t', kind='write')
    lim.allow(actor_id='a', tenant_id='t', kind='write')
    with pytest.raises(RateLimitExceeded) as e:
        lim.allow(actor_id='a', tenant_id='t', kind='write')
    assert e.value.retry_after_seconds == 60
    assert e.value.exceeded_scope == 'actor'


def test_rate_limit_tenant_and_no_partial_increment(db):
    lim = SQLiteFixedWindowRateLimiter(db, policy(), clock=lambda: 120.1)
    lim.allow(actor_id='a', tenant_id='t', kind='read')
    lim.allow(actor_id='a', tenant_id='t', kind='read')
    lim.allow(actor_id='b', tenant_id='t', kind='read')
    with pytest.raises(RateLimitExceeded):
        lim.allow(actor_id='c', tenant_id='t', kind='read')
    # If rejected tenant attempt incremented global, this request would fail global 4.
    lim.allow(actor_id='a', tenant_id='u', kind='read')


def test_global_rate_limit(db):
    lim = SQLiteFixedWindowRateLimiter(db, policy(actor_write=10, tenant_write=10,
                                                   global_write=2), clock=lambda: 155.0)
    lim.allow(actor_id='a', tenant_id='t', kind='write')
    lim.allow(actor_id='b', tenant_id='u', kind='write')
    with pytest.raises(RateLimitExceeded) as e:
        lim.allow(actor_id='c', tenant_id='v', kind='write')
    assert e.value.exceeded_scope == 'global'


def test_rate_limit_concurrent_across_connections(db):
    lim = SQLiteFixedWindowRateLimiter(db, policy(actor_write=2,
                    tenant_write=50, global_write=50), clock=lambda: 121.0)
    def attempt(_):
        try:
            lim.allow(actor_id='shared', tenant_id='t', kind='write')
            return 'accepted'
        except RateLimitExceeded:
            return 'rejected'
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(20)))
    assert results.count('accepted') == 2
    assert results.count('rejected') == 18


def test_new_rate_window(db):
    lim = SQLiteFixedWindowRateLimiter(db, policy(actor_write=1),
                                       clock=iter([119.0, 121.0]).__next__)
    lim.allow(actor_id='a', tenant_id='t', kind='write')
    lim.allow(actor_id='a', tenant_id='t', kind='write')


def test_rate_limit_across_separate_processes(db):
    """Real independent Python processes sharing SQLite; at most 2 quota grants."""
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    snippet = '''
import sys
from bonterra.rate_limit import RatePolicy,RateLimitExceeded,SQLiteFixedWindowRateLimiter
lim = SQLiteFixedWindowRateLimiter(sys.argv[1], RatePolicy(actor_read=2, actor_write=2, tenant_read=30, tenant_write=30, global_read=30, global_write=30, window_seconds=60), clock=lambda:120.0)
try:
    lim.allow(actor_id='shared-process', tenant_id='bridge', kind='write')
    print('PASS')
except RateLimitExceeded:
    print('LIMIT')
'''
    env = {**os.environ, 'PYTHONPATH': str(root / 'src')}
    def call(_):
        result = subprocess.run([sys.executable, '-c', snippet, str(db)],
                                env=env, capture_output=True, text=True, check=True)
        return result.stdout.strip()
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(call, range(6)))
    assert results.count('PASS') == 2
    assert results.count('LIMIT') == 4
