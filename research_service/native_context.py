"""Read-only frozen parent/child material, never promoted from report to evidence."""
import copy
import json
from .native_research import plan_hash
from .native_recovery import error_document
from .native_source_scope import evaluate_source_scope, saved_platform_allows
from .web import validate_url


REUSABLE_READ_DEPTHS = ('abstract', 'full_text', 'text_excerpt', 'partial_text', 'pdf_text_layer', 'page_text', 'claims', 'post_text', 'description', 'issue_text', 'release_notes', 'discussion_text', 'data_excerpt')


def has_saved_body(source):
    return (isinstance(source.get('content'), str) and bool(source['content'].strip())
            and source.get('read_depth') in REUSABLE_READ_DEPTHS)


def eligible_saved_source(source, plan):
    return (has_saved_body(source) and not error_document(source) and saved_platform_allows(source, plan)
            and evaluate_source_scope(source, plan.get('date_from'), plan.get('date_to'), plan.get('region', ''))['include'])


def prepare_context(request, *, source_allowed=None):
    context = request.get('research_context')
    if not context:
        return {}, '', []
    if plan_hash(context) != request.get('context_hash'):
        raise ValueError('research_context_hash_mismatch')
    sources, reports, references = {}, [], []
    inputs = context['inputs']
    excerpt_limit = min(12000, max(1, 60000 // max(1, len(inputs))))
    for item in inputs:
        ref = {key: item[key] for key in ('node_id', 'node_version', 'task_id', 'plan_id')}
        references.append(ref)
        all_sources_allowed = True
        for original in item['sources']:
            if not has_saved_body(original):
                continue
            if source_allowed is not None and not source_allowed(original):
                all_sources_allowed = False
                continue
            url = validate_url(original['url'])
            saved = copy.deepcopy(original)
            saved['url'] = url
            saved.setdefault('aliases', [url])
            saved.setdefault('observations', [])
            origin = {**ref, 'source_url': original['url'], 'source_id': original.get('source_id') or original.get('document_id') or original.get('id'), 'original_id': original.get('original_id')}
            if url in sources:
                sources[url]['reused_from'].append(origin)
                continue
            saved['reused_from'] = [origin]
            sources[url] = saved
        if context['kind'] == 'summary' and all_sources_allowed and item.get('report'):
            report = item['report']
            reports.append('Prior report context (not an original evidence source): ' + json.dumps({**ref, 'report_truncated_for_context': len(report) > excerpt_limit}, ensure_ascii=False) + '\n' + report[:excerpt_limit])
    return sources, '\n\n'.join(reports), references
