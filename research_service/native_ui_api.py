"""Bounded local API transport for the in-host research application."""

import base64
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .native_visual_limits import EXTENDED_MAX_PDF

MAX_PATH_BYTES = 8192
MAX_BODY_BYTES = 8 * 1024 * 1024
MAX_RESPONSE_BYTES = 32 * 1024 * 1024
IDENTITY = r'[a-f0-9]{32}'
ASSET = r'[a-f0-9]{64}'
PLATFORM = r'[a-z][a-z0-9_]{0,63}'

GET_ROUTES = (
    r'/health',
    r'/api/(?:codex/status|sources|quota|clarification-recovery)',
    r'/api/native/(?:api-status|platforms|dependencies|library|drafts|research-roles)',
    rf'/api/native/platforms/{PLATFORM}/(?:connection|(?:login|checks)/{IDENTITY})',
    r'/api/native/platforms/douyin/browser-connection',
    rf'/api/native/(?:plans|tasks|drafts|turns|report-turns|images)/{IDENTITY}',
    rf'/api/native/nodes/{IDENTITY}(?:/tree)?',
    rf'/api/native/drafts/{IDENTITY}/turns',
    rf'/api/native/tasks/{IDENTITY}/(?:images|report-turns|visuals)',
    rf'/api/native/tasks/{IDENTITY}/visuals/{IDENTITY}/content',
    rf'/api/native/images/{IDENTITY}/content',
    rf'/api/research(?:/{IDENTITY}(?:/export|/images/{ASSET})?)?',
    rf'/api/clarifications/{IDENTITY}',
)
POST_ROUTES = (
    r'/api/(?:codex/research|research|clarifications)',
    r'/api/native/(?:plans|drafts|categories|nodes)',
    rf'/api/native/(?:plans|drafts)/{IDENTITY}/start',
    rf'/api/native/drafts/{IDENTITY}/(?:update|project|turns|patent-imports|role-preview|role-apply)',
    rf'/api/native/platforms/{PLATFORM}/(?:connection|login|checks|disconnect|checks/{IDENTITY}/cancel)',
    r'/api/native/platforms/douyin/browser-connection/warmup',
    rf'/api/native/drafts/{IDENTITY}/patent-imports/{IDENTITY}/remove',
    rf'/api/native/turns/{IDENTITY}/(?:cancel|apply)',
    rf'/api/native/report-turns/{IDENTITY}/cancel',
    rf'/api/native/tasks/{IDENTITY}/(?:cancel|continue|pause|resume|pdf|report-turns)',
    rf'/api/native/tasks/{IDENTITY}/images/{ASSET}/fetch',
    rf'/api/native/tasks/{IDENTITY}/(?:visuals|images/discover)',
    rf'/api/native/images/{IDENTITY}/cancel',
    rf'/api/native/categories/{IDENTITY}/(?:update|delete)',
    rf'/api/native/nodes/{IDENTITY}/(?:update|open|drafts|import|summaries|delete|storage(?:/export)?)',
    rf'/api/research/{IDENTITY}/(?:cancel|revise|resume|codex-report|images(?:/discover)?)',
    rf'/api/clarifications/{IDENTITY}/(?:update|start)',
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_ui_request(method, path, body):
    """Validate an API route without accessing a service or resolving a URL."""
    if method not in ('GET', 'POST') or not isinstance(path, str):
        raise ValueError('Unsupported UI request.')
    if len(path.encode('utf-8')) > MAX_PATH_BYTES or any(ord(char) < 32 or ord(char) == 127 for char in path):
        raise ValueError('Invalid UI path.')
    parsed = urlsplit(path)
    if parsed.scheme or parsed.netloc or parsed.fragment or not path.startswith('/'):
        raise ValueError('Only local API paths are supported.')
    if '%' in parsed.path or '\\' in parsed.path or '..' in parsed.path:
        raise ValueError('Invalid UI path.')
    routes = GET_ROUTES if method == 'GET' else POST_ROUTES
    if not any(re.fullmatch(route, parsed.path) for route in routes):
        raise ValueError('Unsupported UI API route or method.')
    if method == 'GET' and body is not None:
        raise ValueError('GET requests cannot contain a body.')
    if body is not None and not isinstance(body, dict):
        raise ValueError('UI request body must be an object.')
    payload = None if body is None else json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if payload is not None and len(payload) > MAX_BODY_BYTES:
        raise ValueError('UI request body is too large.')
    return parsed.path, payload


def _response(response, *, pdf_export=False):
    content_type = response.headers.get('Content-Type', 'application/octet-stream')
    media_type = content_type.partition(';')[0].strip().lower()
    byte_limit = EXTENDED_MAX_PDF if pdf_export and response.code == 200 and media_type == 'application/pdf' else MAX_RESPONSE_BYTES
    data = response.read(byte_limit + 1)
    if len(data) > byte_limit:
        raise ValueError('UI response is too large.')
    result = {'status': response.code, 'content_type': content_type}
    if media_type == 'application/json' or media_type.endswith('+json'):
        result['body'] = json.loads(data.decode('utf-8'))
    elif media_type.startswith('text/'):
        result['body'] = data.decode('utf-8')
    elif media_type in ('application/pdf', 'image/png', 'image/jpeg', 'image/webp'):
        result.update(body=base64.b64encode(data).decode('ascii'), encoding='base64')
    else:
        raise ValueError('Unsupported UI response type.')
    return result


def ui_request(method, path, body=None):
    """Forward one allowlisted request to the already-selected loopback backend."""
    from .mcp_server import service_base

    route, payload = validate_ui_request(method, path, body)
    pdf_export = method == 'POST' and route.endswith('/pdf')
    timeout = 95 if pdf_export else 35 if route.endswith('/images/discover') else 15
    request = Request(service_base() + path, data=payload, method=method, headers={
        'Content-Type': 'application/json', 'Accept': 'application/json, image/png, application/pdf',
    })
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=timeout) as response:
            return _response(response, pdf_export=pdf_export)
    except HTTPError as response:
        with response:
            return _response(response)
    except (URLError, TimeoutError):
        return {'status': 503, 'content_type': 'application/json',
                'body': {'detail': 'Selected local research backend is unavailable.'}}
