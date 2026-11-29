"""Reproducible MCP E2E via stdio; each role launches a separate trusted server."""
from __future__ import annotations
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path
from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
DB = str(Path(os.environ.get('BONTERRA_DB', ROOT / 'data' / 'bonterra.db')).resolve())
ALL_NINE = {
    'list_participants', 'list_funds', 'create_request', 'approve_request',
    'reject_request', 'record_payment', 'get_request', 'list_requests',
    'get_fund_summary',
}

async def role_call(role: str, name: str, data: dict) -> dict:
    env = {'MCP_ACTOR_ID': role, 'BONTERRA_DB': DB,
           'PYTHONPATH': str(ROOT / 'src')}
    params = StdioServerParameters(command=sys.executable,
                                   args=['-m', 'bonterra.server'], env=env)
    async with Client(params) as client:
        discovered = {tool.name for tool in (await client.list_tools()).tools}
        assert discovered == ALL_NINE, f'MCP discovery mismatch: {discovered}'
        response = await client.call_tool(name, data)
        envelope = response.structured_content
        if envelope is None:
            raise AssertionError(f'No structured MCP output from {name}: {response}')
        if not envelope.get('ok'):
            raise AssertionError(f'{name} failed: {envelope}')
        return envelope['data']

async def demo() -> dict:
    baseline = (await role_call('bridge_case', 'get_fund_summary',
                                {'fund_id': 'bridge_rent'}))['fund_summary']
    unique = lambda: str(uuid.uuid4())  # 36 chars, valid idempotency key
    created = await role_call('bridge_case', 'create_request', {
        'participant_id': 'bridge_p1', 'fund_id': 'bridge_rent',
        'purpose': 'Synthetic rental assistance', 'amount_cents': 30000,
        'idempotency_key': unique()})
    request_id = created['request']['id']
    assert created['request']['status'] == 'PENDING'
    approved = await role_call('bridge_manager', 'approve_request',
                               {'request_id': request_id, 'idempotency_key': unique()})
    assert approved['request']['status'] == 'APPROVED'
    paid = await role_call('bridge_finance', 'record_payment',
                           {'request_id': request_id, 'idempotency_key': unique()})
    assert paid['request']['status'] == 'PAID'
    final = (await role_call('bridge_finance', 'get_fund_summary',
                             {'fund_id': 'bridge_rent'}))['fund_summary']
    retrieved = (await role_call('bridge_case', 'get_request',
                                 {'request_id': request_id}))['request']
    assert retrieved['status'] == 'PAID'
    assert final['committed_cents'] == baseline['committed_cents']
    assert final['paid_cents'] == baseline['paid_cents'] + 30000
    assert final['available_cents'] == baseline['available_cents'] - 30000
    return {'request_id': request_id, 'before': baseline, 'after': final,
            'status': retrieved['status'], 'tools_discovered': len(ALL_NINE)}

if __name__ == '__main__':
    print(json.dumps(asyncio.run(demo()), indent=2))
