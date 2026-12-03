"""Pair and reopen the dedicated Windows browser used for Douyin search."""
import asyncio
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

import httpx

from .bilibili import SourceError
from .instance_identity import effective_database
from .native_douyin_browser import VERSION, NativeDouyinBrowser, _browser_command, browser_environment, opencli_command
from .ownership import ServiceOwnership


_PROFILE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
_DOUYIN = 'https://www.douyin.com/'
_DAEMON = 'http://127.0.0.1:19825/status'
_START_TIMEOUT = 12


def browser_directory():
    local = os.environ.get('LOCALAPPDATA')
    return Path(local) / 'AgentResearcher' / 'DouyinBrowser' if os.name == 'nt' and local else None


def browser_executable(directory):
    if directory is None:
        return None
    portable = sorted((directory / 'runtime').glob('chromium-*/chrome-win64/chrome.exe'), reverse=True)
    installed = [Path(os.environ[base]) / 'Google/Chrome/Application/chrome.exe'
                 for base in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA') if os.environ.get(base)]
    return next((path for path in portable + installed if path.is_file()), None)


def binding_file():
    db = effective_database(Path(__file__).resolve().parents[1])
    return db.with_name(db.name + '.douyin-browser.json')


def read_binding():
    try:
        value = json.loads(binding_file().read_bytes())
        if (_PROFILE_ID.fullmatch(value['context_id']) and type(value['auto_start']) is bool
                and datetime.fromisoformat(value['verified_at']).tzinfo is not None):
            return value
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def save_binding(binding):
    path = binding_file()
    temporary = path.with_name(f'{path.name}.{uuid4().hex}.tmp')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps(binding), encoding='utf-8')
        temporary.replace(path)
    except OSError:
        raise SourceError('douyin_binding_unavailable', 'Could not save the Douyin browser binding.') from None
    finally:
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass


def set_auto_start(enabled):
    binding = read_binding()
    if not binding:
        raise SourceError('douyin_binding_required', 'Pair the dedicated Douyin browser first.')
    save_binding({**binding, 'auto_start': enabled})


async def daemon_profiles():
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=1.5) as client:
            response = await client.get(_DAEMON, headers={'X-OpenCLI': '1'})
            response.raise_for_status()
            status = response.json()
    except (httpx.HTTPError, ValueError):
        return None
    if not isinstance(status, dict) or status.get('daemonVersion') != VERSION:
        raise SourceError('douyin_daemon_version', 'The running OpenCLI daemon is incompatible.')
    return tuple(profile['contextId'] for profile in status.get('profiles', [])
                 if isinstance(profile, dict) and profile.get('extensionConnected') is True
                 and isinstance(profile.get('contextId'), str) and _PROFILE_ID.fullmatch(profile['contextId']))


def _spawn(command, *, visible):
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env=browser_environment(), creationflags=0 if visible else subprocess.CREATE_NO_WINDOW)
    except OSError:
        raise SourceError('douyin_browser_unavailable', 'Could not start the local browser dependency.') from None


async def _start_daemon():
    if await daemon_profiles() is not None:
        return
    command = opencli_command()
    if command is None:
        raise SourceError('unconfigured', 'The supported OpenCLI release is unavailable.')
    daemon = Path(command[1]).with_name('daemon.js')
    _spawn((command[0], str(daemon)), visible=False)
    for _ in range(12):
        await asyncio.sleep(0.25)
        if await daemon_profiles() is not None:
            return
    raise SourceError('browser_bridge_unavailable', 'The local OpenCLI daemon did not start.')


def _open_browser(directory, url):
    executable = browser_executable(directory)
    if executable is None:
        raise SourceError('douyin_browser_unavailable', 'Chrome or Chrome for Testing is unavailable.')
    args = [str(executable), f'--user-data-dir={directory / "profile"}', '--profile-directory=Default',
            '--no-first-run', '--no-default-browser-check', '--disable-background-mode', '--new-window']
    extension = directory / 'extension-1.0.22'
    if executable.is_relative_to(directory / 'runtime') and (extension / 'manifest.json').is_file():
        args.append(f'--load-extension={extension}')
    _spawn([*args, url], visible=True)


