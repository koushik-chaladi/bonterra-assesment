# Bonterra Engineering Take-Home — Emergency Assistance Funding

**Submission:** Deterministic LangGraph business workflows exposed as nine discoverable MCP tools, with SQLite transactional accounting, persistent idempotency, RBAC/tenant isolation, atomic shared local rate limiting and synthetic fixture data. No LLM, UI, real payments or cloud services.

## 1. Prerequisites

- Python 3.11+ and package installation access.
- Required third-party versions are pinned in `requirements.txt` (MCP Python SDK **2.3.0** and LangGraph **1.0.10**). Internet is required once for installation.
- Run commands from the repository root. No production identity system is used.

## 2. Exact setup, start, test and demonstration commands

```bash
python -m venv .venv
# macOS / Linux:
source .venv/bin/activate
# Windows PowerShell instead: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Explicitly DESTRUCTIVE reset and synthetic seed, separate from normal start:
python scripts/reset.py --yes

# Automated tests, including an MCP stdio end-to-end integration test:
python -m pytest -q

# MCP E2E client; discovers tools and launches each fixture actor in its own stdio server:
python scripts/demo_client.py
```

One MCP server manually (POSIX shell, from project root):

```bash
export PYTHONPATH=src
export MCP_ACTOR_ID=bridge_case
export BONTERRA_DB="$(pwd)/data/bonterra.db"
python -m bonterra.server
```

PowerShell equivalent:

```powershell
$env:PYTHONPATH = "src"
$env:MCP_ACTOR_ID = "bridge_case"
$env:BONTERRA_DB = (Resolve-Path "data/bonterra.db").Path
python -m bonterra.server
```

The server uses **stdio**: do not type normal terminal commands while it is running, because the standard input/output is the MCP transport. Use the included MCP client demo or an MCP-compatible client to call it. Do not print logs to stdout.

The demo tests these trusted fixture identities: `bridge_case`, `bridge_manager`, `bridge_finance`. The second nonprofit is `harbor`, with analogous roles. A sample client configuration is `config.example.json`; update the two absolute paths before using it. The demo changes seeded data by creating one additional paid synthetic request each time; reset explicitly to start clean.

## 3. What is implemented

- Nine discoverable typed tools: `list_participants`, `list_funds`, `create_request`, `approve_request`, `reject_request`, `record_payment`, `get_request`, `list_requests`, `get_fund_summary`.
- LangGraph steps: validate -> authorize -> single atomic domain transaction -> response formatter. Conditional error routing; no LLM.
- USD stored in positive integer cents. Approval atomically reserves funds. Payment moves committed -> paid once. Database constraints enforce `committed + paid <= allocation`.
- Write requests require a stable idempotency key (16–128 printable ASCII chars). Scoped to `(nonprofit, actor, tool, key)` with a canonical argument hash. Successful responses are replayed without duplicate financial effects; payload mismatch fails.
- Trusted server-side fixture identity from `MCP_ACTOR_ID`; role and nonprofit do not appear in tool arguments. Reads and writes are tenant-scoped.
- All read/write MCP calls have atomic actor/tenant/global fixed-window quotas, persisted in shared SQLite; requests exceeding quota get `RATE_LIMITED` with retry guidance. Override with `BONTERRA_LIMIT_ACTOR_WRITE`, `BONTERRA_LIMIT_TENANT_READ`, etc.; defaults appear in `specs/01-requirements/SPEC_INITIAL.md`.
- HMAC-authenticated, tenant/filter-bound keyset pagination for list tools.
- Local durability via SQLite; explicit setup/reset command. Production scaling migration is a **design proposal**, not an implemented cluster.

## 4. Evidence, specification and implementation links

All normative specifications are organized independently in [`specs/README.md`](specs/README.md). Non-specification submission evidence is in `docs/`.

| Artifact | Location |
| --- | --- |
| Initial, saved pre-implementation specification | `specs/01-requirements/SPEC_INITIAL.md` |
| Concise implementation summary, open questions, trade-offs | `docs/SUBMISSION_SUMMARY.md` |
| Architecture & LangGraph behavior | `specs/02-architecture/ARCHITECTURE.md`, `specs/02-architecture/LANGGRAPH_FLOW.mmd` |
| MCP schemas, descriptions, tool contract | `specs/03-mcp-contracts/TOOLS.md`, `specs/03-mcp-contracts/tools.schema.json` |
| SQLite schema | `specs/04-data-model/schema.sql` |
| Ordered implementation plan / completion gates | `specs/05-implementation-plan/IMPLEMENTATION_PLAN.md` |
| Test plan and actual verification status | `specs/06-test-specs/TEST_PLAN.md`, `docs/VERIFICATION_RESULTS.md` |
| Requirement -> implementation -> test | `specs/06-test-specs/TRACEABILITY.csv` |
| Three examples of AI assistance with independent checks | `docs/AI_WORKFLOW_EVIDENCE.md` |
| Changes to the initial specification | `specs/07-change-history/CHANGELOG.md` |
| Constraints and deferred production work | `docs/SUBMISSION_SUMMARY.md` |

## 5. Limitations and assumptions

- SQLite serializes writers, ensuring financial safety on one machine but limiting throughput; horizontal expansion across nodes would require PostgreSQL for ledger transitions and Redis for rate limiting.
- Fixed one-minute windows allow bursts at the window boundary; a Redis token bucket/sliding window is recommended in production.
- No actual OAuth implementation, remotely hosted HTTP MCP endpoint, load test, or real payment provider; these are explicitly out of scope for the local exercise.
- Production staff may hold multiple roles/nonprofits, which requires a membership model not present in the exercise.
- If dependencies are unavailable, tests importing MCP/LangGraph skip; **do not report MCP E2E as passed unless that integration test actually runs and passes**.
- See `docs/VERIFICATION_RESULTS.md` for commands run and what was unverified in this environment.

## 6. Production security design (not implemented)

For HTTP hosting, integrate with an existing OAuth authorization server. Validate access tokens with approved algorithms and current JWKS, issuer, audience, expiry and not-before; map token subject to current staff memberships and roles server-side. Enforce tenant-specific predicates, secure TLS, required scope, audit trails, and authenticated token-aware throttles. Reject missing or revoked permissions. For scale, replace SQLite with PostgreSQL atomic fund updates/unique idempotency keys and replace local rate limits with an atomic Redis limiter across stateless HTTP MCP replicas. Fail closed when authorization, ledger or limiter infrastructure is unavailable.
