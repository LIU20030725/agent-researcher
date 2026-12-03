"""Planning, retrieval and writing guidance for native research modes."""
from typing import Literal


ReportType = Literal['brief', 'research_report', 'detailed_report', 'deep']

BRIEF_QUERY_LIMIT = 1

RESEARCH_MODE = {
    'brief': 'focused briefing with one search pass',
    'research_report': 'standard research',
    'detailed_report': 'detailed research with independent outline-leaf evidence collection',
    'deep': 'deep research with independent outline-leaf evidence collection and follow-up queries',
}

OUTLINE_DEPTH_GUIDANCE = {
    'brief': 'For a brief, plan the smallest set of sections that answers the user’s question and preserves their explicit deliverables. Avoid optional background and nested headings unless the question needs them.\n',
    'deep': 'For deep research, plan evidence checks, material alternatives and trade-offs, and important uncertainties where relevant to the question. Add subheadings only for distinct lines of inquiry.\n',
}

SEARCH_DEPTH_GUIDANCE = {
    'brief': 'For search planning, prioritize the highest-value unanswered part of the confirmed question and prefer authoritative originals.\n',
    'deep': 'For search planning and follow-ups, pursue meaningful evidence gaps, conflicting findings, applicable versions or conditions, and independent corroboration. Avoid near-duplicate queries.\n',
}

REPORT_DEPTH_GUIDANCE = {
    'brief': 'Write a decision-ready briefing. Answer immediately, then keep each required section to the most consequential findings and their references. Summarize the main uncertainty and next step. Avoid repeating the opening or expanding into a literature review. ',
    'deep': 'Explain the evidence and reasoning behind each major conclusion. Where relevant, compare material alternatives, explain trade-offs and conditions, and reconcile conflicting sources by examining their scope, methods, versions, or time periods. Trace inferences to original evidence and identify unresolved questions and how to verify them. ',
}
