# Upstream attribution

This frontend adapts the original GPT Researcher Next.js `(gr)` application from upstream commit `ddd4db36208d9c8e49f3b2436efda97baecb5433`.

Original root LICENSE is reproduced verbatim as UPSTREAM-LICENSE (Apache-2.0 text). The upstream frontend package.json declares MIT. Both original declarations are recorded; this migration does not resolve that discrepancy or infer a license for the surrounding project.

Original paper CSS, component hierarchy and font families are retained. Adaptations replace remote backend/WebSocket/history/chat/upload flows with local research-service endpoints, add explicit budgets, clarification/recovery/evidence/provenance workflows, and replace remote fonts/icons/analytics with local assets or disabled controls. Original mock demo routes are development examples, never task storage; product routes use actual API state.

Fonts are installed locally from @fontsource packages. Their package license files remain with those dependencies. Source hashes and changed paths are recorded in MIGRATION-MANIFEST.json.
