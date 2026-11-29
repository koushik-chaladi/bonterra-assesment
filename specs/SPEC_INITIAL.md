# Emergency Assistance Funding — initial specification (v1.0)

- **Written:** 29 November 2026, before implementation.
- **Basis:** Bonterra take-home and its accompanying instructions.
- **Scope:** local, headless MCP server; Python, LangGraph and SQLite; synthetic data; USD only.
- **History:** this is the original requirements baseline in a cleaner format. The numbered requirement IDs and intended behavior have not been changed. See `CHANGELOG.md` for later additions.

## What we are building

Staff at a nonprofit need to request help with essential expenses, decide whether to fund those requests, record simulated payments and see how much grant money remains.

- **Case worker:** creates assistance requests.
- **Program manager:** approves or rejects pending requests.
- **Finance staff:** records payments against approved requests.
- **All three:** can look up participants, funds, requests and summaries, but only for their own nonprofit.
- For the local exercise, a fixture staff identity belongs to exactly one nonprofit and has one role.

The main goals are correct fund accounting, safe retries, concurrent approval protection, clear MCP contracts, persistent local data, role/nonprofit isolation, a working rate limiter and tests that can reproduce these guarantees.

Out of scope: UI, real payments/banking, partial payments, refunds, cancellations, participant intake, grant applications, an LLM or custom AI agent, MCP prompts/resources, OAuth implementation and cloud hosting. LangGraph coordinates predefined steps; it does not make business decisions.

## Requirements

### Request handling and reads

- **FR-01:** All staff can look up participants and funds belonging to their nonprofit.
- **FR-02:** A case worker can create a `PENDING` request for an existing participant and fund in the same nonprofit. The request has a purpose and a positive amount in integer USD cents. It cannot be edited after submission. Creation does not reserve money.
- **FR-03:** A program manager can approve a `PENDING` request only when the whole amount is available. The status change and reservation commit together.
- **FR-04:** A program manager can reject a `PENDING` request without changing the fund balance.
- **FR-05:** Finance staff can record one full payment for an `APPROVED` request. The payment row, status change and transfer from committed to paid happen in one transaction.
- **FR-06:** All staff can get a request, list requests and read a funding summary. Each lookup must be scoped to the caller's nonprofit.
- **FR-07:** Every write takes a client-generated idempotency key. Replaying the same key with the same caller, tool and arguments returns the stored successful response without repeating the write. Reusing that key with different arguments fails.
- **FR-08:** Invalid, unauthorized, rate-limited and insufficient-funds calls must not alter business records.
- **FR-09:** MCP tools must expose validated inputs, structured outputs and stable error codes.

### Access, rate limiting and reliability

- **SEC-01:** The server reads the trusted fixture identity from launcher/environment settings, then resolves its role and nonprofit. Missing or unknown identities are rejected. Tool arguments, prompts and stored text cannot change the actor.
- **SEC-02:** Check the actor's role for each operation and enforce nonprofit ownership for all reads/writes. Cross-nonprofit lookups must not reveal whether another nonprofit's record exists.
- **RL-01:** Enforce actor, nonprofit and global rate limits before the business operation. A rejected call returns `RATE_LIMITED` with `retry_after_seconds`.
- **RL-02:** Limits must be shared by local processes using the same SQLite database; an in-memory-only counter is not sufficient.
- **NFR-01:** Store and calculate money as integer cents, never floating point.
- **NFR-02:** Data survives server restarts. Seed/reset is explicit and separate from normal startup.
- **NFR-03:** Two concurrent approvals against one fund must never reserve more than its allocation, including from separate database connections/processes.
- **NFR-04:** Use MCP stdio locally, write protocol messages to stdout and logs to stderr, and pin runtime dependencies.
- **NFR-05:** Describe how the service could later use HTTP MCP, PostgreSQL and Redis. Do not claim the local SQLite implementation is horizontally scalable across hosts.
- **VER-01:** Test allowed/invalid transitions, money calculations, duplicate keys, failures, access controls, rate-limit boundaries and concurrent approvals.
- **VER-02:** Include at least one automated MCP end-to-end test that discovers the tools and runs create → approve → pay → summary with the appropriate fixture identities.

## Request and fund rules

The only request states are `PENDING`, `APPROVED`, `REJECTED` and `PAID`.

- `PENDING → APPROVED`: reserve the full request amount.
- `PENDING → REJECTED`: no balance change.
- `APPROVED → PAID`: move the full amount from committed to paid.
- `REJECTED` and `PAID` are terminal. Requests cannot be edited or deleted.
- Creating a request does not affect funding. Rejection does not affect funding.

