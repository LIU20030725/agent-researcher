# Independent acceptance tests

Run the maintained offline regression set with `python scripts/verify.py` from
the repository root after preparing the pinned upstream checkout, Python 3.12
dependencies, and `npm ci --prefix frontend`. Use `--output verification.json`
to save structured results. CI runs the same entry point. Live platform and host
acceptance are separate from this set.

These scripts record **iteration-specific snapshots**, including historical failures. They are not one current-green suite. Read each matching `reports/testing-*.html` and JSON for the tested source hashes, assumptions, and limitations. Plans explicitly marked `prepared_not_executed` are not execution evidence.

Run Python scripts with the prepared project Python 3.12 environment from the repository root, for example:

```powershell
.venv/Scripts/python.exe tests/testing_privacy_040.py
```

The environment must already contain the pinned editable project, pinned GPT Researcher checkout and locked dependencies. These tests do not authorize downloads, paid APIs, live models, or access to private user documents. Worker harnesses replace model HTTP and block socket/DNS; synthetic credentials and text sentinels are intentional. Avoid running historical scripts indiscriminately: some early HTTP/MCP tests target the existing local service and create synthetic tasks. `testing_arxiv_005.py --live` performs real public arXiv calls and requires separate authorization; do not enable it as part of offline regression.

Useful recent entry points:

| Script | Scope |
|---|---|
| `testing_resume_026.py` | Actual ASGI/service/SQLite assessment-only resume with fake worker HTTP |
| `testing_tavily_027.py` | Offline quota concurrency/reopen/timeout boundaries |
| `testing_mcp_029.py` | MCP function/dispatcher and ASGI route boundaries |
| `testing_prompt_038.py` | Actual GPTR native prompts, Tone and bounded model requests |
| `testing_associations_034.py` | Source associations and revision evidence snapshots |
| `testing_history_ui_035.cjs` | Installed Edge headless, isolated browser fixture and actual extension JS |
| `testing_exclusion_036.py` | Deterministic source exclusion and actual fake model requests |
| `testing_detailed_037.py` | Actual original Detailed/parser/keyword flow and interrupted-worker artifact |
| `testing_privacy_040.py` | Threaded diagnostic privacy and Detailed focused regression |

The browser test uses an already-installed Playwright package and Edge executable at explicit local paths. Adapt these paths to an equivalent prepared installation; no packages are bundled. It isolates extension behavior from original upstream scripts, so it is not the live UI integration verdict.

For installer testing, first run `testing_installer_fixture.py`, then `testing_installer_031.py`. This creates an isolated local clone and a synthetic venv referencing existing packages. Its generated path file and clone are intentionally ignored. This verifies **local-checkout reference reconstruction**, not clean-machine distribution.

Generated clone/venv/database/worker directories are excluded. The `reports/testing-037-interrupted-task.json`, `testing-037-actual-stage-draft.json`, and `testing-037-model-ledger.jsonl` are retained synthetic artifacts from an actual interrupted fake worker for a read-only isolated UI viewer. Do not load them into the user's primary task database.

Original 037/039 privacy-failure reports are preserved even though 040 passed the later repair. The focused synthetic parser stderr excerpt is retained as `reports/testing-039-parser-stderr-synthetic.txt`; it contains fake sentinel text, not a real model response. Broader generated captures are omitted when the compact JSON evidence already records the outcome. No source/platform benchmark quality is inferred from mock success.

Rounds 041–044: clarification core (8 checks), Deep worker (52 checks), Detailed privacy regression (16 checks), and fixed-commit renderer (8 checks) passed their recorded snapshots. Clarification API/UI integration plans remain unexecuted until freeze.

Renderer 044 reads JS/CSS from commit 09e5edd and pinned upstream DOM/vendors, uses a random loopback port, and never accesses 8765/8766 or the primary database. Original upstream application scripts are removed, so integrated UI verification remains separate. Initial evidence is preserved as testing-044-initial-evidence.json and testing-044-initial.html: its sole failed assertion incorrectly expected Markdown underscores in historical heading text; the corrected expectation matches Showdown emphasis rendering. No application code changed for this correction. Re-run: node tests/testing_renderer_044.cjs. Final probe hits: zero; code contrast: 13.58:1.

