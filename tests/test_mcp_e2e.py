"""Actual stdio MCP end-to-end test; not a service-layer substitution."""
from __future__ import annotations
import asyncio
import os
import pytest

@pytest.mark.asyncio
async def test_discover_create_approve_pay_and_summary(db, monkeypatch):
    pytest.importorskip('mcp', reason='MCP SDK not installed in current environment')
    pytest.importorskip('langgraph', reason='LangGraph not installed in current environment')
    monkeypatch.setenv('BONTERRA_DB', str(db))
    # Import AFTER configuring database path; demo passes DB into child env.
    from scripts import demo_client
    monkeypatch.setattr(demo_client, 'DB', str(db))
    result = await demo_client.demo()
    assert result['tools_discovered'] == 9
    assert result['status'] == 'PAID'
    assert result['after']['paid_cents'] == 30000
