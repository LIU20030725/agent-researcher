# Local Next.js research UI

This is the pinned upstream `(gr)` paper interface adapted to the local research service. It preserves Chinese interface text (user-requested localization; protocol values and user/source prose unchanged), paper CSS, component layout, and locally installed Gelasio, Instrument Sans and JetBrains Mono families.

## Run

From the repository root, use `npm run build --prefix frontend`, then `npm run start --prefix frontend`. Open http://127.0.0.1:3100.

For this installed project's existing local service on port 8765, run `powershell -File scripts/start-next-ui.ps1` from the repository root. This explicitly enables local task writes, keeps model generation off by default, and starts the new UI on port 3100. The existing Python service must already be running. Stop this foreground UI with Ctrl+C.

The server-side proxy defaults to `http://127.0.0.1:8767` and rejects writes. Before starting Next, set `RESEARCH_UI_BACKEND` to the explicitly selected loopback backend. Set `RESEARCH_UI_ALLOW_WRITES=1` only for an authorized backend. Starting Next does not start Python, change a database, or upgrade the existing 8765 service. An unavailable backend is reported explicitly. No key is placed in browser configuration.

## Workflows

Settings contains the complete research card, seven source selections, per-source queries, explicit local paths and source budgets. Model generation defaults off. Model call ceilings are configured on the backend; this UI never raises them automatically. Source presets and selected checkboxes stay synchronized.

The home page creates a task, opens a task/draft by ID, or saves a clarification without executing research. `/?task_id=…` and `/?draft_id=…` restore the corresponding route. Drafts preserve original wording, stable condition IDs, explicit change statements and version/hash launch binding. Unsaved changes and historical views cannot launch. Retry uses the same saved-card idempotency key.

Task pages show recorded lifecycle, reservations, snapshots, documents, quotes, coverage, condition assessments and host provenance. Explicit source and model recovery are separate. Historical snapshots do not fall back to current data. JSON exports the full task; Markdown exports the selected report and safe declared provenance. Missing historical reports cannot be exported.

Uploads, arbitrary MCP connections, Azure document operations, PDF/DOCX generation, deletion and automatic chat/search are unsupported and disabled. Original `/mocks` routes remain clearly labelled upstream design examples; real product routes never use their sample reports. The old upstream WebSocket module remains copied but is not imported by any application route.

## Verification and provenance

Run `npm run typecheck --prefix frontend`. Once an authorized preview is running, `node scripts/check_nextjs_ui.cjs` exercises the real built UI with intercepted API fixtures and writes screenshots plus `work/next-browser-checks.json`. These checks do not establish real persistence, paid-source availability or model quality.

See `UPSTREAM-NOTICE.md`, `UPSTREAM-LICENSE`, `PREPARATION.json` and `MIGRATION-MANIFEST.json` for the fixed source, attribution, local adaptations and hashes. `.next`, `out`, dependency folders and TypeScript caches are excluded from version control.

## 中文界面与修复

真实产品路由已中文化；协议枚举、原始接口诊断、用户需求和来源内容保持原值。未记录耗时显示“未记录”，只展示已记录的来源/模型阶段。条件表使用所选版本的模型建议并保留字面排除信息；切换版本重置来源筛选。此轮仅完成类型检查，需停服后重建并由独立测试验证。

## 独立验证构建（不覆盖运行中的 .next）

仅构建：在 PowerShell 设置 `$env:RESEARCH_UI_DIST_DIR='.next-verify'`，然后运行 `npm run build --prefix frontend`。配置仅允许 `.next` 和 `.next-verify`，其他路径会直接报错。此步骤不启动服务。

新构建确认完成后，由用户停止原有前端，再手动运行 `./scripts/start-next-ui.ps1 -VerifiedBuild`。启动脚本检查所选目录的 BUILD_ID；默认不带参数仍使用 `.next`。脚本不会自动停止任何进程。
