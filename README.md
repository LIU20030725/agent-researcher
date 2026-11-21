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

Each dispatched source call reserves budget durably first. No automatic retries. Cancellation kills the CLI process and retains unknown remote outcomes. Restart marks unfinished tasks waiting_for_input. Resume is not implemented yet. Revision appends hard conditions and reuses documents. Explicit supplemental_queries plus additional_source_calls search only requested sources, with a separate per-revision cap; semantic condition assessment remains unverified. Direct stale storage saves raise `StaleTaskError`; HTTP maps this to 409. Active-task revision is refused; cancellation awaits the worker before saving.

## Honest limits and remaining scope

Completed metadata discovery is not completed GPT Researcher synthesis. Video title/description cannot establish local deployment or licensing. `published_at=null` means the locked CLI did not provide a publication value; no date-filter claim is made. Web has a keyless public adapter but no successful live search on this machine yet. X, YouTube and patents remain subject to explicit configuration and live validation. GPTR scholarly/local modes remain required future work, not removed scope.

The `arxiv` source now uses the public Atom API, preserving paper IDs, publication/update dates, authors and abstracts. It distinguishes failed requests from successful empty feeds, sends no paid API calls and never claims to have read the full paper. Bilibili CLI 0.6.2 drops publication timestamps from its output; preserving those requires a project-owned thin wrapper in a later iteration, not edits to the global pipx install.

arXiv shares one serial gate across tasks, with at least three seconds between starts. Waiting cancellation consumes no call reservation. `source_queries: {"arxiv":"anomaly detection"}` separates concise scholarly search terms from the full user brief; long questions require explicit terms. Returned IDs are validated; fetch accepts latest version for a versionless ID but rejects another paper or a different explicitly requested version.

## GPTR model integration (not yet live validated)

`generate_report: true` opts into the actual pinned GPTR planner/writer after sources are read. Set `RESEARCH_MODEL_CONFIG` to an explicitly approved local JSON file with `base_url` (HTTPS OpenAI-compatible API prefix), `model`, `api_key_env` (environment variable name, never the secret), `max_model_calls`, `max_output_tokens` (per request) and `max_total_input_bytes` (total serialized request bytes). The user's gateway compatibility, model and credentials still need verification. Do not assume an available API key or use Codex's subscription credentials.

The worker receives only the explicit model key and minimal OS/network settings. It uses a registered saved-evidence retriever, explicit local keyword filtering, no source/embedding/image network dispatch, and one bounded model dispatcher. Input bytes are a transport-size budget, **not** a claim of exact input token counting. The maximum output token reservation is calls × per-request cap; actual usage is recorded only when returned by the provider. Custom gateway monetary cost is unknown. The worker never retries after a failed/unknown model request; upstream retries hit the closed dispatcher without new network sends. Per-request reservations are fsynced to `state/model-ledgers` before dispatch, so cancellation/timeout cannot erase possible spend. SQLite stores maximum reservations before starting the worker. A previous journal prevents automatic repeated generation for the same task revision.

Offline child-process tests passed with fixture model responses (not a real model benchmark). Native online GPTR web discovery, full provider guard review, model compatibility and original UI research regression remain unaccepted.

Before enabling GPTR, enforce cost guards below internal search/scraping/embedding dispatch; reject unknown retrievers (upstream otherwise falls back to Tavily), set CONTEXT_FILTER=keyword, disable image generation and paid ASR, and bind explicit model/token budgets. Observer callbacks are telemetry, not enforcement. No model API call or paid source has been made by this slice.

Reports are in `reports/coding-*`; role state in `coordination/coding-status.json`. Independent test ownership remains under `tests/` and `reports/testing-*`.

## Local files, public web and plugin packaging

Local inputs require explicit `local_files` and a service environment `RESEARCH_LOCAL_ROOTS` containing a JSON array of authorized absolute directories. There is no directory discovery. Text/Markdown and PDF text layers are supported; each extraction preserves truncation and line/page locations. Local reads do not spend remote call budget. The immutable byte sha256 differs from the canonical extracted-content hash. Absolute selection paths and local location metadata are excluded from the model worker payload.

`source_urls` skips web search and reads the listed public URLs. Public DNS is checked then pinned to the numeric connection address; redirects are not automatically followed. The direct public-web probe failed on this machine. `RESEARCH_WEB_PROXY` optionally names an existing, credential-free HTTP loopback proxy: the adapter CONNECTs to an already-validated public numeric target, retaining the original hostname for TLS. This controlled proxy route has only offline tests; no live search acceptance yet. Ambient proxy variables do not bypass destination validation.

The repo marketplace is `.agents/plugins/marketplace.json`. Run `python scripts/package_plugin.py` to rebuild the small package under `plugins/codex-research-local`; it copies only the manifest, MCP wiring and workflow. This local-development package deliberately references the workspace virtualenv/runtime and is not a standalone relocatable release. It never copies .env, state, model journals, upstream or .venv into the plugin cache.

Install with `codex plugin marketplace add <absolute-project-root>`, then `codex plugin add codex-research-local@research-codex-local`. List with `codex plugin list --marketplace research-codex-local --json`. For refresh, rebuild the package, remove and re-add the same plugin, and compare cached manifest/skill hashes. Remove with `codex plugin remove codex-research-local@research-codex-local`; remove the catalog with `codex plugin marketplace remove research-codex-local`. Uninstalling the plugin does not delete research data or stop an active service. The launcher checks the application build hash; a stale running service triggers an explicit restart message and is never killed automatically. Finish/cancel tasks before restarting it.

Isolated installation was verified with the installed desktop Codex binary 0.169.0-alpha.11.1 using a task-specific child-process configuration directory; this did not install into the user's active global configuration. Cached MCP wiring also initialized and listed seven tools from an unrelated cwd. This is distinct from discovery in the current desktop chat, which remains untested. Package layout reference: https://developers.openai.com/plugins/build/plugins .

### Explicit recovery and optional free search

`POST /api/research/{task_id}/resume` and MCP `resume_research` accept `mode=sources` (explicit supplemental queries/new source budget), `mode=report` (saved sources, explicit model_call_limit), or `mode=assessment` (trusted earlier report retained, at most one assessment). Model modes still require the authorized model configuration and never exceed its ceiling. Unknown prior requests remain in revision history; no automatic retry. GET /api/research and MCP list_research return recent task summaries.

New Bilibili tasks use bounded raw public API calls: prepare + search + each detail. Configure BILIBILI_RAW_PYTHON explicitly to an existing interpreter with bilibili-api-python17.4.2. Legacy CLI is opt-in and its operation count is not an HTTP ceiling.

Tavily is an explicit web_backend=tavily option, not a fallback. Configure TAVILY_API_KEY and TAVILY_ENABLED=1, TAVILY_FREE_ONLY=1, TAVILY_PAYGO_DISABLED_CONFIRMED=1 only for a user-confirmed free account with PAYGO off. Each search checks /usage free plan and zero PAYGO limit/usage; that response does not itself expose a PAYGO switch. Usage check + basic search take2 HTTP reservations and1 conservative local credit reservation. Local credit cap1000 currently has no automatic reset. Missing/ambiguous configuration fails closed; no real Tavily account has been tested.