Deep interrupted-task/stage-draft/ledger fixtures from 042 are synthetic isolated-worker evidence; never import them into the primary task database.

Round 045 separately verifies the actual current empty-report and historical missing-report unknown messages at fixed commit 09e5edd. Both measured 13.5838:1 from computed foreground/background, with opaque local backgrounds and no ancestor opacity/filter reduction. Screenshots and ancestor styles are retained in reports/testing-045*. Run: node tests/testing_renderer_empty_045.cjs. This remains an isolated-renderer result; no clarification integration or full live-UI verdict is claimed.


Frozen clarification integration 046–048: run `testing_clarification_snapshot.py`, then `testing_clarification_046.py`, `testing_clarification_transport_047.py`, and `testing_clarification_edges_048.py` with the prepared project Python. Snapshot preparation uses local git archives only. 048 reads synthetic crash DB paths recorded by046; generated snapshot/DB directories are ignored. 047 uses installed Edge/Playwright and actual Uvicorn, stdio and upstream scripts, with worker spy and an exact-random-loopback POST proxy mapping only Origin to8765. It does not attest deployment Origin policy. Preserve the initial logging-harness error, interrupted second attempt, and expected403 Origin evidence; final047 passed after transport mapping. 34 normal leaf checks passed; batch/reproduction controls excluded. Known corrupted prepared-record startup P2 remains open; root052 query-executability P2 is leader evidence, not independently rerun. Full result: reports/testing-clarification-freeze-046-048.html.


P2 retest049: run `testing_clarification_snapshot.py` to prepare old43095f1 modules, then `testing_clarification_p2_049.py`. The latter archives frozenf53a188 from local git into an ignored snapshot, generates an old ready draft in a separate process, checks actual arxiv parser/ASGI parity, and starts actual lifespan in two recovery subprocesses. 21 checks passed including eight corrupt record classes, original outbox/version/draft bytes preserved, DB I/O rollback and system-error propagation. Worker execution is a spy; real host/planner behavior and arbitrary DB repair remain outside this verdict. Prior048/root052 failures remain retained.


U02 round050: `.venv/Scripts/python.exe tests/testing_ui_u02_050.py` creates exact local1e6951e and pinned upstream archive, starts random-port Uvicorn/SQLite with worker spy, runs actual Edge on original scripts, and records requests/payloads/screenshots. JS hash matches root054. 16 mechanical checks passed; manual screenshot review retained one P3 visibility observation: upstream fixed Status/History nav overlaps expanded heading at390px scroll position. Same390px/scroll original baseline was not captured; new regression attribution is uncertain, no unreachable action/cost-safety failure demonstrated. Initial invalid fixture/domain and hidden-locator errors are retained separately; no app changes. PNGs belong to final run; do not infer first-run screenshots from retained initial path strings.


Launcher051: run `testing_launcher_051.py` with prepared project Python. Localbb95e8d archives provide two same-code roots. Realuvicorn/app/lifespan/Store are launched once; test seams map only health URL and Popen port to isolated loopback, with child socket fence from `launcher_guard_051/sitecustomize.py`. Different root is a runtime ROOT binding to second archive; old health a real controlledHTTP listener. Actual Windows byte-lock holder process verifies post-lock occupation refusal. Seven independent groups passed; test ports confirmed closed. No主8765/8766 access/deployment. Root must separately coordinate deployment and post-deployment checks.


YouTubePublic052: run `testing_youtube_public_052.py`. It archives only be3052c module and same-commit dependencies, uses actualhttpx MockTransport under DNS/socket deny guard, and reuses recorded002 metadata fields inside synthetic HTML. 13 groups pass; direct constructor proxy_url=123 remains a P3 AttributeError instead of structured unconfigured (no request); string/env proxy contract tested separately. No module live, shared ledger/service/UI integration, real proxy CONNECT, subtitles or video reading claim. Initial grouped failure retained.
