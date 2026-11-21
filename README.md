# Codex Research — M0/M1 development slice

The scope authority is `../search-research-plugin-plan/第一版方案.md` v0.10. This is not a release. The official GPT Researcher checkout is pinned by `upstream.lock.json`. Its static frontend is served without changing upstream source. Next.js is retained too; final frontend recognition/acceptance remains pending.

## Run locally (Windows)

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.lock.txt
uv pip install --python .venv/Scripts/python.exe --no-deps -e .
.venv/Scripts/python.exe -m uvicorn research_service.app:app --host 127.0.0.1 --port 8765
```

Public Bilibili operations require `bili` from bilibili-cli **0.6.2** in PATH. The adapter verifies its version before its first call, never logs in, never requests subtitles/comments, and never reads browser cookies. A missing/mismatched executable fails closed. Upstream clone recovery: clone the official repository to `upstream/`, then `git -C upstream checkout --detach ddd4db36208d9c8e49f3b2436efda97baecb5433`. Do not update to main silently.

Open `http://127.0.0.1:8765/` for an original UI preview. Native upstream model research is intentionally disabled until a free-source/model policy is configured and validated. Task links returned by the API render collected metadata in the original progress/report areas.

Python 3.12+ is required by the pinned GPTR runtime (verified on 3.12.11). To reproduce the separately checked engine environment, install `requirements.gptr.lock.txt`, then install `./upstream` with `--no-deps -e`. Upstream's optional MCP retriever currently warns about missing `langchain_mcp_adapters`; our MCP stdio service is separate and has passed protocol checks. Upstream MCP retrieval stays disabled.

## Shared HTTP/MCP contract

`POST /api/research` accepts `ResearchBrief` (`research_service/models.py`), immediately returns a task ID, revision and view URL. Example:

```json
{"query":"工业视觉","hard_conditions":["必须本地部署"],"sources":["bilibili","web"],"max_results":2,"max_source_calls":3}
```

`GET /api/research/{id}`, `POST .../{id}/cancel`, `POST .../{id}/revise`, `GET .../{id}/export?format=json|markdown` and `GET /api/sources` share one SQLite service. OpenAPI is at `/docs`. MCP runs with `.venv/Scripts/python.exe -m research_service.mcp_server`; it calls the running service, not a second worker/database. Current seven tools: create_research, get_research, get_results, cancel_research, revise_research, export_results, get_source_status. Host plugin registration is not yet acceptance-tested.

Each dispatched source call reserves budget durably first. No automatic retries. Cancellation kills the CLI process and retains unknown remote outcomes. Restart marks unfinished tasks waiting_for_input. Resume is not implemented yet. Revision appends hard conditions and reuses documents; semantic assessment and supplemental search remain pending, explicitly partial. Direct stale storage saves raise `StaleTaskError`; HTTP maps this to 409. Active-task revision is refused; cancellation awaits the worker before saving.

## Honest limits and remaining scope

Completed metadata discovery is not completed GPT Researcher synthesis. Video title/description cannot establish local deployment or licensing. `published_at=null` means the locked CLI did not provide a publication value; no date-filter claim is made. Web, X, YouTube and patents are currently unconfigured without network calls. GPTR scholarly/local modes remain required future work, not removed scope.

The `arxiv` source now uses the public Atom API, preserving paper IDs, publication/update dates, authors and abstracts. It distinguishes failed requests from successful empty feeds, sends no paid API calls and never claims to have read the full paper. Bilibili CLI 0.6.2 drops publication timestamps from its output; preserving those requires a project-owned thin wrapper in a later iteration, not edits to the global pipx install.

Before enabling GPTR, enforce cost guards below internal search/scraping/embedding dispatch; reject unknown retrievers (upstream otherwise falls back to Tavily), set CONTEXT_FILTER=keyword, disable image generation and paid ASR, and bind explicit model/token budgets. Observer callbacks are telemetry, not enforcement. No model API call or paid source has been made by this slice.

Reports are in `reports/coding-*`; role state in `coordination/coding-status.json`. Independent test ownership remains under `tests/` and `reports/testing-*`.
