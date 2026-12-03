"""Bounded public failure codes; never publish arbitrary exception messages."""
import asyncio

from .codex_bridge import CodexError


class NativeSourceUnavailable(CodexError):
    """A completed source lookup failed without invalidating its transport."""


PUBLIC_CODES = frozenset({
    'codex_version_unverified', 'codex_not_installed', 'native_config_unverified',
    'native_tools_unverified', 'chatgpt_login_required',
    'native_search_results_unavailable', 'native_search_not_observed', 'native_invalid_search_output',
    'native_transport_stopped', 'native_turn_failed', 'native_turn_timeout', 'native_tools_not_isolated',
    'native_unexpected_tool_activity', 'native_input_too_large', 'codex_quota_exhausted',
    'native_model_inventory_unavailable', 'native_model_unavailable', 'native_model_routing_invalid',
    'native_worker_failed', 'native_worker_incomplete', 'native_worker_cancelled',
    'research_no_usable_sources', 'selected_platforms_unavailable', 'empty_model_response', 'empty_report',
    'report_missing_source_citations', 'report_unknown_source_citations', 'report_missing_core_answer', 'report_prose_length_below_minimum', 'research_context_hash_mismatch',
    'api_configuration_changed', 'continuation_no_usable_sources', 'continuation_retrieval_invalid',
    'api_quota_exhausted', 'api_request_failed', 'api_invalid_response', 'api_timeout',
    'api_empty_response', 'api_credential_echo', 'api_output_limit', 'api_content_filtered',
    'api_unexpected_tool_call', 'api_unknown_finish_reason', 'api_cancelled',
    *('api_http_' + str(status) for status in range(400, 600)),
})


def public_failure(exc):
    """Recover only known codes from wrapped GPTR exceptions, without raw text."""
    seen = set()
    current = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (CodexError, ValueError)) and str(current) in PUBLIC_CODES:
            return str(current)
        if isinstance(current, asyncio.CancelledError):
            return 'native_worker_cancelled'
        if isinstance(current, (TimeoutError, asyncio.TimeoutError)):
            return 'native_turn_timeout'
        current = current.__cause__ or current.__context__
    return 'native_worker_failed'


def terminal_failure(exc):
    code = public_failure(exc)
    return {'error': code, 'error_code': code, 'fatal': True}
