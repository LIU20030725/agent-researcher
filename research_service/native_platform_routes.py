"""Loopback-only platform settings API mounted under the service origin guard."""
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import native_douyin_connection as douyin_browser
from .bilibili import SourceError
from .native_platform_connections import ConnectionError


PlatformId = Annotated[str, Path(pattern=r'^[a-z][a-z0-9_]{0,40}$')]
JobId = Annotated[str, Path(pattern=r'^[a-f0-9]{32}$')]


class Revision(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    version: int = Field(ge=0)


class Configuration(Revision):
    free_only_confirmed: bool = False


class Credentials(Configuration):
    fields: dict[str, str] = Field(min_length=1, max_length=4, repr=False)


class SessionImport(Revision):
    session: dict = Field(repr=False)
    verify_first: bool = False


class OpenBrowserLogin(Revision):
    browser: Literal['chrome', 'msedge'] | None = None


class BrowserLoginAction(Revision):
    id: str = Field(pattern=r'^[a-f0-9]{32}$')


class CheckRequest(Revision):
    confirmed: bool


class CancelRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')


class DouyinBrowserPreference(CancelRequest):
    auto_start: bool = Field(strict=True)


async def _body(request, model, maximum=2048):
    if request.headers.get('content-type', '').partition(';')[0].strip().lower() != 'application/json':
        raise ConnectionError('invalid_platform_request', 400)
    raw = bytearray()
    async for part in request.stream():
        raw.extend(part)
        if len(raw) > maximum:
            raise ConnectionError('platform_request_too_large', 413)
    try:
        return model.model_validate(json.loads(raw))
    except (ValidationError, ValueError, UnicodeError, RecursionError):
        raise ConnectionError('invalid_platform_request', 400) from None


def platform_router(native):
    manager = native.platform_connections
    router = APIRouter(prefix='/api/native/platforms')

    def respond(callback, status=200):
        try:
            data = callback()
        except ConnectionError as exc:
            data, status = {'error': exc.code}, exc.status
        return JSONResponse(data, status_code=status, headers={'Cache-Control': 'no-store'})

    async def change(request, model, callback, status=200, maximum=2048):
        try:
            value = await _body(request, model, maximum)
        except ConnectionError as exc:
            return JSONResponse({'error': exc.code}, status_code=exc.status, headers={'Cache-Control': 'no-store'})
        return respond(lambda: callback(value), status)

    @router.get('/{platform}/connection')
    async def get_connection(platform: PlatformId):
        return respond(lambda: manager.detail(platform))

    @router.get('/douyin/browser-connection')
    async def get_douyin_browser():
        result = await douyin_browser.connection_status()
        return respond(lambda: result)

    async def douyin_action(request, model, action):
        async def execute(value):
            try:
                return await action(value)
            except SourceError as exc:
                raise ConnectionError(exc.status) from None
            except TimeoutError:
                raise ConnectionError('douyin_pairing_unavailable') from None
            except OSError:
                raise ConnectionError('douyin_browser_unavailable') from None
        return await local_credential_action(request, model, execute)

    @router.post('/douyin/browser-connection/open')
    async def open_douyin_browser(request: Request):
        async def open_window(_):
            await douyin_browser.open_login()
            return {'opened': True}
        return await douyin_action(request, CancelRequest, open_window)

    @router.post('/douyin/browser-connection/pair')
    async def pair_douyin_browser(request: Request):
        async def pair(value):
            await douyin_browser.pair(value.auto_start)
            return await douyin_browser.connection_status()
        return await douyin_action(request, DouyinBrowserPreference, pair)

    @router.post('/douyin/browser-connection/preference')
    async def save_douyin_browser(request: Request):
        async def save(value):
            douyin_browser.set_auto_start(value.auto_start)
            return await douyin_browser.connection_status()
        return await douyin_action(request, DouyinBrowserPreference, save)

    @router.post('/douyin/browser-connection/warmup', status_code=202)
    async def warm_douyin_browser(request: Request):
        # The startup signal may also come from the local Codex MCP App.
        return await change(request, CancelRequest, lambda _: native.schedule_douyin_warmup(), 202)

    @router.post('/{platform}/connection')
    async def save_connection(platform: PlatformId, request: Request):
        return await change(request, Configuration, lambda value: manager.configure(platform, value.version, value.free_only_confirmed))

    @router.post('/{platform}/credentials')
    async def save_credentials(platform: PlatformId, request: Request):
        if request.headers.get('x-research-local-authorization') != '1':
            return respond(lambda: {'error': 'platform_credentials_require_local_ui'}, 403)
        return await change(request, Credentials, lambda value: manager.save_credentials(
            platform, value.version, value.fields, value.free_only_confirmed))

    @router.post('/{platform}/session-import')
    async def import_session(platform: PlatformId, request: Request):
        return await local_credential_action(request, SessionImport, lambda value: manager.import_session(
            platform, value.version, value.session, verify_first=value.verify_first), maximum=70 * 1024)

    async def local_credential_action(request, model, callback, maximum=2048):
        if request.headers.get('x-research-local-authorization') != '1':
            return respond(lambda: {'error': 'platform_credentials_require_local_ui'}, 403)
        try:
            result = await callback(await _body(request, model, maximum))
        except ConnectionError as exc:
            return JSONResponse({'error': exc.code}, status_code=exc.status, headers={'Cache-Control': 'no-store'})
        return respond(lambda: result)

    @router.post('/{platform}/browser-login/open')
    async def open_browser_login(platform: PlatformId, request: Request):
        return await local_credential_action(
            request, OpenBrowserLogin, lambda value: manager.open_media_login(platform, value.version, value.browser))

    @router.post('/{platform}/browser-login/finish')
    async def finish_browser_login(platform: PlatformId, request: Request):
        return await local_credential_action(request, BrowserLoginAction, lambda value: manager.finish_media_login(platform, value.version, value.id))

    @router.post('/{platform}/browser-login/cancel')
    async def cancel_browser_login(platform: PlatformId, request: Request):
        return await local_credential_action(request, BrowserLoginAction, lambda value: manager.cancel_media_login(platform, value.id))

    @router.post('/{platform}/login')
    async def begin_login(platform: PlatformId, request: Request):
        return await change(request, Revision, lambda value: manager.begin_login(platform, value.version), 202)

    @router.get('/{platform}/login/{login_id}')
    async def get_login(platform: PlatformId, login_id: JobId):
        return respond(lambda: manager.login(platform, login_id))

    @router.post('/{platform}/checks')
    async def begin_check(platform: PlatformId, request: Request):
        def check(value):
            if not value.confirmed:
                raise ConnectionError('platform_check_confirmation_required', 400)
            return manager.start_check(platform, value.version)
        return await change(request, CheckRequest, check, 202)

    @router.get('/{platform}/checks/{check_id}')
    async def get_check(platform: PlatformId, check_id: JobId):
        return respond(lambda: manager.check(platform, check_id))

    @router.post('/{platform}/checks/{check_id}/cancel')
    async def cancel_check(platform: PlatformId, check_id: JobId, request: Request):
        try:
            await _body(request, CancelRequest)
            data = await manager.cancel_check(platform, check_id)
            return respond(lambda: data)
        except ConnectionError as exc:
            return JSONResponse({'error': exc.code}, status_code=exc.status, headers={'Cache-Control': 'no-store'})

    @router.post('/{platform}/disconnect')
    async def disconnect(platform: PlatformId, request: Request):
        return await change(request, Revision, lambda value: manager.disconnect(platform, value.version))

    return router
