# MCP tools

All nine tools are discoverable through the Python MCP SDK. `tools.schema.json` is the machine-readable contract for their inputs and successful data. Check the exact installed MCP SDK API and pin it: SDK major versions can use different server classes (for example, `MCPServer` versus older `FastMCP` examples).

The server determines the caller's role and nonprofit. **Do not accept `role`, `actor_id` or `nonprofit_id` as tool arguments.** Tool descriptions should say what the tool does and which role is allowed to use it.

## Read tools — available to all three staff roles

- **`list_participants`**
  - Inputs: optional `limit` (1–50) and `cursor`.
  - Returns: `participants[]`, `next_cursor`.
  - Effect: read-only; results belong to the caller's nonprofit.
- **`list_funds`**
  - Inputs: optional `limit` and `cursor`.
  - Returns: `funds[]`, `next_cursor`.
  - Effect: read-only; only the caller's nonprofit.
- **`get_request`**
  - Input: `request_id`.
  - Returns: `request`.
  - Effect: read-only; unknown or other-nonprofit ID returns `NOT_FOUND`.
- **`list_requests`**
  - Inputs: optional `fund_id`, `participant_id`, `status`, `limit`, `cursor`.
  - Returns: `requests[]`, `next_cursor`.
  - Effect: read-only; filters and results are nonprofit-scoped.
- **`get_fund_summary`**
  - Input: `fund_id`.
  - Returns: `fund_summary` with server-calculated allocation, committed, paid and available values.
  - Effect: read-only.

## Write tools

- **`create_request`** — case worker
  - Inputs: `participant_id`, `fund_id`, `purpose`, `amount_cents`, `idempotency_key`.
  - Returns: `request`.
  - Effect: insert one `PENDING` request and its successful idempotency result. No fund reservation.
- **`approve_request`** — program manager
  - Inputs: `request_id`, `idempotency_key`.
  - Returns: `request`, `fund_summary`.
  - Effect: reserve the entire amount and mark the request `APPROVED` atomically; save idempotency result.
- **`reject_request`** — program manager
  - Inputs: `request_id`, `idempotency_key`.
  - Returns: `request`.
  - Effect: mark a pending request `REJECTED`; save idempotency result; funding unchanged.
- **`record_payment`** — finance staff
  - Inputs: `request_id`, `idempotency_key`.
  - Returns: `payment`, `request`, `fund_summary`.
  - Effect: add exactly one payment; mark `PAID`; move money from committed to paid in the same transaction; save idempotency result.

## Results and errors

Return structured results rather than relying on exception strings. For example:

```json
{"ok":true,"data":{"request":{"id":"req_A_001","status":"PENDING","amount_cents":30000}},"error":null}
```

```json
{"ok":false,"data":null,"error":{"code":"RATE_LIMITED","message":"Call quota exceeded","retryable":true,"retry_after_seconds":18}}
```

- **Every tool** may return `UNAUTHENTICATED`, `FORBIDDEN`, `VALIDATION_ERROR`, `RATE_LIMITED`, `TEMPORARILY_UNAVAILABLE` or `INTERNAL_ERROR`.
- **Resource lookups:** return `NOT_FOUND` for unknown/inaccessible records. Do not reveal other nonprofits' records.
- **`create_request`:** return `NOT_FOUND` for an inaccessible participant/fund; reject invalid purpose or amount before writing.
- **`approve_request`:** return `INVALID_TRANSITION` for a non-pending request or `INSUFFICIENT_FUNDS` when availability is too low.
- **`reject_request`:** return `INVALID_TRANSITION` for a non-pending request.
- **`record_payment`:** return `INVALID_TRANSITION` unless approved; a second payment with a different key returns `ALREADY_PAID`. A unique database constraint on payment `request_id` provides extra protection.
- **Every write:** same scoped idempotency key with changed payload returns `IDEMPOTENCY_CONFLICT`. Exact replay returns the earlier successful result after current identity/role checks and rate limiting, even if request state later changed.
- Domain errors are not retryable except `TEMPORARILY_UNAVAILABLE` (and `RATE_LIMITED`, which includes delay). Confirm that the chosen SDK marks error tool results correctly in the end-to-end test.
- Optional request tracing IDs must not disclose identity secrets.

## Pagination and amounts

The implemented v1.1 contract uses keyset pagination, sorted by `(created_at, id)` with a default limit of 20 and maximum of 50.

- A continuation cursor is opaque and signed so callers cannot alter it unnoticed.
- Bind cursors to the nonprofit and active filters; reject a mismatch.
- Avoid unbounded list queries. Advanced filtering can be dropped if the time limit requires it.
- This signed-cursor choice is **an enhancement added after the initial business spec**, not an explicit Bonterra requirement. It can be replaced by a simpler bounded list in a future change, but that requires updating the tool schema and tests together.
- All monetary inputs/outputs are integer USD cents. Calculate `available_cents` from trusted fund counters.