Each fund stores `allocation_cents`, `committed_cents` and `paid_cents`.

```text
available_cents = allocation_cents - committed_cents - paid_cents
```

- Approval increases `committed_cents` by the request amount.
- Payment decreases `committed_cents` by that amount and increases `paid_cents` by the same amount. **Availability does not fall a second time.**
- Keep all counters nonnegative and enforce `committed_cents + paid_cents <= allocation_cents`.
- In tests, reconcile `committed_cents` with approved requests and `paid_cents` with paid requests. Pending/rejected requests do not count.

## Idempotency and failures

- Each mutation requires a printable `idempotency_key` of 16–128 characters.
- A key is unique within `(nonprofit_id, actor_id, tool_name, idempotency_key)`.
- Hash the canonical JSON arguments (excluding the key) using SHA-256.
- In **one database transaction**, perform the business change, write the idempotency record and store the successful response. The transaction also covers the fund counters and payment insertion where applicable.
- A matching retry returns the original response even when the request has since changed state. A mismatched payload returns `IDEMPOTENCY_CONFLICT`.
- Domain failures roll back and are **not** cached. A retry after failure checks the current state again.
- Using a new key does not permit a second approval or payment. If the response was lost after commit, retrying the original key safely retrieves it.
- Database-busy conditions should become retryable errors without partial business changes.

Use these stable error codes: `VALIDATION_ERROR`, `UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `INVALID_TRANSITION`, `INSUFFICIENT_FUNDS`, `ALREADY_PAID`, `IDEMPOTENCY_CONFLICT`, `RATE_LIMITED`, `TEMPORARILY_UNAVAILABLE`, `INTERNAL_ERROR`. Return structured errors without sensitive internal details or another nonprofit's data.

## Rate limits

These are exercise defaults, not business-approved quotas. The local implementation uses **fixed 60-second windows** backed by SQLite.

- **Per staff member:** 60 reads/minute; 12 writes/minute.
- **Per nonprofit:** 300 reads/minute; 60 writes/minute.
- **Global:** 1,000 reads/minute; 1,000 writes/minute.

For every call reaching the limiter:

- Resolve the trusted actor first. Missing/unknown identities never reach the limiter.
- Use `BEGIN IMMEDIATE` to check actor, nonprofit and global buckets together. Increase all three counts only if all three allow the call.
- If any bucket is full, increase none and return `RATE_LIMITED` with the maximum relevant time until reset.
- Count admitted calls even if the domain operation later fails or the idempotency key is a replay. A rate-limited call never starts a business write.
- Use trusted actor/nonprofit IDs, not values supplied by the MCP client.

Fixed windows can allow bursts near window boundaries. Before HTTP production rollout, add transport-edge abuse controls and a central Redis-backed atomic token-bucket limiter.

## Input checks, local identities and open questions

- Reject zero/negative amounts, floats and booleans for `amount_cents`.
- Purpose must contain 1–500 nonblank characters.
- Validate IDs, tenant ownership and request status values.
- List limits must be between 1 and 50; use UTC timestamps.
- Select the local actor using `MCP_ACTOR_ID` at launch. The demo uses several fixture subprocesses against one persistent database.
- Roles are checked on the server regardless of what the client says.

Questions to confirm with the business (local assumptions in parentheses):

- Can staff have multiple roles or nonprofit memberships? (**No**, one of each.)
- Can rejected requests be retried or edited? (**No**.)
- Should a second approve/pay with a new key be a no-op or an error? (**Error**, no side effect.)
- Should an insufficient-funds failure be cached under its key? (**No**.)
- What are the real rate quotas, data volumes and retention needs? (**Use the exercise defaults above**.)
- Can fund allocations be increased later? (**No**, not in this version.)

## Production authentication (design only)

A hosted HTTP MCP server would use the organization's existing OAuth provider instead of fixture environment identities.

- Validate bearer signatures using the issuer's trusted JWKS and an allowed algorithm set.
- Check issuer, audience, expiry, not-before and required scopes.
- Map the token subject to an active staff membership and the nonprofit's permissions in the application database. Deny unknown or revoked membership; invalidate cached membership safely.
- Enforce tenant predicates on every record and use database-supported tenant isolation where appropriate.
- Require TLS, protect against transport-level abuse, audit writes, and never log tokens.
- Use a shared Redis limiter across replicas, support signing-key rotation and run authorization integration tests before deployment.
- Tool arguments never establish identity or grant permission.
