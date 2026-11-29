from __future__ import annotations
import sys
import uuid
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))
from scripts.reset import reset
from bonterra.auth import Actor
from bonterra.service import DomainService

@pytest.fixture
def db(tmp_path):
    path = tmp_path / 'bonterra.db'
    reset(path)
    return path

@pytest.fixture
def svc(db):
    return DomainService(db)

@pytest.fixture
def actors():
    return {
        'case': Actor('bridge_case', 'bridge', 'case_worker'),
        'manager': Actor('bridge_manager', 'bridge', 'program_manager'),
        'finance': Actor('bridge_finance', 'bridge', 'finance_staff'),
        'other_case': Actor('harbor_case', 'harbor', 'case_worker'),
        'other_manager': Actor('harbor_manager', 'harbor', 'program_manager'),
        'other_finance': Actor('harbor_finance', 'harbor', 'finance_staff'),
    }

@pytest.fixture
def create(svc, actors):
    def f(amount=30000, fund='bridge_rent', key=None):
        return svc.execute('create_request', actors['case'], {
            'participant_id': 'bridge_p1', 'fund_id': fund,
            'purpose': 'Rental support', 'amount_cents': amount,
            'idempotency_key': key or str(uuid.uuid4()),
        })['request']
    return f
