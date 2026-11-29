"""Tenant-safe domain service. All financial + idempotency effects commit together.

Important: LangGraph orchestrates, while this service + SQLite ensure correctness.
Never retry a partially-executed write node; retry the entire API call with SAME key.
"""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any
from .auth import Actor, authorize
from .database import connection
from .errors import DomainError, fail
from .schemas import COMMAND_MODELS, ListPage, ListRequests
from pydantic import ValidationError


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def digest(params: dict) -> str:
    packed = json.dumps(params, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(packed.encode('utf-8')).hexdigest()


def _row(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def _id(prefix: str) -> str:
    return f'{prefix}_{uuid.uuid4().hex}'


class DomainService:
    def __init__(self, path=None):
        self.path = path

    def _conn(self):
        return connection(self.path)

    def _request(self, conn, request_id: str, actor: Actor) -> dict:
        row = conn.execute('SELECT * FROM requests WHERE id=? AND nonprofit_id=?',
                           (request_id, actor.nonprofit_id)).fetchone()
        if not row:
            raise fail('NOT_FOUND', 'Request not found')
        return _row(row)

    def _fund(self, conn, fund_id: str, actor: Actor) -> dict:
        row = conn.execute('SELECT * FROM funds WHERE id=? AND nonprofit_id=?',
                           (fund_id, actor.nonprofit_id)).fetchone()
        if not row:
            raise fail('NOT_FOUND', 'Fund not found')
        return _row(row)

    def _summary(self, conn, fund_id: str, actor: Actor) -> dict:
        fund = self._fund(conn, fund_id, actor)
        return {
            'fund_id': fund['id'],
            'name': fund['name'],
            'allocation_cents': fund['allocation_cents'],
            'committed_cents': fund['committed_cents'],
            'paid_cents': fund['paid_cents'],
            'available_cents': fund['allocation_cents'] - fund['committed_cents'] - fund['paid_cents'],
            'currency': 'USD',
        }

    def execute(self, action: str, actor: Actor, params: dict) -> dict:
        """Execute one state transition, with idempotency bound to same commit."""
        if action not in COMMAND_MODELS:
            raise fail('VALIDATION_ERROR', 'Unknown write action')
        authorize(actor, action)  # defense in depth even if graph already checked
        try:
            clean = COMMAND_MODELS[action].model_validate(params).model_dump()
        except ValidationError:
            raise fail('VALIDATION_ERROR', 'Invalid command arguments') from None
        key = clean.pop('idempotency_key')
        payload_hash = digest(clean)
        conn = self._conn()
        try:
            conn.execute('BEGIN IMMEDIATE')
            old = conn.execute('''SELECT payload_sha256, response_json
                FROM idempotency_records
                WHERE nonprofit_id=? AND actor_id=? AND tool_name=? AND idempotency_key=?''',
                (actor.nonprofit_id, actor.id, action, key)).fetchone()
            if old:
                if old['payload_sha256'] != payload_hash:
                    raise fail('IDEMPOTENCY_CONFLICT', 'Idempotency key reused with different arguments')
                result = json.loads(old['response_json'])
                conn.commit()
                return result
            if action == 'create_request':
                result = self._create(conn, actor, clean)
            elif action == 'approve_request':
                result = self._approve(conn, actor, clean)
            elif action == 'reject_request':
                result = self._reject(conn, actor, clean)
            else:
                result = self._pay(conn, actor, clean)
            conn.execute('''INSERT INTO idempotency_records
                (nonprofit_id, actor_id, tool_name, idempotency_key,
                 payload_sha256, response_json, created_at)
                VALUES (?,?,?,?,?,?,?)''',
                (actor.nonprofit_id, actor.id, action, key, payload_hash,
                 json.dumps(result, sort_keys=True), timestamp()))
            conn.commit()
            return result
        except DomainError:
            if conn.in_transaction:
                conn.rollback()
            raise
        except sqlite3.OperationalError as exc:
            if conn.in_transaction:
                conn.rollback()
            if 'locked' in str(exc).lower() or 'busy' in str(exc).lower():
                raise fail('TEMPORARILY_UNAVAILABLE', 'Database is busy; retry with same key',
                           retryable=True) from None
            raise
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def _create(self, conn, actor, params) -> dict:
        participant = conn.execute('SELECT id FROM participants WHERE id=? AND nonprofit_id=?',
                                   (params['participant_id'], actor.nonprofit_id)).fetchone()
        if participant is None:
            raise fail('NOT_FOUND', 'Participant not found')
        self._fund(conn, params['fund_id'], actor)
        request_id = _id('req')
        conn.execute('''INSERT INTO requests
            (id, nonprofit_id, participant_id, fund_id, purpose, amount_cents,
             status, created_by, created_at)
             VALUES (?,?,?,?,?,?,?,?,?)''',
            (request_id, actor.nonprofit_id, params['participant_id'], params['fund_id'],
             params['purpose'], params['amount_cents'], 'PENDING', actor.id, timestamp()))
        return {'request': self._request(conn, request_id, actor)}

    def _approve(self, conn, actor, params) -> dict:
        req = self._request(conn, params['request_id'], actor)
        if req['status'] != 'PENDING':
            raise fail('INVALID_TRANSITION', 'Only Pending requests can be approved')
        updated = conn.execute('''UPDATE funds
            SET committed_cents = committed_cents + ?
            WHERE id=? AND nonprofit_id=?
              AND allocation_cents - committed_cents - paid_cents >= ?''',
            (req['amount_cents'], req['fund_id'], actor.nonprofit_id,
             req['amount_cents'])).rowcount
        if updated != 1:
            raise fail('INSUFFICIENT_FUNDS', 'Not enough available funding')
        updated = conn.execute('''UPDATE requests SET status='APPROVED',
             decided_by=?, decided_at=?
             WHERE id=? AND nonprofit_id=? AND status='PENDING' ''',
            (actor.id, timestamp(), req['id'], actor.nonprofit_id)).rowcount
        if updated != 1:
            raise fail('INVALID_TRANSITION', 'Request was already decided')
        return {'request': self._request(conn, req['id'], actor),
                'fund_summary': self._summary(conn, req['fund_id'], actor)}

    def _reject(self, conn, actor, params) -> dict:
        req = self._request(conn, params['request_id'], actor)
        if req['status'] != 'PENDING':
            raise fail('INVALID_TRANSITION', 'Only Pending requests can be rejected')
        conn.execute('''UPDATE requests SET status='REJECTED', decided_by=?, decided_at=?
             WHERE id=? AND nonprofit_id=? AND status='PENDING' ''',
            (actor.id, timestamp(), req['id'], actor.nonprofit_id))
        return {'request': self._request(conn, req['id'], actor)}

    def _pay(self, conn, actor, params) -> dict:
        req = self._request(conn, params['request_id'], actor)
        if req['status'] == 'PAID':
            raise fail('ALREADY_PAID', 'Payment has already been recorded')
        if req['status'] != 'APPROVED':
            raise fail('INVALID_TRANSITION', 'Only Approved requests can be paid')
        paid_at = timestamp()
        updated = conn.execute('''UPDATE requests SET status='PAID', paid_by=?, paid_at=?
             WHERE id=? AND nonprofit_id=? AND status='APPROVED' ''',
            (actor.id, paid_at, req['id'], actor.nonprofit_id)).rowcount
        if updated != 1:
            raise fail('INVALID_TRANSITION', 'Request is no longer Approved')
        payment_id = _id('pay')
        conn.execute('''INSERT INTO payments
            (id, request_id, nonprofit_id, amount_cents, recorded_by, created_at)
            VALUES (?,?,?,?,?,?)''',
            (payment_id, req['id'], actor.nonprofit_id, req['amount_cents'], actor.id, paid_at))
        updated = conn.execute('''UPDATE funds
            SET committed_cents=committed_cents-?, paid_cents=paid_cents+?
            WHERE id=? AND nonprofit_id=? AND committed_cents >= ?''',
            (req['amount_cents'], req['amount_cents'], req['fund_id'],
             actor.nonprofit_id, req['amount_cents'])).rowcount
        if updated != 1:
            raise fail('INTERNAL_ERROR', 'Funding ledger requires reconciliation')
        payment = conn.execute('SELECT * FROM payments WHERE id=?', (payment_id,)).fetchone()
        return {'payment': _row(payment), 'request': self._request(conn, req['id'], actor),
                'fund_summary': self._summary(conn, req['fund_id'], actor)}

    def _cursor_secret(self, conn) -> bytes:
        row = conn.execute("SELECT value FROM app_config WHERE key='cursor_secret'").fetchone()
        if row is None:
            raise fail('INTERNAL_ERROR', 'Pagination secret missing')
        return bytes.fromhex(row[0])

    @staticmethod
    def _enc_cursor(secret: bytes, data: dict) -> str:
        raw = json.dumps(data, sort_keys=True, separators=(',', ':')).encode()
        mac = hmac.new(secret, raw, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(mac + raw).decode().rstrip('=')

    @staticmethod
    def _dec_cursor(secret: bytes, token: str) -> dict:
        try:
            decoded = base64.urlsafe_b64decode(token + '=' * (-len(token) % 4))
            mac, raw = decoded[:32], decoded[32:]
            if not hmac.compare_digest(mac, hmac.new(secret, raw, hashlib.sha256).digest()):
                raise ValueError('bad signature')
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError('bad cursor shape')
            return data
        except Exception:
            raise fail('VALIDATION_ERROR', 'Invalid pagination cursor') from None

    def _list(self, conn, *, table: str, actor: Actor, limit: int, cursor: str | None,
              filters: dict, columns: str = '*', order_column: str = 'id') -> dict:
        assert table in ('participants', 'funds', 'requests')
        secret = self._cursor_secret(conn)
        conditions = ['nonprofit_id=?']
        values: list[Any] = [actor.nonprofit_id]
        for field, value in sorted(filters.items()):
            if value is not None:
                if field not in ('fund_id', 'participant_id', 'status') or table != 'requests':
                    raise fail('VALIDATION_ERROR', 'Invalid filter')
                conditions.append(f'{field}=?')
                values.append(value)
        if cursor:
            data = self._dec_cursor(secret, cursor)
            if (data.get('tenant') != actor.nonprofit_id or
                data.get('table') != table or data.get('filters') != filters):
                raise fail('VALIDATION_ERROR', 'Cursor does not match current query')
            last = data.get('last')
            if table == 'requests':
                if (not isinstance(last, list) or len(last) != 2 or
                        not all(isinstance(x, str) for x in last)):
                    raise fail('VALIDATION_ERROR', 'Cursor has invalid position')
                conditions.append('(created_at > ? OR (created_at = ? AND id > ?))')
                values.extend([last[0], last[0], last[1]])
            else:
                if not isinstance(last, str):
                    raise fail('VALIDATION_ERROR', 'Cursor has invalid position')
                conditions.append('id > ?')
                values.append(last)
        ordering = 'created_at ASC, id ASC' if table == 'requests' else 'id ASC'
        rows = conn.execute(
            f'SELECT {columns} FROM {table} WHERE ' + ' AND '.join(conditions) +
            f' ORDER BY {ordering} LIMIT ?', values + [limit+1]
        ).fetchall()
        more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = None
        if more and rows:
            position = [rows[-1]['created_at'], rows[-1]['id']] if table == 'requests' else rows[-1]['id']
            next_cursor = self._enc_cursor(secret, {
                'tenant': actor.nonprofit_id, 'table': table,
                'filters': filters, 'last': position
            })
        return {table: [_row(row) for row in rows], 'next_cursor': next_cursor}

    def read(self, action: str, actor: Actor, params: dict) -> dict:
        # There is no 'nonprofit_id' tool argument by design.
        conn = self._conn()
        try:
            conn.execute('BEGIN')
            if action == 'list_participants':
                p = ListPage.model_validate(params)
                result = self._list(conn, table='participants', actor=actor,
                                    limit=p.limit, cursor=p.cursor, filters={})
            elif action == 'list_funds':
                p = ListPage.model_validate(params)
                result = self._list(conn, table='funds', actor=actor,
                                    limit=p.limit, cursor=p.cursor, filters={})
            elif action == 'get_request':
                request_id = params.get('request_id')
                if not isinstance(request_id, str) or not request_id:
                    raise fail('VALIDATION_ERROR', 'request_id is required')
                result = {'request': self._request(conn, request_id, actor)}
            elif action == 'get_fund_summary':
                fund_id = params.get('fund_id')
                if not isinstance(fund_id, str) or not fund_id:
                    raise fail('VALIDATION_ERROR', 'fund_id is required')
                result = {'fund_summary': self._summary(conn, fund_id, actor)}
            elif action == 'list_requests':
                p = ListRequests.model_validate(params)
                result = self._list(conn, table='requests', actor=actor,
                                    limit=p.limit, cursor=p.cursor,
                                    filters={'participant_id': p.participant_id,
                                             'fund_id': p.fund_id, 'status': p.status})
            else:
                raise fail('VALIDATION_ERROR', 'Unknown read action')
            conn.commit()
            return result
        except ValidationError:
            if conn.in_transaction: conn.rollback()
            raise fail('VALIDATION_ERROR', 'Invalid read arguments') from None
        except Exception:
            if conn.in_transaction: conn.rollback()
            raise
        finally:
            conn.close()
