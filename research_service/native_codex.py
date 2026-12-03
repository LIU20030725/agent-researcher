"""Codex ChatGPT transport for the native GPTR worker; no API-key fallback."""
import asyncio
import json
import os
import signal
import tempfile

from .codex_bridge import AppServer, CodexError, DISABLED_FEATURES, executable, verify_version
from .native_errors import NativeSourceUnavailable


class NativeCodex(AppServer):
    def __init__(self, event=None):
        super().__init__()
        self.event = event or (lambda *args, **kwargs: None)
        self.lock = asyncio.Lock()
        self.failed = False
        self.owned_job = None

    async def __aenter__(self):
        self.directory = tempfile.TemporaryDirectory(prefix='research-native-')
        env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in ('API_KEY', 'ACCESS_TOKEN', 'AUTH_TOKEN', 'OPENAI_BASE_URL'))}
        try:
            binary = executable()
            await verify_version(binary)
            if os.name == 'nt':
                from .owned_job import OwnedJob
                self.owned_job = OwnedJob()
            self.process = await asyncio.create_subprocess_exec(binary, 'app-server', '--stdio',
                '-c', 'model_provider="openai"', '-c', 'forced_login_method="chatgpt"', '-c', 'web_search="live"',
                *[arg for feature in DISABLED_FEATURES for arg in ('-c', f'features.{feature}=false')],
                cwd=self.directory.name, env=env, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=2_000_000,
                **({'start_new_session': True} if os.name != 'nt' else {}))
            if self.owned_job:
                self.owned_job.attach(self.process)
            await self.rpc('initialize', {'clientInfo': {'name': 'research_native', 'version': '0.1.0'}, 'capabilities': {'experimentalApi': True}})
            await self.send({'method': 'initialized'})
            config = (await self.rpc('config/read', {'includeLayers': False})).get('config', {})
            if config.get('model_provider') != 'openai' or config.get('forced_login_method') != 'chatgpt' or config.get('web_search') != 'live':
                raise CodexError('native_config_unverified')
            if any(config.get('features', {}).get(k) is not False for k in DISABLED_FEATURES):
                raise CodexError('native_tools_unverified')
            account = (await self.rpc('account/read', {'refreshToken': False})).get('account')
            if not isinstance(account, dict) or account.get('type') != 'chatgpt':
                raise CodexError('chatgpt_login_required')
            return self
        except BaseException:
            await self.__aexit__(None, None, None)
            raise

    async def __aexit__(self, *args):
        if self.owned_job:
            self.owned_job.close()
            self.owned_job = None
        if self.process:
            if os.name != 'nt':
                try:
                    os.killpg(self.process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            elif self.process.returncode is None:
                # Also handles assignment failure before the job owned the child.
                try:
                    self.process.terminate()
                except ProcessLookupError:
                    pass
            try:
                await asyncio.wait_for(self.process.wait(), 3)
            except asyncio.TimeoutError:
                self.process.kill()
                await self.process.wait()
            finally:
                if os.name != 'nt':
                    try:
                        os.killpg(self.process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
        if self.directory:
            self.directory.cleanup()

    dispatch_gate_managed = True

    async def complete(self, model, prompt, *, search=False):
        if self.failed:
            raise CodexError('native_transport_stopped')
        if not isinstance(prompt, str) or len(prompt.encode('utf-8')) > 400_000:
            raise CodexError('native_input_too_large')
        async with self.lock:
            if getattr(self, 'dispatch_gate', None):
                await self.dispatch_gate.wait()
            if self.failed:
                raise CodexError('native_transport_stopped')
            try:
                gate = getattr(self, 'dispatch_gate', None)
                if gate:
                    return await gate.run('model', lambda: self._turn(model, prompt, search))
                return await self._turn(model, prompt, search)
            except NativeSourceUnavailable:
                # The turn completed; only this source lacks verifiable results.
                # Later channels/writing may use this same healthy transport.
                raise
            except BaseException:
                self.failed = True
                raise

    async def _turn(self, model, prompt, search):
        effective = (await self.rpc('config/read', {'includeLayers': False})).get('config', {})
        isolated = {'mcp_servers': {k: {'enabled': False} for k in effective.get('mcp_servers', {})},
                    'web_search': 'live' if search else 'disabled',
                    'features': {k: False for k in DISABLED_FEATURES}}
        thread = await self.rpc('thread/start', {'model': model, 'modelProvider': 'openai',
            'cwd': self.directory.name, 'ephemeral': True, 'approvalPolicy': 'never', 'sandbox': 'read-only',
            'config': isolated, 'environments': [], 'selectedCapabilityRoots': [], 'dynamicTools': [],
            'allowProviderModelFallback': False})
        actual_model = thread.get('model')
        if getattr(self, 'enforce_model_selection', False) and actual_model != model:
            self.event('leaf_model_routing_rejected', model=model, actual_model=actual_model,
                       reason_code='native_model_unavailable')
            raise CodexError('native_model_unavailable')
        thread_id = thread['thread']['id']
        tools = await self.rpc('mcpServerStatus/list', {'threadId': thread_id, 'limit': 100})
        if tools.get('nextCursor') or not isinstance(tools.get('data'), list) or any(x.get('tools') for x in tools['data']):
            raise CodexError('native_tools_not_isolated')
        schema = ({'type': 'object', 'additionalProperties': False, 'required': ['sources'], 'properties': {
            'sources': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                'required': ['title', 'url', 'snippet'], 'properties': {k: {'type': 'string'} for k in ('title', 'url', 'snippet')}}}}}
            if search else {'type': 'object', 'additionalProperties': False, 'required': ['text'], 'properties': {'text': {'type': 'string'}}})
        if getattr(self, 'dispatch_gate', None):
            await self.dispatch_gate.wait()
        self.event('model_started', purpose='web_search' if search else 'gptr_completion', model=model,
                   **({'actual_model': actual_model} if getattr(self, 'enforce_model_selection', False) else {}))
        started = await self.rpc('turn/start', {'threadId': thread_id, 'environments': [], 'outputSchema': schema,
            'input': [{'type': 'text', 'text': prompt, 'text_elements': []}]})
        turn_id = started['turn']['id']
        text, searches = '', []
        try:
            async with asyncio.timeout(300):
                while True:
                    try:
                        event = await self.receive()
                    except asyncio.TimeoutError:
                        continue  # a quiet model turn is not a disconnected worker
                    params = event.get('params', {})
                    if params.get('threadId') not in (None, thread_id):
                        continue
                    if event.get('method') == 'item/completed':
                        item = params.get('item', {})
                        kind = item.get('type')
                        if kind == 'agentMessage':
                            text = item.get('text', '')
                        elif kind == 'webSearch' and search:
                            searches.append(item)
                            self.event('native_web_search', item=item)
                        elif kind not in ('userMessage', 'reasoning', 'plan'):
                            raise CodexError('native_unexpected_tool_activity')
                    if event.get('method') == 'thread/tokenUsage/updated':
                        self.event('model_usage', usage=params.get('tokenUsage'))
                    if event.get('method') == 'turn/completed' and params.get('turn', {}).get('id') == turn_id:
                        if params['turn'].get('status') != 'completed':
                            info = (params['turn'].get('error') or {}).get('codexErrorInfo')
                            if info in ('usageLimitExceeded', 'rateLimitExceeded'):
                                raise CodexError('codex_quota_exhausted')
                            raise CodexError('native_turn_failed')
                        result = json.loads(text)
                        if search and not searches:
                            raise CodexError('native_search_not_observed')
                        if search:
                            proposed = result.get('sources') if isinstance(result, dict) else None
                            if not isinstance(proposed, list) or len(proposed) > 20:
                                raise CodexError('native_invalid_search_output')
                            rows = []
                            seen = set()
                            for item in searches:
                                for row in item.get('results') or []:
                                    if not isinstance(row, dict) or row.get('type') != 'text_result':
                                        continue
                                    if not all(isinstance(row.get(k), str) for k in ('url', 'title', 'snippet')):
                                        continue
                                    if row['url'] in seen:
                                        continue
                                    seen.add(row['url'])
                                    rows.append({k: row[k] for k in ('url', 'title', 'snippet')})
                            if not rows:
                                if not proposed and all(item.get('results') == [] for item in searches):
                                    self.event('native_search_empty', result_count=0)
                                    self.event('model_completed', purpose='web_search')
                                    return {'sources': [], 'provenance': 'codex_native_web_search_results'}
                                raise NativeSourceUnavailable('native_search_results_unavailable')
                            order = [row.get('url') for row in proposed if isinstance(row, dict)]
                            # Keep native tool facts, never model-generated excerpts.
                            # Prefer HTML candidates because phase 1 has no PDF reader.
                            rows.sort(key=lambda row: ('.pdf' in row['url'].lower(), order.index(row['url']) if row['url'] in order else len(order)))
                            result = {'sources': rows, 'provenance': 'codex_native_web_search_results'}
                        self.event('model_completed', purpose='web_search' if search else 'gptr_completion')
                        return result if search else result['text']
        except NativeSourceUnavailable:
            # No active turn remains to interrupt after turn/completed.
            raise
        except BaseException:
            try:
                await self.rpc('turn/interrupt', {'threadId': thread_id, 'turnId': turn_id})
            except Exception:
                pass
            raise