def _require_browser():
    directory = browser_directory()
    if browser_executable(directory) is None:
        raise SourceError('douyin_browser_unavailable', 'Chrome or Chrome for Testing is unavailable.')
    if opencli_command() is None:
        raise SourceError('unconfigured', 'The supported OpenCLI release is unavailable.')
    return directory


async def _with_browser_lock(directory, action):
    # The UI backend and native research workers are separate processes.
    owner = ServiceOwnership(directory / 'connection')
    async with asyncio.timeout(_START_TIMEOUT):
        while True:
            try:
                owner.__enter__()
                break
            except RuntimeError:
                await asyncio.sleep(0.2)
        try:
            return await action()
        finally:
            owner.__exit__(None, None, None)


async def open_login():
    directory = _require_browser()

    async def open_window():
        await _start_daemon()
        _open_browser(directory, _DOUYIN)

    await _with_browser_lock(directory, open_window)


async def connection_status():
    binding = read_binding()
    state = 'unpaired'
    if binding:
        try:
            profiles = await daemon_profiles()
            state = 'connected' if binding['context_id'] in (profiles or ()) else 'disconnected'
        except SourceError as exc:
            state = exc.status
    return {'state': state, 'auto_start': bool(binding and binding['auto_start']),
            'verified_at': binding['verified_at'] if binding else None,
            'browser_available': browser_executable(browser_directory()) is not None,
            'opencli_available': opencli_command() is not None}


async def _matches_marker(profile, marker):
    command = opencli_command()
    if not command:
        return False
    session = ('--profile', profile, 'browser', f'agent-research-douyin-pair-{uuid4().hex}')
    env = browser_environment()
    bound = False
    try:
        async with asyncio.timeout(2.5):
            result = await _browser_command(command, (*session, 'bind'), env)
        bound = True
        return isinstance(result, dict) and result.get('url') == marker
    except (SourceError, TimeoutError):
        return False
    finally:
        if bound:
            try:
                async with asyncio.timeout(2):
                    await _browser_command(command, (*session, 'unbind'), env, json_result=False)
            except (SourceError, TimeoutError):
                pass


async def pair(auto_start):
    from .native_douyin_browser import run_search
    from .storage import now

    directory = _require_browser()
    marker = f'data:text/html,%3Ctitle%3EAgent%20Researcher%3C%2Ftitle%3EAgent%20Researcher%20-%20Douyin#{uuid4().hex}'

    async def identify():
        await _start_daemon()
        _open_browser(directory, marker)
        while True:
            profiles = await daemon_profiles() or ()
            if len(profiles) > 12:
                raise SourceError('douyin_pairing_unavailable', 'Too many browser profiles are connected.')
            matches = [profile for profile, matched in zip(profiles, await asyncio.gather(
                *(_matches_marker(profile, marker) for profile in profiles))) if matched]
            if len(matches) == 1:
                return matches[0]
            await asyncio.sleep(0.4)

    profile = await _with_browser_lock(directory, identify)
    async def search(query, limit):
        return await run_search(query, limit, paired_profile=profile)

    if not any(row['content'] for row in await NativeDouyinBrowser(search).search('机器人', 1)):
        raise SourceError('browser_results_unavailable', 'The verification search returned no video cards.')
    save_binding({'context_id': profile, 'auto_start': auto_start, 'verified_at': now()})


async def restore_binding(binding):
    profile = binding['context_id']
    if profile in (await daemon_profiles() or ()):
        return
    directory = _require_browser()

    async def restore():
        if profile in (await daemon_profiles() or ()):
            return
        await _start_daemon()
        # Avoid opening duplicate windows when several workers or tabs retry.
        last_launch = directory / 'last-restore'
        if not last_launch.exists() or time.time() - last_launch.stat().st_mtime >= _START_TIMEOUT:
            last_launch.touch()
            _open_browser(directory, 'about:blank')
        while profile not in (await daemon_profiles() or ()):
            await asyncio.sleep(0.35)
        last_launch.unlink(missing_ok=True)

    try:
        await _with_browser_lock(directory, restore)
    except TimeoutError:
        raise SourceError('browser_bridge_unavailable', 'The paired Douyin browser did not reconnect.') from None
    except OSError:
        raise SourceError('douyin_browser_unavailable', 'Could not access the dedicated browser directory.') from None


async def warmup():
    binding = read_binding()
    if binding and binding['auto_start']:
        try:
            await restore_binding(binding)
        except SourceError:
            return
