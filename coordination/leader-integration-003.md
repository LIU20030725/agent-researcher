# Verified upstream integration notes

Inspected upstream commit: ddd4db36208d9c8e49f3b2436efda97baecb5433. Static source evidence, not runtime validation.

## Available hooks

- `gpt_researcher/agent.py`: constructor accepts `documents`, `context`, `source_urls`, `query_domains`, `config_path`, `research_observer`; `write_report(ext_context=...)` accepts external evidence. Retain source IDs and read-depth metadata in our database; a plain text context alone cannot preserve the evidence contract.
- `actions/retriever.py`: installed plugins can register under entry-point group `gpt_researcher.retrievers`. This offers a concrete custom free-source adapter seam without replacing the full research engine. Verify constructor/search expectations before implementation.
- `research_observer` failures explicitly do not interrupt research. An observer is therefore suitable for telemetry, NOT enforcement of quota or spending limits. Enforce before dispatch in source adapters and recheck any nested research requests.

## Configuration risks to close

- Default RETRIEVER is Tavily. Unknown or empty retriever selection falls back to Tavily in `get_retrievers`. Reject invalid configured source names in our boundary before constructing the engine; never silently fall back.
- Default CONTEXT_FILTER is `auto`: it selects an external Jev service if TYPESAFE_API_KEY is present, otherwise keyword. Set an explicit local `keyword` mode for the zero-extra-spend path; verify at runtime. Do not rely on ambient credentials being absent.
- Default EMBEDDING names an OpenAI embedding model; memory is lazy in this version. Test local/semantic paths too; do not infer that no initialization means no eventual charge. Any embedding token usage must be configured and recorded if selected.
- Explicitly keep IMAGE_GENERATION_ENABLED false and disable paid ASR, scraper services, arbitrary MCP auto-selection. Do not use upstream model identifiers as proof those endpoints are available to this user.
- Existing environment scan found only ANTHROPIC_BASE_URL among model/source names checked, no usable key. User was asked for provider/model or existing configuration path without requesting secret text. Continue independent work while waiting.

## UI fidelity

Upstream ships both static and Next.js frontends. Static currently used as a smoke-test preview is not proof it is the particular UI the user admired. Keep both baselines intact; render actual pages and compare before final UI acceptance. Current task view disables original research and emits metadata text, so native research regression gate remains NOT RUN until full GPTR connection is implemented.
