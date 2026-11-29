# Changes to the spec

- **v1.0 — 29 Nov 2026, before coding.** Wrote the first requirements baseline in `SPEC_INITIAL.md`: roles, budget calculations, allowed transitions, nine tools, tenant checks, idempotency, rate limits, tests and production authentication notes.
- **v1.1 — 29 Nov 2026, implementation alignment.** Added the `app_config` table and a reset-time random secret for signed HMAC pagination cursors. The aim was to verify tenant- and filter-bound continuation tokens across local MCP processes rather than trust a client-supplied offset. Signed pagination was an implementation enhancement, not an original Bonterra requirement.
- **v1.2 — 29 Nov 2026, tool output cleanup.** Switched MCP tool result typing from a plain `dict` to a Pydantic `ToolResponse` containing `ok`, `data` and `error`. The examples and schema remain in `TOOLS.md` and `tools.schema.json`.
- **Editorial reorganization — 29 Nov 2026.** Removed the seven numbered folders, flattened the spec files into one directory and replaced Markdown tables with bullets. Corrected internal file references. Requirement IDs, role rules, financial behavior, rate limits, schema/JSON content and test scenarios remain the same. `TRACEABILITY.csv` remains machine-readable.

No business workflow was added or removed in these changes. The only valid status transitions remain `PENDING → APPROVED`, `PENDING → REJECTED` and `APPROVED → PAID`. Payment is full amount only; nonprofit isolation, idempotency scope and atomic budget behavior are unchanged.
