"""Local stdio MCP server (official MCP Python SDK 2.x).

Run via: BONTERRA_DB=... MCP_ACTOR_ID=bridge_case PYTHONPATH=src python -m bonterra.server
Each process is bound to precisely ONE trusted fixture actor.
"""
from __future__ import annotations
import logging
import os
import sqlite3
from mcp.server import MCPServer
from pydantic import StrictInt
from .auth import resolve_actor
from .database import db_path
from .errors import DomainError, error_result, success, fail
from .graph import make_graph
from .rate_limit import RatePolicy, RateLimitExceeded, SQLiteFixedWindowRateLimiter
from .service import DomainService
from .schemas import ToolResponse

logging.basicConfig(level=logging.WARNING)  # stderr, never stdout
logger = logging.getLogger(__name__)


def configured_policy() -> RatePolicy:
    defaults = RatePolicy()
    fields = (
        'actor_read', 'actor_write', 'tenant_read', 'tenant_write',
        'global_read', 'global_write', 'window_seconds',
    )
    kwargs = {
        name: int(os.environ.get(f'BONTERRA_LIMIT_{name.upper()}', getattr(defaults, name)))
        for name in fields
    }
    return RatePolicy(**kwargs)

service = DomainService()
limiter = SQLiteFixedWindowRateLimiter(db_path(), configured_policy())
commands = make_graph(service)
mcp = MCPServer('Bonterra Emergency Assistance Funding',
                instructions='Access depends on the verified fixture identity selected at server launch. Never supply a caller role or nonprofit in tool arguments.')


def invoke(action: str, params: dict, *, write: bool) -> dict:
    try:
        actor = resolve_actor()
        limiter.allow(actor_id=actor.id, tenant_id=actor.nonprofit_id,
                      kind='write' if write else 'read')
        if write:
            state = commands.invoke({'action': action, 'actor': actor, 'params': params})
            return state['output']
        return success(service.read(action, actor, params))
    except RateLimitExceeded as e:
        return error_result(DomainError('RATE_LIMITED', 'Request quota exceeded', True,
                                        e.retry_after_seconds))
    except DomainError as e:
        return error_result(e)
    except (FileNotFoundError, sqlite3.OperationalError):
        return error_result(fail('TEMPORARILY_UNAVAILABLE',
                                 'Storage unavailable; check setup or retry', retryable=True))
    except Exception:
        logger.exception('Unexpected tool handler error')
        return error_result(fail('INTERNAL_ERROR', 'Internal processing error'))


def invoke_model(action: str, params: dict, *, write: bool) -> ToolResponse:
    return ToolResponse.model_validate(invoke(action, params, write=write))


@mcp.tool()
def list_participants(limit: int = 20, cursor: str | None = None) -> ToolResponse:
    """Read accessible participant records (all staff); isolated to verified nonprofit."""
    return invoke_model('list_participants', {'limit': limit, 'cursor': cursor}, write=False)


@mcp.tool()
def list_funds(limit: int = 20, cursor: str | None = None) -> ToolResponse:
    """Read accessible funding sources (all staff); isolated to verified nonprofit."""
    return invoke_model('list_funds', {'limit': limit, 'cursor': cursor}, write=False)


@mcp.tool()
def create_request(participant_id: str, fund_id: str, purpose: str,
                   amount_cents: StrictInt, idempotency_key: str) -> ToolResponse:
    """Create immutable Pending assistance request (case workers only). USD integer cents; trusted server identity determines role/nonprofit. Requires unique client idempotency key."""
    return invoke_model('create_request', dict(participant_id=participant_id, fund_id=fund_id,
                                        purpose=purpose, amount_cents=amount_cents,
                                        idempotency_key=idempotency_key), write=True)


@mcp.tool()
def approve_request(request_id: str, idempotency_key: str) -> ToolResponse:
    """Atomically approve Pending request and reserve its full amount (program managers only); safe against concurrent overspend and repeated keys."""
    return invoke_model('approve_request', dict(request_id=request_id,
                                          idempotency_key=idempotency_key), write=True)


@mcp.tool()
def reject_request(request_id: str, idempotency_key: str) -> ToolResponse:
    """Reject a Pending request with no fund effect (program managers only). Requires idempotency key."""
    return invoke_model('reject_request', dict(request_id=request_id,
                                         idempotency_key=idempotency_key), write=True)


@mcp.tool()
def record_payment(request_id: str, idempotency_key: str) -> ToolResponse:
    """Record one simulated FULL payment against Approved request (finance staff only). Moves committed to paid, never deducts available twice; idempotent."""
    return invoke_model('record_payment', dict(request_id=request_id,
                                         idempotency_key=idempotency_key), write=True)


@mcp.tool()
def get_request(request_id: str) -> ToolResponse:
    """Retrieve one accessible assistance request (all staff), hiding other nonprofits' records."""
    return invoke_model('get_request', {'request_id': request_id}, write=False)


@mcp.tool()
def list_requests(fund_id: str | None = None,
                  participant_id: str | None = None,
                  status: str | None = None,
                  limit: int = 20, cursor: str | None = None) -> ToolResponse:
    """List tenant-scoped assistance requests with status and resource filters (all staff); signed pagination cursor."""
    return invoke_model('list_requests', {'fund_id': fund_id, 'participant_id': participant_id,
                                    'status': status, 'limit': limit, 'cursor': cursor},
                  write=False)


@mcp.tool()
def get_fund_summary(fund_id: str) -> ToolResponse:
    """Return exact USD allocation, committed, paid, and available amounts (all staff), scoped to trusted nonprofit."""
    return invoke_model('get_fund_summary', {'fund_id': fund_id}, write=False)


def main() -> None:
    # Run() transport is chosen at startup; no server-driven reset or seed.
    mcp.run(transport='stdio')


if __name__ == '__main__':
    main()
