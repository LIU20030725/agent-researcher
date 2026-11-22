# Local Next.js research UI

This is the pinned upstream `(gr)` paper interface adapted to the local research service. It preserves original English interface text, paper CSS, component layout, and locally installed Gelasio, Instrument Sans and JetBrains Mono families.

## Run

From the repository root, use `npm run build --prefix frontend`, then `npm run start --prefix frontend`. Open http://127.0.0.1:3100.

The server-side proxy defaults to `http://127.0.0.1:8767` and rejects writes. Before starting Next, set `RESEARCH_UI_BACKEND` to the explicitly selected loopback backend. Set `RESEARCH_UI_ALLOW_WRITES=1` only for an authorized backend. Starting Next does not start Python, change a database, or upgrade the existing 8765 service. An unavailable backend is reported explicitly. No key is placed in browser configuration.

## Workflows

Settings contains the complete research card, seven source selections, per-source queries, explicit local paths and source budgets. Model generation defaults off. Model call ceilings are configured on the backend; this UI never raises them automatically. Source presets and selected checkboxes stay synchronized.

The home page creates a task, opens a task/draft by ID, or saves a clarification without executing research. `/?task_id=…` and `/?draft_id=…` restore the corresponding route. Drafts preserve original wording, stable condition IDs, explicit change statements and version/hash launch binding. Unsaved changes and historical views cannot launch. Retry uses the same saved-card idempotency key.

Task pages show recorded lifecycle, reservations, snapshots, documents, quotes, coverage, condition assessments and host provenance. Explicit source and model recovery are separate. Historical snapshots do not fall back to current data. JSON exports the full task; Markdown exports the selected report and safe declared provenance. Missing historical reports cannot be exported.

Uploads, arbitrary MCP connections, Azure document operations, PDF/DOCX generation, deletion and automatic chat/search are unsupported and disabled. Original `/mocks` routes remain clearly labelled upstream design examples; real product routes never use their sample reports. The old upstream WebSocket module remains copied but is not imported by any application route.

## Verification and provenance

Run `npm run typecheck --prefix frontend`. Once an authorized preview is running, `node scripts/check_nextjs_ui.cjs` exercises the real built UI with intercepted API fixtures and writes screenshots plus `work/next-browser-checks.json`. These checks do not establish real persistence, paid-source availability or model quality.

See `UPSTREAM-NOTICE.md`, `UPSTREAM-LICENSE`, `PREPARATION.json` and `MIGRATION-MANIFEST.json` for the fixed source, attribution, local adaptations and hashes. `.next`, `out`, dependency folders and TypeScript caches are excluded from version control.
