---
name: local-research
description: Start and inspect persistent local research tasks using the original GPT Researcher UI.
---

Use the codex-research-local MCP tools. The local HTTP service must already be running on 127.0.0.1:8765. Clarify only ambiguities that change the research; preserve all hard conditions. Call get_source_status before choosing sources. Current development slice supports Bilibili metadata/description only; other sources are explicitly unconfigured. Do not imply model synthesis, subtitles, patents or semantic condition verification have completed.

create_research returns immediately with task_id and view_url. Poll get_research until terminal, preserving source failures and gaps. Show the original UI task link. Use cancel_research when asked to stop. revise_research appends conditions and reuses collected documents but currently leaves assessment partial; never describe it as completed incremental research. Export via export_results. No paid fallback, browser cookie access, account writes or arbitrary CLI commands.
