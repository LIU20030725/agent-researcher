"""Explicit OpenAI-compatible model path; no Codex or search service fallback."""
import asyncio
import ctypes
import json
import os
import re
from pathlib import Path

import httpx

from .bilibili import SourceError

ROOT = Path(__file__).resolve().parents[1]


def api_status():
    try:
        data = json.loads(Path(os.environ.get('RESEARCH_MODEL_CONFIG', ROOT / 'work/model-config.local.json')).read_text(encoding='utf-8-sig'))
        from urllib.parse import urlsplit
        address = urlsplit(data['base_url'])
        if address.scheme != 'https' or not address.hostname or address.username or address.password or address.query or address.fragment:
            raise ValueError()
        if not isinstance(data['model'], str) or not data['model'].strip():
            raise ValueError()
        if type(data['max_output_tokens']) is not int or not 1 <= data['max_output_tokens'] <= 8192:
            raise ValueError()
        return {'provider': 'api', 'model': data['model'], 'base_url': data['base_url'],
                'max_output_tokens': data['max_output_tokens'],
                'credential_present': bool(os.environ.get(data['api_key_env'])) or (ROOT / 'work/model-gateway-key.dpapi').is_file(),
                'verified': False, 'search_backend': 'duckduckgo_html_and_arxiv'}
    except Exception:
        return {'provider': 'api', 'credential_present': False, 'verified': False, 'error': 'configuration_unavailable'}


def api_configuration():
    """Read server-owned configuration and decrypt only into server memory."""
    path = Path(os.environ.get('RESEARCH_MODEL_CONFIG', ROOT / 'work/model-config.local.json'))
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        key_name = data['api_key_env']
        secret = os.environ.get(key_name)
        if not secret:
            if os.name != 'nt':
                raise ValueError()
            encrypted = ROOT / 'work/model-gateway-key.dpapi'
            raw = bytes.fromhex(encrypted.read_text(encoding='utf-8-sig').strip())
            class Blob(ctypes.Structure):
                _fields_ = [('length', ctypes.c_uint32), ('data', ctypes.POINTER(ctypes.c_byte))]
            buffer = ctypes.create_string_buffer(raw)
            source = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
            target = Blob()
            if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(target)):
                raise ValueError()
            try:
                secret = ctypes.string_at(target.data, target.length).decode('utf-16-le')
            finally:
                ctypes.windll.kernel32.LocalFree(target.data)
        from urllib.parse import urlsplit
        address = urlsplit(data['base_url'])
        if address.scheme != 'https' or not address.hostname or address.username or address.password or address.query or address.fragment:
            raise ValueError()
        if not isinstance(data['model'], str) or not data['model'].strip() or not isinstance(secret, str) or not secret:
            raise ValueError()
        if type(data['max_output_tokens']) is not int or not 1 <= data['max_output_tokens'] <= 8192:
            raise ValueError()
        return {k: data[k] for k in ('base_url', 'model', 'max_output_tokens')}, secret
    except Exception:
        raise SourceError('unconfigured', 'Model API configuration or local credential is unavailable; values withheld.') from None


class NativeAPI:
    def __init__(self, config, secret, event, transport=None):
        self.config, self.secret, self.event = config, secret, event
        self.failed = False
        self.failure_code = None
        self.lock = asyncio.Lock()
        self.transport = transport

    async def __aenter__(self):
        self.http = httpx.AsyncClient(timeout=180, follow_redirects=False, transport=self.transport)
        return self

    async def __aexit__(self, *args):
        await self.http.aclose()
        self.secret = None

    dispatch_gate_managed = True

    async def complete(self, model, prompt, search=False):
        async with self.lock:
            gate = getattr(self, 'dispatch_gate', None)
            if gate:
                return await gate.run('model', lambda: self._complete(model, prompt, search))
            return await self._complete(model, prompt, search)

    async def _complete(self, model, prompt, search):
        if self.failed:
            raise ValueError(self.failure_code or 'api_previous_failure')
        if search or model != self.config['model']:
            raise ValueError('api_model_or_search_mismatch')
        diagnostic = {'finish_reason': None, 'content_present': False, 'content_length': None, 'usage': None}
        try:
            self.event('model_started', model=model, provider='api')
            response = await self.http.post(self.config['base_url'].rstrip('/') + '/chat/completions',
                headers={'Authorization': 'Bearer ' + self.secret},
                json={'model': model, 'messages': [{'role': 'user', 'content': prompt}],
                      'max_tokens': self.config['max_output_tokens'], 'stream': False})
            if response.status_code != 200:
                raise ValueError('api_http_' + str(response.status_code))
            data = response.json()
            usage = data.get('usage')
            safe_usage = ({k: usage[k] for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')
                           if type(usage.get(k)) is int and usage[k] >= 0} if isinstance(usage, dict) else None)
            self.event('model_usage', usage=safe_usage or None, provider='api')
            diagnostic['usage'] = safe_usage or None
            choice = data['choices'][0]
            finish_reason = choice.get('finish_reason')
            diagnostic['finish_reason'] = (finish_reason if finish_reason in ('stop', 'length', 'tool_calls', 'content_filter', 'function_call')
                                            else None if finish_reason is None else 'other')
            message = choice['message']
            text = message.get('content')
            diagnostic['content_present'] = 'content' in message and text is not None
            diagnostic['content_length'] = len(text) if isinstance(text, str) else None
            if finish_reason == 'length':
                raise ValueError('api_output_limit')
            if finish_reason == 'content_filter':
                raise ValueError('api_content_filtered')
            if finish_reason in ('tool_calls', 'function_call'):
                raise ValueError('api_unexpected_tool_call')
            # Some compatible endpoints omit this field. Preserve that legacy
            # contract, but never treat an explicit unknown terminal state as success.
            if finish_reason is not None and finish_reason != 'stop':
                raise ValueError('api_unknown_finish_reason')
            if not isinstance(text, str) or not text.strip():
                raise ValueError('api_empty_response')
            if self.secret in text:
                raise ValueError('api_credential_echo')
            self.event('model_completed', provider='api', purpose='gptr_completion')
            return text
        except asyncio.CancelledError:
            self.failed = True
            self.failure_code = 'api_cancelled'
            self.event('model_failed', provider='api', error_code=self.failure_code, **diagnostic)
            raise
        except Exception as exc:
            self.failed = True
            code = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r'api_http_\d{3}|api_empty_response|api_credential_echo|api_output_limit|api_content_filtered|api_unexpected_tool_call|api_unknown_finish_reason', str(exc)) else 'api_request_failed'
            self.failure_code = code
            self.event('model_failed', provider='api', error_code=code, **diagnostic)
            raise ValueError(code) from None
