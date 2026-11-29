"""Local trust boundary: fixture actor is chosen only by server launch."""
from __future__ import annotations
import os
from contextlib import closing
from dataclasses import dataclass
from .database import connection
from .errors import fail

@dataclass(frozen=True)
class Actor:
    id: str
    nonprofit_id: str
    role: str


def resolve_actor(path=None) -> Actor:
    actor_id = os.getenv('MCP_ACTOR_ID')
    if not actor_id:
        raise fail('UNAUTHENTICATED', 'No trusted fixture identity configured')
    with closing(connection(path)) as conn:
        row = conn.execute('SELECT id, nonprofit_id, role FROM staff WHERE id=?', (actor_id,)).fetchone()
    if row is None:
        raise fail('UNAUTHENTICATED', 'Unknown fixture identity')
    return Actor(row['id'], row['nonprofit_id'], row['role'])

WRITE_ROLE = {
    'create_request': 'case_worker',
    'approve_request': 'program_manager',
    'reject_request': 'program_manager',
    'record_payment': 'finance_staff',
}

def authorize(actor: Actor, tool_name: str) -> None:
    expected = WRITE_ROLE.get(tool_name)
    if expected and actor.role != expected:
        raise fail('FORBIDDEN', 'Insufficient permissions for this action')
