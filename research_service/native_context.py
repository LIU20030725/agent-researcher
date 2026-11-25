"""Read-only frozen parent/child material, never promoted from report to evidence."""
import copy
import json
from .native_research import plan_hash
from .web import validate_url


REUSABLE_READ_DEPTHS = ('abstract', 'full_text', 'text_excerpt', 'partial_text', 'pdf_text_layer', 'page_text', 'claims', 'post_text', 'description', 'issue_text', 'release_notes', 'discussion_text', 'data_excerpt')


def prepare_context(request):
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
        for original in item['sources']:
            if not isinstance(original.get('content'), str) or not original['content'].strip():
                continue
            if original.get('read_depth') not in REUSABLE_READ_DEPTHS:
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
        if context['kind'] == 'summary' and item.get('report'):
            report = item['report']
            reports.append('Prior report context (not an original evidence source): ' + json.dumps({**ref, 'report_truncated_for_context': len(report) > excerpt_limit}, ensure_ascii=False) + '\n' + report[:excerpt_limit])
    return sources, '\n\n'.join(reports), references
