"""EXPLICIT destructive setup/reset. Never called from normal server startup."""
from __future__ import annotations
import argparse
import os
import secrets
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from bonterra.database import initialize, db_path

NONPROFITS = [('bridge', 'Community Bridge'), ('harbor', 'Harbor Assistance')]
STAFF = [
    ('bridge_case', 'bridge', 'Ava Caseworker', 'case_worker'),
    ('bridge_manager', 'bridge', 'Morgan Manager', 'program_manager'),
    ('bridge_finance', 'bridge', 'Finley Finance', 'finance_staff'),
    ('harbor_case', 'harbor', 'Harper Caseworker', 'case_worker'),
    ('harbor_manager', 'harbor', 'Riley Manager', 'program_manager'),
    ('harbor_finance', 'harbor', 'Cameron Finance', 'finance_staff'),
]
PARTICIPANTS = [
    ('bridge_p1', 'bridge', 'Participant A'),
    ('bridge_p2', 'bridge', 'Participant B'),
    ('harbor_p1', 'harbor', 'Participant C'),
    ('harbor_p2', 'harbor', 'Participant D'),
]
FUNDS = [
    ('bridge_rent', 'bridge', 'Emergency Rent Grant', 1_000_000),
    ('bridge_utilities', 'bridge', 'Utilities Grant', 300_000),
    ('harbor_transport', 'harbor', 'Transport Grant', 150_000),
    ('harbor_rent', 'harbor', 'Emergency Rent Grant', 500_000),
]


def reset(path: str | Path) -> None:
    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ('', '-wal', '-shm'):
        file = Path(str(target) + suffix)
        if file.exists():
            file.unlink()
    initialize(target)
    with sqlite3.connect(target) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.executemany('INSERT INTO nonprofits VALUES (?,?)', NONPROFITS)
        conn.executemany('INSERT INTO staff VALUES (?,?,?,?)', STAFF)
        conn.executemany('INSERT INTO participants VALUES (?,?,?)', PARTICIPANTS)
        conn.executemany('''INSERT INTO funds
            (id, nonprofit_id, name, allocation_cents) VALUES (?,?,?,?)''', FUNDS)
        conn.execute("INSERT INTO app_config(key, value) VALUES ('cursor_secret', ?)",
                     (secrets.token_hex(32),))
        conn.commit()


def main():
    parser = argparse.ArgumentParser(description='Destroy old local data and seed two synthetic nonprofits')
    parser.add_argument('--db', default=str(db_path()))
    parser.add_argument('--yes', action='store_true', help='Explicitly approve destructive reset')
    args = parser.parse_args()
    if not args.yes:
        parser.error('Reset is destructive. Use --yes to confirm.')
    reset(args.db)
    print(f'Seeded synthetic database: {Path(args.db).resolve()}')
    print('Fixture actors: bridge_case, bridge_manager, bridge_finance, harbor_case, harbor_manager, harbor_finance')


if __name__ == '__main__':
    main()
