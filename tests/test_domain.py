from __future__ import annotations
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
import pytest
from bonterra.errors import DomainError
from bonterra.database import connection
from bonterra.service import DomainService


def key(): return str(uuid.uuid4())

def approve(svc, actor, request_id, idem=None):
    return svc.execute('approve_request', actor, {'request_id': request_id,
                                                  'idempotency_key': idem or key()})

def pay(svc, actor, request_id, idem=None):
    return svc.execute('record_payment', actor, {'request_id': request_id,
                                                'idempotency_key': idem or key()})

def err(code, fn):
    with pytest.raises(DomainError) as caught:
        fn()
    assert caught.value.code == code


def test_create_does_not_reserve(svc, actors, create):
    req = create()
    assert req['status'] == 'PENDING'
    assert svc.read('get_fund_summary', actors['case'],
                    {'fund_id': 'bridge_rent'})['fund_summary']['available_cents'] == 1_000_000


def test_approve_and_payment_accounting(svc, actors, create, db):
    req = create()
    summary1 = approve(svc, actors['manager'], req['id'])['fund_summary']
    assert (summary1['committed_cents'], summary1['paid_cents'],
            summary1['available_cents']) == (30000, 0, 970000)
    result = pay(svc, actors['finance'], req['id'])
    summary2 = result['fund_summary']
    assert (summary2['committed_cents'], summary2['paid_cents'],
            summary2['available_cents']) == (0, 30000, 970000)
    with connection(db) as conn:
        assert conn.execute('SELECT count(*) FROM payments').fetchone()[0] == 1


def test_rejected_no_budget_effect(svc, actors, create):
    req = create()
    result = svc.execute('reject_request', actors['manager'],
                         {'request_id': req['id'], 'idempotency_key': key()})
    assert result['request']['status'] == 'REJECTED'
    assert svc.read('get_fund_summary', actors['manager'],
                    {'fund_id': 'bridge_rent'})['fund_summary']['available_cents'] == 1_000_000
    err('INVALID_TRANSITION', lambda: approve(svc, actors['manager'], req['id']))


def test_approved_cannot_reapprove_or_reject(svc, actors, create):
    req = create()
    approve(svc, actors['manager'], req['id'])
    err('INVALID_TRANSITION', lambda: approve(svc, actors['manager'], req['id']))
    err('INVALID_TRANSITION', lambda: svc.execute('reject_request', actors['manager'],
        {'request_id': req['id'], 'idempotency_key': key()}))


def test_payment_requires_approved(svc, actors, create):
    req = create()
    err('INVALID_TRANSITION', lambda: pay(svc, actors['finance'], req['id']))
    assert svc.read('get_request', actors['case'],
                    {'request_id': req['id']})['request']['status'] == 'PENDING'


def test_paid_is_terminal(svc, actors, create):
    req = create()
    approve(svc, actors['manager'], req['id'])
    pay(svc, actors['finance'], req['id'])
    err('ALREADY_PAID', lambda: pay(svc, actors['finance'], req['id']))
    err('INVALID_TRANSITION', lambda: approve(svc, actors['manager'], req['id']))


def test_insufficient_funding_unchanged(svc, actors, create, db):
    req = create(1_000_001)
    err('INSUFFICIENT_FUNDS', lambda: approve(svc, actors['manager'], req['id']))
    assert svc.read('get_request', actors['manager'],
                    {'request_id': req['id']})['request']['status'] == 'PENDING'
    with connection(db) as conn:
        assert conn.execute('SELECT committed_cents FROM funds WHERE id="bridge_rent"').fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM idempotency_records WHERE tool_name="approve_request"').fetchone()[0] == 0


def test_create_idempotent_replay(svc, actors, db):
    idem = key()
    args = {'participant_id': 'bridge_p1', 'fund_id': 'bridge_rent',
            'purpose': 'Rent', 'amount_cents': 12345, 'idempotency_key': idem}
    one = svc.execute('create_request', actors['case'], args)
    two = svc.execute('create_request', actors['case'], args)
    assert one == two
    with connection(db) as conn:
        assert conn.execute('SELECT count(*) FROM requests').fetchone()[0] == 1


def test_idempotency_conflict(svc, actors, db):
    idem = key()
    p = {'participant_id': 'bridge_p1', 'fund_id': 'bridge_rent',
         'purpose': 'Rent', 'amount_cents': 10000, 'idempotency_key': idem}
    svc.execute('create_request', actors['case'], p)
    err('IDEMPOTENCY_CONFLICT', lambda: svc.execute('create_request',
        actors['case'], {**p, 'amount_cents': 20000}))
    with connection(db) as conn:
        assert conn.execute('SELECT count(*) FROM requests').fetchone()[0] == 1


def test_approve_replay_even_after_payment(svc, actors, create, db):
    req = create()
    idem = key()
    original = approve(svc, actors['manager'], req['id'], idem)
    pay(svc, actors['finance'], req['id'])
    replay = approve(svc, actors['manager'], req['id'], idem)
    assert replay == original
    with connection(db) as conn:
        fund = conn.execute('SELECT committed_cents, paid_cents FROM funds WHERE id="bridge_rent"').fetchone()
        assert tuple(fund) == (0, 30000)


