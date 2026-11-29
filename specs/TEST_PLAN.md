# Tests and acceptance cases

Tests use synthetic fixture data. A reset creates:

- **`NP_A`:** fund `F_A` with 100,000 cents; participant `P_A1`; staff `A_CASE`, `A_MANAGER_1`, `A_MANAGER_2` and `A_FINANCE`.
- **`NP_B`:** fund `F_B` with 50,000 cents; participant `P_B1`; staff `B_CASE`, `B_MANAGER` and `B_FINANCE`.
- Normal server startup must **not** reset any of these records.

## Request flow and money

- **AT-01 — Create (FR-02, NFR-01):** `A_CASE` creates a $300 request (`amount_cents=30000`) against `F_A`. It is `PENDING`; available funds remain 100,000 cents.
- **AT-02 — Approve (FR-03):** `A_MANAGER_1` approves AT-01. Committed becomes 30,000; paid stays 0; available becomes 70,000 cents.
- **AT-03 — Pay (FR-05):** `A_FINANCE` pays AT-02. Committed becomes 0; paid becomes 30,000; available remains 70,000 cents. Exactly one payment row exists.
- **AT-04 — Reject (FR-04):** Reject a separate pending request. The fund balance does not change and no payment is created.
- **AT-05 — Insufficient funds (FR-03, FR-08):** A fresh `F_A` cannot approve a pending request for 100,001 cents. Request stays `PENDING`; fund is unchanged.

## Retries, transactions and concurrency

- **AT-06 — Exact retry (FR-07):** The same actor/tool/key/payload used to create a request returns the same ID and response; there is still just one request.
- **AT-07 — Key conflict (FR-07):** Reuse the key with a different amount. Return `IDEMPOTENCY_CONFLICT`; do not create anything or change a balance.
- **AT-08 — Payment retry (FR-05, FR-07):** Same payment key returns the same payment ID. A different key after payment returns `ALREADY_PAID`. Payment count and fund totals do not change.
- **AT-09 — Repeated approval (FR-03, FR-08):** Approving an already approved request with a new key returns `INVALID_TRANSITION` and does not reserve money again.
- **AT-10 — Competing approvals (NFR-03):** Against a fresh 100,000-cent `F_A`, make two pending requests for 70,000 cents each. `A_MANAGER_1` and `A_MANAGER_2` approve concurrently using different connections. Exactly one succeeds. Final committed = 70,000; available = 30,000; never negative.
- **AT-19 — Rollback (FR-08, NFR-02):** Inject an exception after updating the fund but before completing the request/idempotency record. Everything rolls back; retrying the same key can succeed.
- **AT-21 — Reconciliation (FR-03, FR-05):** After each transition, compare fund committed/paid counters to the approved/paid requests. Always have `committed + paid <= allocation`.

## Access and validation

- **AT-11 — Roles (SEC-01, SEC-02):** Case worker cannot approve/pay; manager cannot create; finance staff cannot approve. Denied calls leave business tables unchanged.
- **AT-12 — Tenant boundary (SEC-02, FR-06):** `NP_A` staff cannot read, approve or pay an `NP_B` request or access its fund/participant. Respond `NOT_FOUND`; do not reveal whether the record exists.
- **AT-13 — Unknown actor (SEC-01):** Missing or unknown `MCP_ACTOR_ID` is rejected without a write.
- **AT-14 — Input validation (FR-02, NFR-01):** Reject 0, negative, boolean and floating-point cent values; blank/overlong purpose; unknown participant; participant/fund from different nonprofits.

## Rate limits

- **AT-15 — Write limit (RL-01, RL-02):** With a clean limiter window, `A_CASE` can make 12 writes; the 13th gets `RATE_LIMITED`, a 1–60 second retry delay and no extra request. Use fresh valid input/keys for each call.
- **AT-16 — Read and aggregate limits (RL-01):** A staff member gets 60 reads/minute; the 61st is rejected. Use reduced test quotas to verify nonprofit and global buckets cannot be bypassed by using several actors.
- **AT-17 — Parallel quota check (RL-01, RL-02):** Competing threads/connections for a 12-slot bucket admit exactly 12. Failed reservations increment none of the actor/nonprofit/global counters.
- **AT-18 — Window reset (RL-01):** New fixed window permits calls again. Denied writes leave business state unchanged; a retry can use its original idempotency key.

## MCP integration

- **AT-20 — Real MCP path (VER-02):** An MCP client discovers all nine tools; separate fixture identities create, approve and pay a request; then query the summary and assert exact balances. Each process uses the same database path.

## Running and reporting checks

Start with database constraints and service tests, then authorization/limiter tests, MCP tool discovery and subprocess E2E, and finally concurrency/reconciliation checks. Save the exact commands and actual pass/fail/skip counts. Report checks that could not run. This file is an acceptance **plan**, not proof that the tests have run.
