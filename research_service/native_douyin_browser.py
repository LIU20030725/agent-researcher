"""Read the first page of Douyin video search cards with a local OpenCLI bridge."""
import asyncio
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from .bilibili import SourceError
from .native_social_tools import ACCOUNTING, safe_text
from .storage import now


VERSION = '1.8.6'
ADAPTER_VERSION = f'opencli-douyin-{VERSION}-r5'
CONTENT_SCOPE = '抖音网页版首屏搜索卡片文字；未读取视频、字幕或评论'
_VIDEO_URL = re.compile(r'https://www\.douyin\.com/video/([0-9]{5,30})')
_RESULTS = r"""async (keyword, limit) => {
    const matchesSearch = () => {
        if (location.origin !== 'https://www.douyin.com' || !location.pathname.startsWith('/search/')) return false;
        try {
            return decodeURIComponent(location.pathname.slice(8)) === keyword &&
                new URLSearchParams(location.search).get('type') === 'video';
        } catch {
            return false;
        }
    };
    const deadline = Date.now() + 8500;
    do {
        if (!matchesSearch()) return {state: 'redirected'};
        const cards = [];
        const seen = new Set();
        for (const link of document.querySelectorAll('[data-e2e="scroll-list"] li a[href*="/video/"]')) {
            if (!link.getClientRects().length || getComputedStyle(link).visibility !== 'visible') continue;
            const url = new URL(link.href);
            if (url.origin !== 'https://www.douyin.com' || !/^\/video\/\d{5,30}\/?$/.test(url.pathname)) continue;
            const canonical = url.origin + url.pathname.replace(/\/$/, '');
            if (seen.has(canonical)) continue;
            const lines = link.closest('li').innerText.split(/\n/).map(line => line.trim()).filter(Boolean);
            const author = lines.find(line => line.startsWith('@'));
            const desc = lines.filter(line => !line.startsWith('@') &&
                !/^(?:\d{1,2}(?::\d{2}){1,2}|[\d.,]+[万亿]?|\d+\s*(?:秒|分钟|小时|天|周|个月|月|年)前|刚刚|昨天|前天|\d{4}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?)$/.test(line))
                .sort((left, right) => right.length - left.length)[0];
            if (!desc) continue;
            seen.add(canonical);
            cards.push({url: canonical, desc: desc.slice(0, 1501), author: author?.slice(1, 301) ?? ''});
            if (cards.length === limit) break;
        }
        if (cards.length) return {state: 'rendered', cards};
        const text = (document.body?.innerText ?? '').slice(0, 6000);
        if (/请完成.*验证|拖动滑块|安全验证|访问过于频繁/.test(text)) return {state: 'blocked'};
        if (/登录后(?:查看更多|查看搜索结果|继续搜索)|请先登录/.test(text)) return {state: 'login'};
        if (/暂无相关搜索结果|没有找到相关结果|搜索结果为空|暂无搜索结果/.test(text)) return {state: 'empty'};
        await new Promise(resolve => setTimeout(resolve, 250));
    } while (Date.now() < deadline);
    return {state: 'unrendered'};
}"""


def opencli_command():
    """Find the supported npm release without running a shell or installing software."""
    node = shutil.which('node')
    shim = shutil.which('opencli.cmd' if os.name == 'nt' else 'opencli')
    if not node or not shim:
        return None
    path = Path(shim)
    try:
        root = (path.parent / 'node_modules/@jackwener/opencli' if os.name == 'nt'
                else path.resolve().parents[2])
        main = root / 'dist/src/main.js'
        manifest = json.loads((root / 'package.json').read_text(encoding='utf-8'))
        if manifest.get('name') == '@jackwener/opencli' and manifest.get('version') == VERSION and main.is_file():
            return node, str(main)
    except (OSError, ValueError, AttributeError, IndexError, RuntimeError):
        pass
    return None


def configuration_status():
    return {'status': 'unverified' if opencli_command() else 'unconfigured',
            'capabilities': {'search': True, 'metadata': True, 'search_excerpt': True,
                             'full_text': False, 'subtitles': False, 'comments': False},
            'content_scope': CONTENT_SCOPE}


