# Bonterra take-home — specs

These are the working notes and contracts for the Emergency Assistance Funding assessment. The application itself lives outside this folder. This is a local MCP service built with Python, LangGraph and SQLite; it is not intended to be a deployed product.

## Files

- **`SPEC_INITIAL.md`** — scope, requirements, money and state rules, permissions, idempotency and rate limits. This is the v1.0 baseline, reformatted for readability.
- **`ARCHITECTURE.md`** — why the components are arranged this way and where transaction boundaries sit.
- **`TOOLS.md`** — the nine MCP tools, their inputs, outputs and errors.
- **`tools.schema.json`** — machine-readable tool contracts; unchanged from the uploaded archive.
- **`schema.sql`** — SQLite tables, constraints and indexes; unchanged from the uploaded archive.
- **`LANGGRAPH_FLOW.mmd`** — LangGraph flow diagram; unchanged from the uploaded archive.
- **`IMPLEMENTATION_PLAN.md`** — build order, dependencies and review checkpoints.
- **`TEST_PLAN.md`** — concrete acceptance tests, including concurrency and retry cases.
- **`TRACEABILITY.csv`** — requirement-to-code-to-test mapping; kept as CSV for checking, rather than converted into prose.
- **`CHANGELOG.md`** — why the specification changed after v1.0.

Start with `SPEC_INITIAL.md`, then `ARCHITECTURE.md` and `TOOLS.md`. The plan and tests describe how to check the implementation against the spec.

## Notes on scope

- The assessment has a three-hour active-work cap. Prioritize correctness and reproducibility over extra features.
- The implementation uses fixture identities and stdio. OAuth, hosted MCP and production scaling are design notes only.
- Signed cursor pagination is part of the previously documented v1.1 extension. It is **not** an explicit requirement of the original take-home. It remains documented here to match the existing implementation; removing it would be a separate behavior/contract change.
- The initial specification and change history are kept as distinct files so later edits do not hide changes in requirements.
- If this folder is included in the full project, submission evidence and actual test output belong in the project's `docs/` folder, not here.
