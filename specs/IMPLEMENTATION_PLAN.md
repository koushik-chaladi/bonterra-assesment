# Implementation plan

The take-home allows **three hours of active work total**, including writing the spec, using AI, coding and testing. The durations below are a plan, not a claim about time actually spent.

- **T-01 — Save the initial spec (35 min).** Review states, permissions, money rules, API contracts, data model and acceptance cases. Save the baseline before coding. No dependencies.
- **T-02 — Database and fixture data (25 min).** After T-01, create the SQLite schema, repository and separate seed/reset command. Verify keys, constraints, two nonprofits and persistence across normal starts.
- **T-03 — Domain operations (30 min).** After T-02, implement atomic create/approve/reject/pay and idempotency. Check budgets, duplicate payments, exact-key replay and changed-payload conflicts.
- **T-04 — Identity and limits (20 min).** After T-02, implement fixture identity resolution, role/nonprofit checks and the shared SQLite limiter. Check all three quota scopes and denied access.
- **T-05 — LangGraph and MCP (30 min).** After T-03/T-04, wire deterministic command nodes and nine discoverable MCP tools. Verify structured schemas/errors and that logs do not enter protocol stdout.
- **T-06 — End-to-end verification (25 min).** After T-05, exercise the real MCP client using several fixture identities and one database. Test tenant isolation and competing approvals.
- **T-07 — Submission notes (15 min).** After T-06, record exact commands/results, requirement traceability, AI evidence, limitations and unfinished work. Keep narrative documentation around three pages, excluding schema/code/test output.

## Priority if time runs short

Correct financial transactions, role/nonprofit checks, idempotency, required tools, MCP E2E and rate limiting come first. Skip optional polish. Do not add an LLM, Kafka, Docker, cloud infrastructure, Redis or a UI. Stop at the three-hour cap and state what is unfinished.

## Using a coding assistant

- Give it one task at a time with the relevant spec section, dependencies, allowed files and expected tests.
- Do not ask it to change unrelated code. Review any changes to SQL transactions and authorization personally.
- Run the tests independently; do not treat generated code or suggested tests as proof that something works.
- Keep three short real examples: help with spec analysis, a coding/planning task, and debugging or verification. Record prompt context, what changed and the evidence used to check it. Do not invent errors or corrections.

Possible prompts (examples only, not a record of prompts actually sent):

- "Check this v1 specification for conflicting state transitions and suggest acceptance tests. Do not edit source code."
- "Implement T-03 only in the domain service and repository. Keep each financial change in one transaction and add retry/concurrency tests."
- "Given this actual failing test output, suggest the smallest fix. Explain which money invariant it protects."

Resolve and pin compatible versions of the MCP Python SDK, LangGraph, Pydantic and pytest when building the application. Verify imports and a real MCP E2E call with those versions. The standalone specs do not themselves carry a runtime lockfile.
