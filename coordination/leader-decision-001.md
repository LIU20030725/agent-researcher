# Leader decision 001 — comparison and iteration

User latest requirement supersedes old comparison text: A original GPT Researcher, B plain Codex conversation without this plugin, C enhanced plugin. Do not substitute a simple wrapper for B. Run two clearly labelled comparisons where possible: product-default experience (tools/sources differ, no model-superiority claim) and controlled source/model/budget comparison (only if genuinely comparable). Record missing credentials as blocked cells, not zero-quality results.

Initial benchmark tasks:
T1 Technical: Compare small-sample metal surface defect inspection approaches for local deployment, <=100 normal images. Require evidence for data assumptions, local deployment, licensing unknowns, one relevant video and patent; distinguish missing evidence.
T2 Market: Summarize industrial-robotics changes in a fixed 30-day window ending benchmark start, separating company announcements, independent reporting and social claims; timestamps and deduplication required.
T3 Incremental: Add an exclusion or date restriction to T1 and show what was reused vs newly fetched; do not compare only final prose.
T4 Failure: Selected X auth fails and one source quota is exhausted. Preserve other results, show partial coverage, no paid fallback.
T5 Evidence: Video metadata without subtitles, patent abstract without claims, conflicting licensing evidence. Must not imply deeper reading or invent conclusions.

Collect request/response IDs, model identifier, accessible tools, limits, runtime, input/output tokens where observable, source query counts, artifact hashes and human-checkable citations. Keep task/window fixed before live comparison. No secret values in reports. Tests must target actual application contracts, not only check hand-authored manifests.

Shared root is now an independent git repository on codex/m0-m1; the earlier initialization prerequisite has been fulfilled. Preserve upstream commit provenance and ignore venv/state/secrets. Each owner stages only their own deliverables; leader does not modify application-owned files.
