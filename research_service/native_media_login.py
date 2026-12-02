"""User-initiated login in a fresh local browser context owned by Agent Researcher."""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import os
import sys
from uuid import uuid4

from .native_mediacrawler import ROOT, MAX_SESSION_BYTES, SESSION_IMPORTS, validate_session


COOKIE_SCOPE = {
    'bilibili': ('https://www.bilibili.com/', {'SESSDATA', 'buvid3', 'buvid4'}),
    'xiaohongshu': ('https://www.xiaohongshu.com/', {'web_session', 'a1'}),
    'zhihu': ('https://www.zhihu.com/', {'z_c0', 'd_c0'}),
}
REQUIRED_COOKIES = {
    'bilibili': {'SESSDATA'}, 'xiaohongshu': {'web_session', 'a1'}, 'zhihu': {'z_c0', 'd_c0'},
}
LIFETIME = timedelta(minutes=15)


class BrowserLoginError(ValueError):
    pass


@dataclass
class LoginWindow:
    id: str
    version: int
    expires_at: datetime
    process: asyncio.subprocess.Process
    browser: str | None = None
    job: object = None
    expiration: asyncio.TimerHandle | None = None
    capture_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def public(self):
        return {'id': self.id, 'expires_at': self.expires_at.isoformat()}


class MediaLoginWindows:
    def __init__(self):
        self.windows = {}
        self.launch_lock = asyncio.Lock()

    def get(self, platform):
        window = self.windows.get(platform)
        if window and window.process.returncode is None and window.expires_at > datetime.now(timezone.utc):
            return window
        return None

    async def _message(self, window, timeout=6):
        try:
            async with asyncio.timeout(timeout):
                message = json.loads(await window.process.stdout.readline())
            if isinstance(message, dict):
                return message
        except (OSError, ValueError, TimeoutError):
            pass
        raise BrowserLoginError('media_login_window_unavailable')

    async def open(self, platform, version, python, browser=None):
        async with self.launch_lock:
            existing = self.get(platform)
            if existing and existing.version == version and (browser is None or browser == existing.browser):
                return existing.public()
            await self.close(platform)
            window = None
            flags = {'creationflags': 0x08000000} if os.name == 'nt' else {}
            try:
                env = {key: value for key, value in os.environ.items() if key.upper() in {
                    'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATH', 'USERPROFILE', 'LOCALAPPDATA',
                    'APPDATA', 'SYSTEMDRIVE', 'PROGRAMFILES', 'PROGRAMFILES(X86)', 'PROGRAMW6432',
                    'USERNAME', 'PATHEXT',
                }}
                process = await asyncio.create_subprocess_exec(
                    python, '-m', 'research_service.native_media_login', platform, *([browser] if browser else []),
                    cwd=ROOT, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, limit=MAX_SESSION_BYTES + 1024, env=env, **flags)
                window = LoginWindow(uuid4().hex, version, datetime.now(timezone.utc) + LIFETIME, process, browser)
                self.windows[platform] = window
                if os.name == 'nt':
                    from .owned_job import OwnedJob
                    window.job = OwnedJob()
                    window.job.attach(process)
                if (await self._message(window, timeout=22)).get('ready') is not True:
                    raise BrowserLoginError('media_login_window_unavailable')
                window.expiration = asyncio.get_running_loop().call_later(
                    LIFETIME.total_seconds(), lambda: asyncio.create_task(self.close(platform, window.id)))
                return window.public()
            except (OSError, RuntimeError, BrowserLoginError):
                if window:
                    await self.close(platform, window.id)
                raise BrowserLoginError('media_login_window_unavailable') from None
            except asyncio.CancelledError:
                if window:
                    await self.close(platform, window.id)
                raise

    async def capture(self, platform, window):
        try:
            window.process.stdin.write(b'capture\n')
            await window.process.stdin.drain()
            message = await self._message(window)
        except (OSError, BrowserLoginError):
            await self.close(platform, window.id)
            raise BrowserLoginError('media_login_window_unavailable') from None
        except asyncio.CancelledError:
            await self.close(platform, window.id)
            raise
        session = message.get('session')
        if not session:
            raise BrowserLoginError('media_login_not_finished')
        return session

    async def close(self, platform, identity=None):
        window = self.windows.get(platform)
        if not window or (identity is not None and window.id != identity):
            return
        del self.windows[platform]
        if window.expiration:
            window.expiration.cancel()
        if window.process.returncode is None:
            try:
                window.process.stdin.close()
                async with asyncio.timeout(3):
                    await window.process.wait()
            except (OSError, TimeoutError):
                if window.process.returncode is None:
                    try:
                        window.process.kill()
                    except ProcessLookupError:
                        pass
            finally:
                if window.job:
                    window.job.close()
        elif window.job:
            window.job.close()


def _send(message):
    print(json.dumps(message, ensure_ascii=True), flush=True)


async def _browser_main(platform, channel=None):
    from playwright.async_api import async_playwright, Error

    url, names = COOKIE_SCOPE[platform]
    async with async_playwright() as playwright:
        async def launch(selected):
            # Dedicated application profile, never the user's daily browser profile.
            profile = ROOT / 'state' / 'platform-browser-profiles' / platform / selected
            profile.mkdir(parents=True, exist_ok=True)
            return await playwright.chromium.launch_persistent_context(
                str(profile), channel=selected, headless=False, timeout=15000,
                accept_downloads=False, no_viewport=True, locale='zh-CN',
                timezone_id='Asia/Shanghai')
        try:
            context = await launch(channel or 'chrome')
        except Error:
            if channel is not None:
                raise
            context = await launch('msedge')
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            # Announce the window before waiting on the site's network.
            _send({'ready': True})
            try:
                await page.goto(SESSION_IMPORTS[platform][1], wait_until='commit', timeout=12000)
            except Error:
                pass
            while await asyncio.to_thread(sys.stdin.buffer.readline) == b'capture\n':
                cookies = {row['name']: row['value'] for row in await context.cookies([url])
                           if row['name'] in names and row['value']}
                required = REQUIRED_COOKIES[platform]
                user_agent = await page.evaluate('navigator.userAgent')
                _send({'session': validate_session({'cookies': cookies, 'user_agent': user_agent}, platform) if required <= cookies.keys() else None})
        finally:
            await context.close()


if __name__ == '__main__':
    try:
        asyncio.run(_browser_main(*sys.argv[1:]))
    except Exception:
        # Keep browser stderr and session data out of service logs.
        sys.exit(1)
