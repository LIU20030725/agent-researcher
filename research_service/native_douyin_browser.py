"""Read the first page of Douyin video search cards with a local OpenCLI bridge."""
import asyncio
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .bilibili import SourceError
from .native_social_tools import ACCOUNTING, safe_text
from .storage import now


VERSION = '1.8.6'
ADAPTER_VERSION = f'opencli-douyin-{VERSION}-r3'
CONTENT_SCOPE = '抖音网页版首屏搜索卡片文字；未读取视频、字幕或评论'
_VIDEO_URL = re.compile(r'https://www\.douyin\.com/video/([0-9]{5,30})')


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


async def run_search(query, limit):
    command = opencli_command()
    if command is None:
        raise SourceError('unconfigured', 'The supported local OpenCLI release is unavailable.')
    env = {key: value for key, value in os.environ.items() if key.upper() in {
        'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'TMPDIR', 'PATH', 'HOME', 'USERPROFILE',
        'APPDATA', 'LOCALAPPDATA', 'SYSTEMDRIVE', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME',
    }}
    # Let the bridge report a connection error before the outer process deadline.
    env.update(DO_NOT_TRACK='1', NO_COLOR='1', OPENCLI_BROWSER_CONNECT_TIMEOUT='12')
    profile = _selected_profile()
    routing = ('--profile', profile) if profile else ()
    kwargs = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
    process = None
    try:
        process = await asyncio.create_subprocess_exec(
            *command, *routing, 'douyin', 'search', '--limit', str(limit), '--format', 'json',
            '--trace', 'off', '--keep-tab', 'false', '--', query,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=env, **kwargs)
        async with asyncio.timeout(38):
            output, diagnostic, status = await asyncio.gather(
                _read_output(process.stdout, 256_001), _read_output(process.stderr, 16_384), process.wait())
            if len(output) > 256_000:
                raise SourceError('failed', 'OpenCLI response exceeded its size limit.')
    except TimeoutError:
        raise SourceError('network_error', 'OpenCLI browser search timed out.') from None
    except OSError:
        raise SourceError('browser_bridge_unavailable', 'OpenCLI could not start the local browser search.') from None
    finally:
        if process is not None and process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()

    if status == 66:
        return []
    if status == 69:
        raise SourceError('browser_bridge_unavailable', 'Connect the OpenCLI extension in Chrome or Chromium.')
    if status == 77:
        raise SourceError('login_required', 'Sign in to Douyin in the connected browser.')
    if status == 75:
        raise SourceError('network_error', 'OpenCLI browser search timed out.')
    if status != 0:
        if re.search(rb'navigation rejected|attach failed', diagnostic.lower()):
            raise SourceError('browser_tab_unavailable', 'OpenCLI could not open or attach to its Douyin tab. Douyin login was not checked.')
        raise SourceError('failed', 'OpenCLI did not return Douyin video search results.')
    try:
        return json.loads(output)
    except ValueError:
        raise SourceError('failed', 'OpenCLI returned invalid JSON.') from None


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