def test_payment_idempotent_even_after_status_paid(svc, actors, create, db):
    req = create()
    approve(svc, actors['manager'], req['id'])
    idem = key()
    assert pay(svc, actors['finance'], req['id'], idem) == pay(svc, actors['finance'], req['id'], idem)
    with connection(db) as conn:
        assert conn.execute('SELECT count(*) FROM payments').fetchone()[0] == 1


def test_role_enforcement(svc, actors, create):
    req = create()
    err('FORBIDDEN', lambda: approve(svc, actors['case'], req['id']))
    err('FORBIDDEN', lambda: pay(svc, actors['manager'], req['id']))
    err('FORBIDDEN', lambda: svc.execute('create_request', actors['finance'],
        {'participant_id': 'bridge_p1', 'fund_id': 'bridge_rent',
         'purpose': 'test', 'amount_cents': 3, 'idempotency_key': key()}))


def test_tenant_isolation(svc, actors, create):
    req = create()
    err('NOT_FOUND', lambda: svc.read('get_request', actors['other_case'], {'request_id': req['id']}))
    err('NOT_FOUND', lambda: approve(svc, actors['other_manager'], req['id']))
    err('NOT_FOUND', lambda: svc.read('get_fund_summary', actors['other_finance'],
                                     {'fund_id': 'bridge_rent'}))
    assert svc.read('list_requests', actors['other_case'], {})['requests'] == []
    err('NOT_FOUND', lambda: svc.execute('create_request', actors['case'],
        {'participant_id': 'harbor_p1', 'fund_id': 'bridge_rent',
         'purpose': 'test', 'amount_cents': 3, 'idempotency_key': key()}))


@pytest.mark.parametrize('invalid', [0, -1, 1.5, True, '300', None])
def test_invalid_money(svc, actors, invalid, db):
    err('VALIDATION_ERROR', lambda: svc.execute('create_request', actors['case'],
        {'participant_id': 'bridge_p1', 'fund_id': 'bridge_rent',
         'purpose': 'test', 'amount_cents': invalid, 'idempotency_key': key()}))
    with connection(db) as conn:
        assert conn.execute('SELECT count(*) FROM requests').fetchone()[0] == 0


def test_invalid_purpose_key_and_extra_fields(svc, actors):
    base = {'participant_id': 'bridge_p1', 'fund_id': 'bridge_rent',
            'purpose': ' ', 'amount_cents': 10, 'idempotency_key': key()}
    err('VALIDATION_ERROR', lambda: svc.execute('create_request', actors['case'], base))
    err('VALIDATION_ERROR', lambda: svc.execute('create_request', actors['case'],
        {**base, 'purpose': 'test', 'idempotency_key': 'short'}))
    err('VALIDATION_ERROR', lambda: svc.execute('create_request', actors['case'],
        {**base, 'purpose': 'test', 'role': 'program_manager'}))


def test_concurrent_approvals_do_not_overspend(svc, actors, create, db):
    a = create(700000)
    b = create(700000)
    def attempt(req):
        try:
            return approve(DomainService(db), actors['manager'], req['id'])
        except DomainError as e:
            return e.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, (a, b)))
    assert len([r for r in outcomes if isinstance(r, dict)]) == 1
    assert outcomes.count('INSUFFICIENT_FUNDS') == 1
    summary = svc.read('get_fund_summary', actors['case'], {'fund_id': 'bridge_rent'})['fund_summary']
    assert summary['committed_cents'] == 700000
    assert summary['available_cents'] == 300000


def test_database_prevents_overdraw_directly(db):
    with connection(db) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE funds SET committed_cents=1000001 WHERE id='bridge_rent'")


def test_tenant_bound_signed_cursor(svc, actors, create):
    for _ in range(3): create(200)
    p1 = svc.read('list_requests', actors['case'], {'limit': 1})
    assert len(p1['requests']) == 1
    assert p1['next_cursor']
    p2 = svc.read('list_requests', actors['case'], {'limit': 1, 'cursor': p1['next_cursor']})
    assert p1['requests'][0]['id'] != p2['requests'][0]['id']
    err('VALIDATION_ERROR', lambda: svc.read('list_requests', actors['other_case'],
        {'limit': 1, 'cursor': p1['next_cursor']}))
    err('VALIDATION_ERROR', lambda: svc.read('list_requests', actors['case'],
        {'limit': 1, 'status': 'APPROVED', 'cursor': p1['next_cursor']}))
    err('VALIDATION_ERROR', lambda: svc.read('list_requests', actors['case'],
        {'limit': 1, 'cursor': p1['next_cursor'] + 'x'}))


def test_reconciliation_by_request_status(svc, actors, create, db):
    a = create(10000); b = create(20000); c = create(30000)
    approve(svc, actors['manager'], a['id'])
    approve(svc, actors['manager'], b['id'])
    pay(svc, actors['finance'], b['id'])
    svc.execute('reject_request', actors['manager'], {'request_id': c['id'], 'idempotency_key': key()})
    with connection(db) as conn:
        row = conn.execute('''SELECT
            COALESCE(SUM(CASE WHEN status='APPROVED' THEN amount_cents ELSE 0 END),0),
            COALESCE(SUM(CASE WHEN status='PAID' THEN amount_cents ELSE 0 END),0)
            FROM requests WHERE fund_id='bridge_rent' ''').fetchone()
        fund = conn.execute('SELECT committed_cents, paid_cents FROM funds WHERE id="bridge_rent"').fetchone()
    assert tuple(row) == tuple(fund) == (10000, 20000)
