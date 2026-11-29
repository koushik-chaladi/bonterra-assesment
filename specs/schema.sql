-- SQLite schema for local MVP. Apply only during explicit setup/reset.
-- Every runtime connection must execute PRAGMA foreign_keys=ON and PRAGMA busy_timeout=5000.
PRAGMA foreign_keys=ON;
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS nonprofits (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS staff (
    id TEXT PRIMARY KEY,
    nonprofit_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('case_worker','program_manager','finance_staff')),
    FOREIGN KEY (nonprofit_id) REFERENCES nonprofits(id),
    UNIQUE (id, nonprofit_id)
);
CREATE TABLE IF NOT EXISTS participants (
    id TEXT PRIMARY KEY,
    nonprofit_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    FOREIGN KEY (nonprofit_id) REFERENCES nonprofits(id),
    UNIQUE (id, nonprofit_id)
);
CREATE TABLE IF NOT EXISTS funds (
    id TEXT PRIMARY KEY,
    nonprofit_id TEXT NOT NULL,
    name TEXT NOT NULL,
    allocation_cents INTEGER NOT NULL CHECK (allocation_cents >= 0),
    committed_cents INTEGER NOT NULL DEFAULT 0 CHECK (committed_cents >= 0),
    paid_cents INTEGER NOT NULL DEFAULT 0 CHECK (paid_cents >= 0),
    CHECK (committed_cents + paid_cents <= allocation_cents),
    FOREIGN KEY (nonprofit_id) REFERENCES nonprofits(id),
    UNIQUE (id, nonprofit_id)
);
CREATE TABLE IF NOT EXISTS requests (
    id TEXT PRIMARY KEY,
    nonprofit_id TEXT NOT NULL,
    participant_id TEXT NOT NULL,
    fund_id TEXT NOT NULL,
    purpose TEXT NOT NULL CHECK (length(trim(purpose)) BETWEEN 1 AND 500),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    status TEXT NOT NULL CHECK (status IN ('PENDING','APPROVED','REJECTED','PAID')),
    created_by TEXT NOT NULL,
    decided_by TEXT,
    paid_by TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    paid_at TEXT,
    FOREIGN KEY (nonprofit_id) REFERENCES nonprofits(id),
    FOREIGN KEY (participant_id, nonprofit_id) REFERENCES participants(id, nonprofit_id),
    FOREIGN KEY (fund_id, nonprofit_id) REFERENCES funds(id, nonprofit_id),
    FOREIGN KEY (created_by, nonprofit_id) REFERENCES staff(id, nonprofit_id),
    FOREIGN KEY (decided_by, nonprofit_id) REFERENCES staff(id, nonprofit_id),
    FOREIGN KEY (paid_by, nonprofit_id) REFERENCES staff(id, nonprofit_id),
    UNIQUE (id, nonprofit_id)
);
CREATE TABLE IF NOT EXISTS payments (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    nonprofit_id TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    recorded_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (request_id, nonprofit_id) REFERENCES requests(id, nonprofit_id),
    FOREIGN KEY (recorded_by, nonprofit_id) REFERENCES staff(id, nonprofit_id)
);
CREATE TABLE IF NOT EXISTS idempotency_records (
    nonprofit_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64),
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (nonprofit_id, actor_id, tool_name, idempotency_key),
    FOREIGN KEY (actor_id, nonprofit_id) REFERENCES staff(id, nonprofit_id)
);
CREATE TABLE IF NOT EXISTS rate_limit_counters (
    scope_type TEXT NOT NULL CHECK (scope_type IN ('actor','tenant','global')),
    scope_id TEXT NOT NULL,
    bucket_name TEXT NOT NULL CHECK (bucket_name IN ('read','write')),
    window_start_epoch INTEGER NOT NULL,
    request_count INTEGER NOT NULL CHECK (request_count >= 0),
    PRIMARY KEY (scope_type, scope_id, bucket_name, window_start_epoch)
);
CREATE INDEX IF NOT EXISTS idx_request_tenant_created ON requests(nonprofit_id, created_at DESC, id);
CREATE INDEX IF NOT EXISTS idx_request_fund_status ON requests(nonprofit_id, fund_id, status);
CREATE INDEX IF NOT EXISTS idx_request_participant ON requests(nonprofit_id, participant_id);
CREATE INDEX IF NOT EXISTS idx_payment_tenant_request ON payments(nonprofit_id, request_id);
CREATE INDEX IF NOT EXISTS idx_rate_window ON rate_limit_counters(window_start_epoch);
CREATE TABLE IF NOT EXISTS app_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
