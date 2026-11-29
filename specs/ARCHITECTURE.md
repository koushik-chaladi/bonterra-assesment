# Architecture notes

The aim is a small, testable MCP service. LangGraph is used for predictable command steps; it does not run an LLM or decide whether someone deserves assistance.

## Request path

```text
MCP client (stdio)
  -> typed MCP tool
  -> resolve fixture actor
  -> shared SQLite rate limiter
  -> read service OR LangGraph write flow
       validate -> authorize -> execute_atomic -> format
  -> structured MCP response
```

The diagram is in `LANGGRAPH_FLOW.mmd`.

- **MCP server:** exposes/discovers tools and handles the stdio protocol.
- **Identity resolver:** reads trusted process configuration and looks up the staff member's role/nonprofit.
- **Rate limiter:** rejects over-quota calls before they touch business state.
- **LangGraph:** runs the deterministic write steps.
- **Domain service:** implements request transitions, tenant checks, money rules and idempotency.
- **SQLite:** persists the requests, funds, payments, idempotency results and limiter counts.

The MCP transport should not own business logic. Keep the domain methods usable from tests without starting an MCP client.

## LangGraph write path

`CommandState` contains `action`, `args`, `trusted_actor` and optionally a result/error. The server—not the tool arguments—injects `trusted_actor`.

- **`validate`:** parse the action's Pydantic input. Reject invalid values with `VALIDATION_ERROR`.
- **`authorize`:** check the actor's role before running the command. Stop on denial.
- **`execute_atomic`:** call the domain service once for the entire transaction.
- **`format`:** return the standard structured success/error result.
- Invalid validation or authorization exits early through formatting.
- Read-only tools can call the read service directly, without LangGraph.

Do **not** split a fund update, request transition, payment row or idempotency write across separate LangGraph nodes. That would make a partially completed graph dangerous to retry. We also do not need a LangGraph checkpointer for these short, synchronous operations. A future checkpointer would not replace transaction-level idempotency.

## Transaction used for each write

Use a new SQLite connection per request. Turn foreign keys on, configure a busy timeout and initialize WAL during setup. Use an explicit `BEGIN IMMEDIATE` transaction.

1. Find an idempotency record scoped to nonprofit, actor, tool and key.
   - Same payload hash: commit/close and return the stored response.
   - Different hash: return `IDEMPOTENCY_CONFLICT` without writing.
2. Check that the request, participant or fund belongs to the actor's nonprofit and is in the expected state.
3. Apply the appropriate operation:
   - **Create:** insert `PENDING`; no fund change.
   - **Approve:** conditionally increase `committed_cents` only if sufficient balance exists; transition `PENDING → APPROVED`.
   - **Reject:** transition `PENDING → REJECTED`; no fund change.
   - **Pay:** transition `APPROVED → PAID`; insert one payment with unique `request_id`; decrease committed and increase paid by the same amount.
4. Save the successful response and payload fingerprint in the idempotency table.
5. Commit once. Roll back on any error.

`BEGIN IMMEDIATE` serializes competing local SQLite writers before their availability checks. The fund constraints provide a second safeguard. If the process dies before commit, the whole write rolls back. If it dies after commit, replaying the same key returns the committed result. Errors from a busy database should be sanitized and marked retryable.

Reconciliation tests should compare fund counters with the amounts in approved and paid requests.

## Rate limiter

Use a separate short SQLite transaction before any domain operation. The limiter checks actor, nonprofit and global buckets for the call category (read/write) and increments all or none. It operates across local processes sharing the same database.

- Accepted calls use a slot even when the business operation fails or replays a previous idempotency key.
- `RATE_LIMITED` responses provide `retry_after_seconds`. A write retried later keeps its original idempotency key.
- Remove expired buckets opportunistically outside the critical path.
- Missing/unknown fixture actors are rejected before the limiter.

## Production changes, not part of this assessment

SQLite is fine for a local demo and concurrent processes on one machine. It is not a claim of horizontal scaling across hosts.

For a hosted service, the main changes would be:

- Stateless HTTP MCP replicas with OAuth token validation and server-resolved tenant membership.
- PostgreSQL transactions, fund-row locks or conditional balance updates, uniqueness constraints and a transactional idempotency record.
- A shared Redis token-bucket limiter using server time, plus edge-level abuse protection. If Lua updates multiple keys on Redis Cluster, keep them in one hash slot; otherwise explicitly accept/document partial quota consumption in a staged scheme.
- Connection pools, audit/reconciliation jobs, tenant-aware metrics, capacity/load tests and carefully defined latency targets before making performance claims.
- Fail closed for writes during database/limiter outages; do not silently bypass safety controls.
