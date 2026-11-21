# Cookie scope and first UI runtime observation

The no-cookie-extraction constraint refers to extracting browser authentication sessions or importing credentials without user action. It does not prohibit the application using its own same-origin research-history cookie. Do not label a `document.cookie` reference alone a credential/privacy failure or unnecessarily remove upstream features. Review what is stored/transmitted and to which origin; no credentials or research content should be sent to unrelated third parties. Migrating research history to our task store may be warranted for task consistency, independently of this boundary.

Leader observed the application on http://127.0.0.1:8765 through CUA in this iteration. The page renders actual upstream static home: dark background, gradient title, teal Start Researching, original form/source selector, progress/report regions. The added M0 notice states model research is not configured. Health returned status=ok, mode=metadata-only, paid_sources=false. This establishes HTTP/rendering only; it does not prove free guard, original research functionality, task UX or final UI selection. No form submitted and no credentials read.

Next implementation direction remains full original GPT Researcher integration plus the agreed added functionality. Metadata-only is a development step, not an alternate acceptance target.