def _selected_profile():
    """Resolve the OpenCLI default once so competing connections cannot override it."""
    config = {}
    try:
        directory = os.getenv('OPENCLI_CONFIG_DIR')
        root = Path(directory) if directory else Path.home() / '.opencli'
        with (root / 'browser-profiles.json').open('rb') as source:
            raw = source.read(65_537)
        if len(raw) <= 65_536:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                config = parsed
    except (OSError, ValueError, RuntimeError):
        pass
    selected = os.getenv('OPENCLI_PROFILE', '').strip() or config.get('defaultContextId')
    if not isinstance(selected, str):
        return None
    aliases = config.get('aliases')
    if isinstance(aliases, dict):
        selected = aliases.get(selected, selected)
    if isinstance(selected, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', selected):
        return selected
    return None


async def _read_output(stream, limit):
    output = bytearray()
    while chunk := await stream.read(65536):
        output.extend(chunk[:max(0, limit - len(output))])
    return bytes(output)


async def _browser_command(command, args, env, *, json_result=True):
    kwargs = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
    process = None
    try:
        process = await asyncio.create_subprocess_exec(
            *command, *args,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=env, **kwargs)
        output, diagnostic, status = await asyncio.gather(
            _read_output(process.stdout, 32_769), _read_output(process.stderr, 16_384), process.wait())
        if len(output) > 32_768:
            raise SourceError('failed', 'OpenCLI response exceeded its size limit.')
    except OSError:
        raise SourceError('browser_bridge_unavailable', 'OpenCLI could not start the local browser search.') from None
    finally:
        if process is not None and process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()

    diagnostic = (diagnostic + output).lower()
    if status == 69 or (status and re.search(
            rb'extension (?:not connected|disconnected)|no connected (?:browser|profile)|browser bridge.*not connected|'
            rb'profile[-_]disconnected|browser profile [^\r\n]{1,120} (?:is not connected|disconnected)', diagnostic)):
        raise SourceError('browser_bridge_unavailable', 'Connect the OpenCLI extension in the selected Chrome or Chromium profile.')
    if status:
        raise SourceError('browser_tab_unavailable', 'OpenCLI could not open or attach to its Douyin tab. Douyin login was not checked.')
    if not json_result:
        return None
    try:
        return json.loads(output)
    except ValueError:
        raise SourceError('failed', 'OpenCLI returned invalid JSON.') from None


async def _search_in_tab(command, routing, env, query, limit):
    # Use a new owned tab and one explicit navigation to avoid the adapter's
    # duplicate pre-navigation. The session name isolates simultaneous searches.
    session = (*routing, 'browser', f'agent-research-douyin-{uuid4().hex}')

    async def call(*args, json_result=True):
        return await _browser_command(command, (*session, *args), env, json_result=json_result)

    try:
        created = await call('tab', 'new')
        tab = created.get('page') if isinstance(created, dict) else None
        if not isinstance(tab, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', tab):
            raise SourceError('browser_tab_unavailable', 'OpenCLI did not create a usable Douyin tab.')
        url = 'https://www.douyin.com/search/' + quote(query, safe='') + '?type=video'
        opened = await call('open', url, '--tab', tab)
        if not isinstance(opened, dict) or opened.get('page') != tab:
            raise SourceError('browser_tab_unavailable', 'OpenCLI did not open the owned Douyin tab.')
        expression = f'({_RESULTS})({json.dumps(query)}, {limit})'
        result = await call('eval', expression, '--tab', tab)
    finally:
        try:
            async with asyncio.timeout(5):
                await call('close', json_result=False)
        except (TimeoutError, SourceError):
            pass

    state = result.get('state') if isinstance(result, dict) else None
    if state == 'rendered':
        return result.get('cards')
    if state == 'empty':
        return []
    if state == 'login':
        raise SourceError('login_required', 'Sign in to Douyin in the connected browser.')
    if state in ('blocked', 'redirected'):
        raise SourceError('blocked', 'Douyin restricted access or redirected the search page.')
    if state == 'unrendered':
        raise SourceError('browser_results_unavailable', 'The Douyin search page did not render any video cards.')
    raise SourceError('failed', 'OpenCLI returned an unexpected Douyin search response.')


def browser_environment():
    env = {key: value for key, value in os.environ.items() if key.upper() in {
        'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'TMPDIR', 'PATH', 'HOME', 'USERPROFILE',
        'APPDATA', 'LOCALAPPDATA', 'SYSTEMDRIVE', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME',
    }}
    env.update(CI='1', DO_NOT_TRACK='1', NO_COLOR='1', OPENCLI_BROWSER_CONNECT_TIMEOUT='12')
    return env


async def run_search(query, limit, *, paired_profile=None):
    from .native_douyin_connection import read_binding, restore_binding

    command = opencli_command()
    if command is None:
        raise SourceError('unconfigured', 'The supported local OpenCLI release is unavailable.')
    env = browser_environment()
    binding = read_binding() if paired_profile is None else None
    profile = paired_profile or (binding['context_id'] if binding else _selected_profile())
    routing = ('--profile', profile) if profile else ()
    try:
        async with asyncio.timeout(38):
            if binding:
                await restore_binding(binding)
            try:
                return await _search_in_tab(command, routing, env, query, limit)
            except SourceError as exc:
                if exc.status == 'browser_bridge_unavailable' and binding:
                    await restore_binding(binding)
                elif exc.status not in ('browser_tab_unavailable', 'browser_results_unavailable'):
                    raise
            return await _search_in_tab(command, routing, env, query, limit)
    except TimeoutError:
        raise SourceError('network_error', 'OpenCLI browser search timed out.') from None


class NativeDouyinBrowser:
    search_only = True
    configuration_status = staticmethod(configuration_status)

    def __init__(self, runner=run_search):
        self.runner = runner

    async def search(self, query, limit=3):
        if (not isinstance(query, str) or not query.strip() or len(query) > 300
                or any(ord(char) < 32 or ord(char) == 127 for char in query)
                or type(limit) is not int or not 1 <= limit <= 5):
            raise SourceError('invalid_query', 'Douyin requires a keyword and at most five results.')
        rows = await self.runner(query.strip(), limit)
        if not isinstance(rows, list) or len(rows) > limit:
            raise SourceError('failed', 'OpenCLI returned an unexpected result list.')
        results = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            url = safe_text(row.get('url'), 250)
            match = _VIDEO_URL.fullmatch(url)
            if not match or url in results:
                continue
            identity = match[1]
            excerpt = safe_text(row.get('desc'), 1500).strip()
            results[url] = {'platform': 'douyin', 'original_id': identity, 'url': url,
                            'title': excerpt[:180] or '抖音视频 ' + identity,
                            'author': safe_text(row.get('author'), 300).strip(), 'fetched_at': now(),
                            'content': excerpt, 'content_scope': CONTENT_SCOPE,
                            'read_depth': 'snippet' if excerpt else 'metadata', 'content_kind': 'video_search_card',
                            'content_truncated': len(safe_text(row.get('desc'), 1501)) > 1500,
                            'access_mode': 'browser_search', 'provenance': 'douyin_web_search_card_opencli',
                            'request_accounting': ACCOUNTING, 'video_content_read': False,
                            'transcript_read': False, 'comments_read': False}
        return list(results.values())
