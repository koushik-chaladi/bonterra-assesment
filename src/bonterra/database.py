"""DB connections are short-lived and cannot implicitly create/reset a database."""
from __future__ import annotations
import os
import sqlite3
from pathlib import Path

DEFAULT_DB = Path.cwd() / 'data' / 'bonterra.db'
SCHEMA_PATH = Path(__file__).resolve().parents[2] / 'specs' / '04-data-model' / 'schema.sql'

def db_path() -> Path:
    return Path(os.getenv('BONTERRA_DB', str(DEFAULT_DB))).expanduser().resolve()

def connection(path: str | Path | None = None) -> sqlite3.Connection:
    target = Path(path) if path is not None else db_path()
    # sqlite3.connect creates a nonexistent database. Guard against implicit setup.
    if not target.is_file():
        raise FileNotFoundError('Database not initialized; run python scripts/reset.py first')
    conn = sqlite3.connect(str(target), timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA busy_timeout=5000')
    return conn

def initialize(path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding='utf-8'))
        conn.commit()
    finally:
        conn.close()
