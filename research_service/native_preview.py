"""Frontend navigation metadata for MCP responses, separate from the API origin."""
import os
import re
from urllib.parse import urlencode, urlsplit


def preview_origin():
    value = os.environ.get('RESEARCH_UI_ORIGIN', 'http://127.0.0.1:3100').rstrip('/')
    parsed = urlsplit(value)
    if (parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost')
            or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
        raise ValueError('Research UI origin must be an HTTP loopback origin.')
    if parsed.port is None:
        raise ValueError('Research UI origin requires an explicit port.')
    return value


def preview_links(result):
    """Add links without changing saved plans, evidence, or any persistent record."""
    if not isinstance(result, dict):
        return result
    origin = preview_origin()
    output = dict(result)
    node = result.get('node') or {}
    draft = result.get('draft') or (result if 'draft_id' in result and 'version' in result else {})
    if not node:
        node = draft.get('node') or {}
    valid = lambda value: isinstance(value, str) and re.fullmatch(r'[a-f0-9]{32}', value) is not None
    node_id, root_id = node.get('node_id'), node.get('root_id')
    context = {'root_id': root_id, 'node_id': node_id} if valid(node_id) and valid(root_id) else {}
    if context:
        output['project_url'] = origin + '/native/projects/' + root_id + '?' + urlencode({'node_id': node_id})
    if valid(draft.get('draft_id')):
        output['draft_url'] = origin + '/native/drafts/' + draft['draft_id'] + ('?' + urlencode(context) if context else '')
    if valid(result.get('task_id')):
        output['report_url'] = origin + '/native?' + urlencode({'task_id': result['task_id'], **context})
    if output.get('report_url'):
        url, kind = output['report_url'], 'report_canvas'
    elif output.get('draft_url'):
        url, kind = output['draft_url'], 'draft_preview'
    elif output.get('project_url'):
        url, kind = output['project_url'], 'project_canvas'
    elif valid(result.get('plan_id')):
        url, kind = origin + '/native/plans/' + result['plan_id'], 'plan_preview'
    elif 'nodes' in result and 'categories' in result:
        url, kind = origin + '/native/projects', 'project_library'
    else:
        return output
    output['view_url'] = url
    output['preview'] = {'origin': origin, 'origin_status': 'configured', 'url': url, 'kind': kind}
    return output
