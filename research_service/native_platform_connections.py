"""Service-owned platform settings and redacted connection, login and check records."""
import asyncio
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

from .bilibili import SourceError
from .native_douyin_official import external_configuration
from .native_github_content import external_token
from . import native_mediacrawler as media
from .native_media_login import BrowserLoginError, MediaLoginWindows
from .native_patents import OPSConfig
from . import native_platform_credentials as credentials
from .native_platform_checks import MEDIA_SEARCH_PROBE_VERSION, PROBES, PlatformProbe, ProbeDefinition, probe_definition
from . import native_douyin_browser
from .native_douyin_connection import read_binding as douyin_browser_binding
from .native_platform_config import use_platform_configurations
from .patents_public import PublicPatentConfig
from .storage import now


@dataclass(frozen=True)
class ConnectionRoute:
    kind: str
    title: str
    reference: str | None = None
    official_url: str | None = None
    free_confirmation: bool = False


MANAGED = {
    'bilibili': ConnectionRoute('mediacrawler_session', 'MediaCrawler · B 站', 'RESEARCH_MEDIACRAWLER_CONFIG'),
    'xiaohongshu': ConnectionRoute('mediacrawler_session', 'MediaCrawler · 小红书', 'RESEARCH_MEDIACRAWLER_CONFIG'),
    'zhihu': ConnectionRoute('mediacrawler_session', 'MediaCrawler · 知乎', 'RESEARCH_MEDIACRAWLER_CONFIG'),
    'x': ConnectionRoute('twscrape_session', 'twscrape · X 会话', 'RESEARCH_X_ACCOUNTS_DB'),
    'github': ConnectionRoute('official_api', 'GitHub Discussions 官方 GraphQL', 'RESEARCH_GITHUB_TOKEN_FILE',
                             'https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens'),
    'google_patents': ConnectionRoute('public_web', 'Google Patents 公开检索'),
    'epo_ops': ConnectionRoute('official_api', 'EPO OPS 官方免费账号接口', 'RESEARCH_EPO_OPS_CONFIG',
                              'https://developers.epo.org/', True),
    'douyin': ConnectionRoute('official_api', '抖音开放平台视频垂搜', 'RESEARCH_DOUYIN_OFFICIAL_CONFIG',
                             'https://developer.open-douyin.com/', True),
}

SETUP = {
    'web': '公开网页使用当前模型入口支持的检索方式。平台页无法独立测试模型侧搜索。',
    'bilibili': '在设置打开独立登录窗口并完成网页登录，再检测会话、搜索和公开视频简介。',
    'xiaohongshu': '在设置打开独立登录窗口并完成网页登录，再检测会话、搜索和帖子正文。',
    'zhihu': '在调研平台登录知乎或导入自己的会话，再检测会话、搜索和帖子正文。',
    'x': '在常用浏览器登录 X，再按表单说明提交当前会话。',
    'youtube': '安装固定版 yt-dlp 后即可匿名连接。点击「检测平台能力」分别核对搜索和公开视频简介。如果已有可用的本机 HTTP 代理，可通过 RESEARCH_YOUTUBE_PROXY 指定。',
    'github': '公开仓库、README、Issue 和 Release 可匿名使用。需要搜索或读取 Discussions 时，再填写有权访问目标仓库的 GitHub 令牌。',
    'google_patents': '公开搜索与单篇摘要、权利要求，不需要账号。后台已有的可选代理仍由部署方维护。',
    'epo_ops': '在 EPO 官方门户注册免费账号并准备已授权的应用凭据，由后台配置文件引用指定。接口验证消耗免费请求额度。',
    'douyin': '在抖音开放平台确认应用获批 aweme.dy.video_search，后台提供有效 client token、设备标识和配额确认。只读搜索与基础信息。',
    'espacenet': '可从方案导入用户保存的公开 HTML，记录用户提供的出处。',
    'wipo': '可从方案导入用户保存的公开 HTML，记录用户提供的出处。',
    'cnipa': '当前没有可执行的站内查询或账号接入。可在方案中提供允许读取的资料。',
}

PROBE_LIFETIME = timedelta(hours=24)
LOGIN_LIFETIME = timedelta(minutes=30)
_PREVIOUS_MEDIA_CHECKS = {
    'mediacrawler-session-v1': {'session'},
    MEDIA_SEARCH_PROBE_VERSION: {'session', 'search'},
}
class ConnectionError(ValueError):
    def __init__(self, code, status=409):
        super().__init__(code)
        self.code = code
        self.status = status


def _read_legacy(platform):
    if platform in media.SESSION_IMPORTS:
        try:
            return media.external_configuration(platform), None
        except SourceError:
            return None, None
    if platform == 'github':
        return external_token(), None
    if platform == 'x':
        from .native_social_tools import x_database
        try:
            return {'accounts_db': x_database()}, None
        except SourceError:
            return None, None
    if platform == 'google_patents':
        try:
            return asdict(PublicPatentConfig.from_env()), None
        except ValueError:
            return {'enabled': False, 'proxy': None}, 'invalid_local_configuration'
    if platform == 'epo_ops':
        config = OPSConfig.from_env()
        return asdict(config) if config.ready() else {}, None
    try:
        config = external_configuration()
        config.pop('client_token_file', None)
        return config, None
    except SourceError as exc:
        return None, 'token_expired' if exc.status == 'expired' else None


def _stamp(path):
    try:
        if path and Path(path).is_absolute():
            info = Path(path).stat()
            return (info.st_ino, info.st_size, info.st_mtime_ns)
    except (OSError, ValueError):
        pass
    return None


def _reference_revision(platform):
    if platform == 'google_patents':
        return hashlib.sha256(json.dumps([os.getenv('PATENTS_PUBLIC_ENABLED'), os.getenv('PATENTS_PUBLIC_PROXY')]).encode()).hexdigest()
    route = MANAGED.get(platform)
    if not route or not route.reference:
        return None
    path = os.getenv(route.reference)
    stamp = [_stamp(path)]
    if platform in {'douyin', *media.SESSION_IMPORTS} and stamp[0] and stamp[0][1] <= 32768:
        try:
            data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
            reference = data['client_token_file'] if platform == 'douyin' else data['sessions'][platform]
            stamp.append(_stamp(reference))
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return hashlib.sha256(json.dumps(stamp).encode()).hexdigest() if stamp[0] else None


class PlatformConnections:
    def __init__(self, store, transport=None, youtube_runner=None, timeout=45, active_workers=None):
        self.store = store
        self.workers = {}
        self.transport = transport
        self.youtube_runner = youtube_runner
        self.timeout = timeout
        self.active_workers = active_workers if active_workers is not None else {}
        self.media_windows = MediaLoginWindows()
        with store.lock:
            store.db.executescript('''
                CREATE TABLE IF NOT EXISTS native_platform_connections (id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS native_platform_credentials (id TEXT PRIMARY KEY, protected BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS native_platform_jobs (
                    id TEXT PRIMARY KEY, platform TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS native_platform_job_lookup ON native_platform_jobs (platform, kind);
            ''')

    def _record(self, platform):
        found = self.store.db.execute('SELECT data FROM native_platform_connections WHERE id=?', (platform,)).fetchone()
        return json.loads(found[0]) if found else {'version': 0, 'enabled': None, 'updated_at': None}

    def _effective(self, platform, record):
        enabled = record['enabled']
        if enabled is False:
            if platform == 'google_patents':
                return {'enabled': False, 'proxy': None}, None
            return ({} if platform == 'epo_ops' else None), None
        if record.get('credential_source') == 'local_form':
            row = self.store.db.execute('SELECT protected FROM native_platform_credentials WHERE id=?', (platform,)).fetchone()
            try:
                if not row:
                    raise ValueError('missing credential')
                config = json.loads(credentials.unprotect(platform, row[0]))
                if platform == 'douyin' and datetime.fromisoformat(config['expires_at']) <= datetime.now(timezone.utc):
                    return None, 'token_expired'
                if platform in media.SESSION_IMPORTS:
                    try:
                        runtime, _ = media.runtime_configuration(platform)
                    except SourceError:
                        return None, 'mediacrawler_runtime_unavailable'
                    return {**runtime, 'session_state': config}, None
                return config, None
            except (OSError, ValueError, KeyError, TypeError):
                return ({} if platform == 'epo_ops' else None), 'platform_credentials_unreadable'
        config, reason = _read_legacy(platform)
        if platform == 'google_patents':
            if enabled is not None and not reason:
                config = {**config, 'enabled': enabled}
        return config, reason

    @staticmethod
    def _revision(platform, record):
        if record['enabled'] is False:
            return None
        if record.get('credential_source') == 'local_form':
            if platform in media.SESSION_IMPORTS:
                return f"local:{record['version']}:{_stamp(os.getenv('RESEARCH_MEDIACRAWLER_CONFIG'))}"
            return f"local:{record['version']}"
        return _reference_revision(platform)

    def runtimes(self, platforms):
        """Resolve referenced secrets in memory only; SQLite stores selection/version only."""
        with self.store.lock:
            result = {}
            for platform in set(platforms) & MANAGED.keys():
                record = self._record(platform)
                config, reason = self._effective(platform, record)
                revision = self._revision(platform, record)
                result[platform] = (record, config, reason, revision)
            return result

    def launch(self, platforms):
        runtime = self.runtimes(platforms)
        bindings, configurations = {}, {}
        with self.store.lock:
            for platform, (record, config, _, reference_revision) in runtime.items():
                check = self._latest(platform, 'check')
                if self._current(check, record, reference_revision) and self._fresh(check) and check['state'] == 'completed':
                    if check['authorization_state'] in ('denied', 'expired'):
                        config = {} if platform == 'epo_ops' else None
                route = MANAGED[platform].kind
                if platform == 'github':
                    route = 'anonymous_rest_and_official_graphql' if config else 'anonymous_rest'
                elif platform == 'douyin' and not config and native_douyin_browser.opencli_command():
                    route = 'browser_search'
                bindings[platform] = {'version': record['version'], 'route': route}
                configurations[platform] = config
        return bindings, configurations

    @staticmethod
    def _require_platform(platform):
        from .native_platforms import PLATFORM_IDS
        if platform not in PLATFORM_IDS:
            raise ConnectionError('unknown_platform', 404)

    def _latest(self, platform, kind):
        row = self.store.db.execute('''SELECT data FROM native_platform_jobs WHERE platform=? AND kind=?
                                      ORDER BY rowid DESC LIMIT 1''', (platform, kind)).fetchone()
        return json.loads(row[0]) if row else None

    def _job(self, platform, kind, identity):
        row = self.store.db.execute('SELECT data FROM native_platform_jobs WHERE platform=? AND kind=? AND id=?',
                                    (platform, kind, identity)).fetchone()
        if not row:
            raise ConnectionError('platform_job_not_found', 404)
        return json.loads(row[0])

    def _write_job(self, job, create=False):
        with self.store.lock:
            content = json.dumps(job, ensure_ascii=False)
            if create:
                self.store.db.execute('INSERT INTO native_platform_jobs VALUES (?,?,?,?)',
                                      (job['id'], job['platform'], job['kind'], content))
                self.store.db.execute('''DELETE FROM native_platform_jobs WHERE platform=? AND kind=? AND id NOT IN
                                         (SELECT id FROM native_platform_jobs WHERE platform=? AND kind=? ORDER BY rowid DESC LIMIT 20)''',
                                      (job['platform'], job['kind'], job['platform'], job['kind']))
            else:
                self.store.db.execute('UPDATE native_platform_jobs SET data=? WHERE id=?', (content, job['id']))
            self.store.db.commit()

    @staticmethod
    def _public(job):
        return {key: value for key, value in job.items() if key not in ('reference_revision', 'kind')}

    @staticmethod
    def _current(job, record, reference_revision):
        return job and job['version'] == record['version'] and job.get('reference_revision') == reference_revision

    @staticmethod
    def _fresh(check):
        return check and check.get('finished_at') and datetime.fromisoformat(check['finished_at']) + PROBE_LIFETIME > datetime.now(timezone.utc)

    def decorate(self, row, runtime=None):
        platform = row['id']
        route = MANAGED.get(platform)
        probe = probe_definition(row)
        browser = platform == 'douyin' and row.get('access_mode') == 'browser_search' and row['state'] != 'unconfigured'
        record, config, reason, reference_revision = runtime or ({'version': 0, 'enabled': None, 'updated_at': None}, None, None, None)
        authorization = row['authorization_state']
        if route and route.reference and not browser:
            authorization = 'unverified' if config else 'missing'
        if reason == 'token_expired' and not browser:
            authorization = 'expired'
        if record['enabled'] is False and platform != 'github' and not browser:
            row.update(state='unconfigured', configuration_state='disabled')
        with self.store.lock:
            check = self._latest(platform, 'check') if probe else None
            login = self._latest(platform, 'login') if route and route.official_url else None
            previous_media_check = (platform in media.SESSION_IMPORTS and check
                                    and _PREVIOUS_MEDIA_CHECKS.get(check['adapter_version']) == set(check.get('capabilities', {})))
            if not self._current(check, record, reference_revision) or (check['adapter_version'] != probe.adapter_version and not previous_media_check):
                check = None
            active = check and check['state'] == 'checking'
            fresh = check and check['state'] == 'completed' and self._fresh(check)
            if not browser and login and login['version'] == record['version'] and \
               self._login_status(login)['state'] == 'waiting_user' and authorization in ('missing', 'unverified'):
                authorization = 'waiting_user'
        if fresh and row['state'] == 'ready_unverified':
            authorization = check['authorization_state'] if check['authorization_state'] != 'unverified' else authorization
            if authorization == 'denied' and platform != 'github':
                row['state'] = 'login_required'
        availability = self._capabilities(row, probe, check if fresh or active else None)
        binding = douyin_browser_binding() if browser and not active else None
        if (binding and self._fresh({'finished_at': binding['verified_at']})
                and (not check or binding['verified_at'] > (check['finished_at'] or check['started_at']))):
            row.update(state='ready_unverified', authorization_state='authorized',
                       capability_states={**availability, **{name: {'state': 'available'} for name in probe.capabilities}},
                       configuration_reason=None, checked_at=binding['verified_at'], check_state='completed',
                       network_state='responded', verified=True)
            return row
        row.update(authorization_state=authorization, capability_states=availability,
                   configuration_reason=reason,
                   checked_at=check.get('finished_at') if check else None,
                   check_state='checking' if active else 'completed' if fresh else 'stale' if check and check['state'] == 'completed' else 'unverified',
                   network_state=check['network_state'] if fresh else 'unverified',
                   verified=bool(fresh and any(item['state'] == 'available' for item in check['capabilities'].values())))
        return row

    @staticmethod
    def _capabilities(row, probe, check):
        declared = {k: {'state': 'unverified' if val is True else 'unsupported'} for k, val in row['capabilities'].items() if type(val) is bool}
        declared.setdefault('original_images', {'state': 'unverified' if row['id'] == 'web' else 'unsupported'})
        for key in ('screenshots', 'subtitles', 'video_frames'):
            declared.setdefault(key, {'state': 'unsupported'})
        if probe:
            declared.update({key: {'state': 'unverified'} for key in probe.capabilities})
        if check and check['state'] == 'checking':
            declared.update({key: {'state': 'checking'} for key in probe.capabilities})
        elif check:
            declared.update(check['capabilities'])
            search = check['capabilities'].get('search')
            checked_by_search = {'github': 'repositories', 'youtube': 'video_metadata'}.get(row['id'])
            if search and checked_by_search and checked_by_search in declared:
                declared[checked_by_search] = search
        return declared

    def detail(self, platform):
        from .native_platforms import platform_status
        self._require_platform(platform)
        row = platform_status([platform], connections=self)['platforms'][0]
        route = MANAGED.get(platform)
        probe = probe_definition(row)
        session_import = None
        if platform in media.SESSION_IMPORTS:
            try:
                media.runtime_configuration(platform)
                ready = True
            except SourceError:
                ready = False
            session_import = {'runtime_ready': ready, 'available': credentials.available(),
                              'official_url': media.SESSION_IMPORTS[platform][1]}
            window = self.media_windows.get(platform)
            session_import['browser_login'] = window.public() if window else None
        with self.store.lock:
            record = self._record(platform)
            login = self._latest(platform, 'login') if route and route.official_url else None
            recent = self.store.db.execute('SELECT data FROM native_platform_jobs WHERE platform=? AND kind=? ORDER BY rowid DESC LIMIT 5',
                                          (platform, 'check')).fetchall() if probe else []
        return {
            'platform': row,
            'connection': {**record, 'configurable': route is not None, 'route': route.kind if route else row.get('access_mode', 'managed_elsewhere'),
                           'route_label': row['route'] if platform == 'douyin' or not route else route.title, 'reference_name': route.reference if route else None,
                           'free_confirmation_required': route.free_confirmation if route else False,
                           'login_available': bool(route and route.official_url),
                           'credential_form_available': platform in credentials.OFFICIAL_PORTALS and credentials.available(),
                           'authorization_portal': credentials.OFFICIAL_PORTALS.get(platform), 'session_import': session_import,
                           'setup': SETUP.get(platform, '按照该渠道的读取范围使用；连接状态仅反映本地配置。')},
            'login': self._login_status(login) if login else None,
            'probe': {'sample': probe.query, 'accounting': probe.accounting, 'max_operations': probe.maximum,
                      'adapter_version': probe.adapter_version} if probe else None,
            'recent_checks': [self._public(json.loads(result[0])) for result in recent],
        }

    def _ensure_mutable(self, platform, version, *, protect_work=False):
        record = self._record(platform)
        if version != record['version']:
            raise ConnectionError('platform_configuration_changed')
        if any(not task.done() and identity[0] == platform for identity, task in self.workers.items()):
            raise ConnectionError('platform_check_running')
        if protect_work:
            rows = self.store.db.execute('''SELECT task.id, task.data FROM native_tasks AS task
                WHERE (json_extract(task.data, '$.status') IN ('queued','running','pausing','paused')
                       OR json_extract(task.data, '$.worker_cleanup_pending') = 1)
                AND EXISTS (SELECT 1 FROM json_each(task.data, '$.plan.sources') WHERE value=?)''', (platform,)).fetchall()
            ids = [row[0] for row in rows]
            for task_id, worker in self.active_workers.items():
                if task_id in ids or worker.done():
                    continue
                row = self.store.db.execute('SELECT data FROM native_tasks WHERE id=?', (task_id,)).fetchone()
                if row and platform in json.loads(row[0]).get('plan', {}).get('sources', []):
                    ids.append(task_id)
            if ids:
                raise ConnectionError('platform_in_use')
        return record

    def _save(self, platform, version, enabled, *, protect_work=False):
        with self.store.lock, self.store.db:
            record = self._ensure_mutable(platform, version, protect_work=protect_work)
            if record['enabled'] is not enabled:
                record = {'version': version + 1, 'enabled': enabled, 'updated_at': now()}
                self.store.db.execute('INSERT OR REPLACE INTO native_platform_connections VALUES (?,?)', (platform, json.dumps(record)))
            if enabled is False:
                self.store.db.execute('DELETE FROM native_platform_credentials WHERE id=?', (platform,))
        return self.detail(platform)

    def configure(self, platform, version, free_only):
        self._require_platform(platform)
        route = MANAGED.get(platform)
        if not route:
            raise ConnectionError('platform_configuration_unsupported', 400)
        if route.free_confirmation and not free_only:
            raise ConnectionError('platform_free_quota_confirmation_required', 400)
        return self._save(platform, version, True)

    def save_credentials(self, platform, version, fields, free_only):
        if platform not in credentials.OFFICIAL_PORTALS or not credentials.available():
            raise ConnectionError('platform_credentials_unsupported', 400)
        if MANAGED[platform].free_confirmation and not free_only:
            raise ConnectionError('platform_free_quota_confirmation_required', 400)
        try:
            config = credentials.adapter_configuration(platform, fields)
        except ValueError:
            raise ConnectionError('invalid_platform_credentials', 400) from None
        return self._save_protected(platform, version, config)

    async def import_session(self, platform, version, state, verify_first=False):
        if platform not in media.SESSION_IMPORTS:
            raise ConnectionError('platform_credentials_unsupported', 400)
        try:
            state = media.validate_session(state, platform)
            if len(json.dumps(state, ensure_ascii=False, separators=(',', ':')).encode()) > media.MAX_SESSION_BYTES:
                raise ValueError('session too large')
        except (ValueError, RecursionError):
            raise ConnectionError('invalid_media_session', 400) from None
        runtime = self._media_login_runtime(platform, version)
        check = await self._verify_media_session(platform, runtime, state) if verify_first else None
        return self._save_protected(platform, version, state, verified_check=check)

    def _save_protected(self, platform, version, config, verified_check=None):
        with self.store.lock, self.store.db:
            self._ensure_mutable(platform, version)
            try:
                protected = credentials.protect(platform, json.dumps(config).encode('utf-8'))
            except OSError:
                raise ConnectionError('platform_credential_storage_failed', 503) from None
            record = {'version': version + 1, 'enabled': True, 'updated_at': now(), 'credential_source': 'local_form'}
            self.store.db.execute('INSERT OR REPLACE INTO native_platform_credentials VALUES (?,?)', (platform, protected))
            self.store.db.execute('INSERT OR REPLACE INTO native_platform_connections VALUES (?,?)', (platform, json.dumps(record)))
            if verified_check is not None:
                verified_check.update(version=record['version'], reference_revision=self._revision(platform, record))
                self._write_job(verified_check, create=True)
        return self.detail(platform)

    def _media_login_runtime(self, platform, version):
        if platform not in media.SESSION_IMPORTS or not credentials.available():
            raise ConnectionError('platform_credentials_unsupported', 400)
        with self.store.lock:
            self._ensure_mutable(platform, version)
        try:
            runtime, _ = media.runtime_configuration(platform)
        except SourceError:
            raise ConnectionError('mediacrawler_runtime_unavailable', 400) from None
        return runtime

    async def open_media_login(self, platform, version, browser=None):
        runtime = self._media_login_runtime(platform, version)
        try:
            return await self.media_windows.open(platform, version, runtime['python'], browser)
        except BrowserLoginError as exc:
            raise ConnectionError(str(exc), 503) from None

    async def finish_media_login(self, platform, version, identity):
        runtime = self._media_login_runtime(platform, version)
        window = self.media_windows.get(platform)
        if not window or window.id != identity or window.version != version:
            raise ConnectionError('media_login_expired')
        if window.capture_lock.locked():
            raise ConnectionError('platform_check_running')
        async with window.capture_lock:
            try:
                session = media.validate_session(await self.media_windows.capture(platform, window), platform)
            except (BrowserLoginError, ValueError) as exc:
                code = str(exc) if isinstance(exc, BrowserLoginError) else 'media_login_not_finished'
                raise ConnectionError(code, 400) from None
            check = await self._verify_media_session(platform, runtime, session)
            if self.media_windows.get(platform) is not window:
                raise ConnectionError('media_login_expired')
            await self.media_windows.close(platform, identity)
            return self._save_protected(platform, version, session, verified_check=check)

    async def _verify_media_session(self, platform, runtime, session):
        if not self.store.reserve_quota('platform-check:' + platform, now()[:10], 20):
            raise ConnectionError('platform_check_daily_limit', 429)
        definition = ProbeDefinition('账号会话', 'mediacrawler-session-v1', 1, ('session',), 'tool_operations')
        operations = []
        probe = PlatformProbe(platform, operations.append, definition=definition)
        started = now()
        try:
            with use_platform_configurations({platform: {**runtime, 'session_state': session}}):
                async with asyncio.timeout(23):
                    await probe.run()
        except TimeoutError:
            raise ConnectionError('check_timeout', 504) from None
        if probe.authorization != 'authorized':
            reason = probe.results['session'].get('reason', 'media_login_not_finished')
            raise ConnectionError(reason, 400)
        return {'id': uuid4().hex, 'platform': platform, 'kind': 'check', 'state': 'completed',
                'started_at': started, 'finished_at': now(), 'sample_ref': definition.query,
                'adapter_version': definition.adapter_version, 'authorization_state': probe.authorization,
                'network_state': probe.network, 'capabilities': probe.results,
                'budget': {'accounting': definition.accounting, 'limit': definition.maximum,
                           'used': len(operations), 'operations': operations}}

    async def cancel_media_login(self, platform, identity):
        await self.media_windows.close(platform, identity)
        return {'state': 'closed'}

    def disconnect(self, platform, version):
        self._require_platform(platform)
        if platform not in MANAGED:
            raise ConnectionError('platform_disconnect_unsupported', 400)
        return self._save(platform, version, False, protect_work=True)

    def _login_status(self, job):
        result = self._public(job)
        if job['version'] != self._record(job['platform'])['version']:
            result['state'] = 'superseded'
        elif datetime.fromisoformat(job['expires_at']) <= datetime.now(timezone.utc):
            result['state'] = 'expired'
        else:
            check = self._latest(job['platform'], 'check')
            if check and (job['platform'] != 'douyin' or check['adapter_version'] == PROBES['douyin'].adapter_version) and \
               check['version'] == job['version'] and check['started_at'] >= job['started_at'] and self._fresh(check) and \
               check['authorization_state'] == 'authorized' and self._current(check, job, self._revision(job['platform'], self._record(job['platform']))):
                result['state'] = 'verified'
        return result

    def begin_login(self, platform, version):
        self._require_platform(platform)
        route = MANAGED.get(platform)
        if not route or not route.official_url:
            raise ConnectionError('platform_login_unsupported', 400)
        with self.store.lock:
            record = self._ensure_mutable(platform, version)
            if record['enabled'] is False:
                raise ConnectionError('platform_reconnect_first')
            existing = self._latest(platform, 'login')
            if existing and self._login_status(existing)['state'] == 'waiting_user':
                return self._login_status(existing)
            job = {'id': uuid4().hex, 'platform': platform, 'kind': 'login', 'version': version,
                   'state': 'waiting_user', 'started_at': now(), 'official_url': route.official_url,
                   'expires_at': (datetime.now(timezone.utc) + LOGIN_LIFETIME).isoformat()}
            self._write_job(job, create=True)
            return self._public(job)

    def login(self, platform, identity):
        with self.store.lock:
            return self._login_status(self._job(platform, 'login', identity))

    def start_check(self, platform, version):
        from .native_platforms import platform_status
        self._require_platform(platform)
        if platform not in PROBES:
            raise ConnectionError('platform_check_unsupported', 400)
        with self.store.lock:
            record = self._ensure_mutable(platform, version)
            config, _ = self._effective(platform, record) if platform in MANAGED else (None, None)
            configurations = {platform: config} if platform in MANAGED else {}
            with use_platform_configurations(configurations):
                row = platform_status([platform])['platforms'][0]
            definition = probe_definition(row)
            if row['state'] != 'ready_unverified':
                raise ConnectionError('platform_local_configuration_incomplete', 400)
            if not self.store.reserve_quota('platform-check:' + platform, now()[:10], 20):
                raise ConnectionError('platform_check_daily_limit', 429)
            job = {'id': uuid4().hex, 'platform': platform, 'kind': 'check', 'version': version,
                   'reference_revision': self._revision(platform, record),
                   'state': 'checking', 'started_at': now(),
                   'finished_at': None, 'sample_ref': definition.query, 'adapter_version': definition.adapter_version,
                   'budget': {'accounting': definition.accounting, 'limit': definition.maximum, 'used': 0, 'operations': []},
                   'authorization_state': 'unverified', 'network_state': 'unverified', 'capabilities': {}}
            self._write_job(job, create=True)
            key = (platform, job['id'])
            task = asyncio.create_task(self._run_check(job, configurations, definition))
            self.workers[key] = task
            task.add_done_callback(lambda _: self.workers.pop(key, None))
            return self._public(job)

    async def _run_check(self, job, configurations, definition):
        def reserve(operation):
            if job['budget']['used'] >= job['budget']['limit']:
                raise SourceError('budget_exhausted', 'Platform check budget exceeded.')
            job['budget']['used'] += 1
            job['budget']['operations'].append(operation)
            self._write_job(job)

        probe = PlatformProbe(job['platform'], reserve, transport=self.transport, youtube_runner=self.youtube_runner, definition=definition)
        state, reason = 'completed', None
        try:
            with use_platform_configurations(configurations):
                async with asyncio.timeout(self.timeout):
                    await probe.run()
        except TimeoutError:
            state, reason = 'failed', 'check_timeout'
        except asyncio.CancelledError:
            state, reason = 'cancelled', 'cancelled_by_user'
        except Exception:
            state, reason = 'failed', 'check_failed'
        job.update(state=state, reason=reason, finished_at=now(), authorization_state=probe.authorization,
                   network_state=probe.network, capabilities=probe.results)
        self._write_job(job)

    def check(self, platform, identity):
        with self.store.lock:
            return self._public(self._job(platform, 'check', identity))

    async def cancel_check(self, platform, identity):
        with self.store.lock:
            job = self._job(platform, 'check', identity)
            task = self.workers.get((platform, identity))
        if job['state'] == 'checking' and task and not task.done():
            if not task.cancelling():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        with self.store.lock:
            job = self._job(platform, 'check', identity)
            if job['state'] == 'checking':
                job.update(state='cancelled', reason='cancelled_by_user', finished_at=now())
                self._write_job(job)
        return self._public(job)

    def recover(self):
        with self.store.lock:
            rows = self.store.db.execute('''SELECT data FROM native_platform_jobs WHERE kind='check'
                                           AND json_extract(data, '$.state')='checking' ''').fetchall()
            for (encoded,) in rows:
                job = json.loads(encoded)
                job.update(state='interrupted', reason='service_restarted', finished_at=now())
                self._write_job(job)

    async def close(self):
        for platform in list(self.media_windows.windows):
            await self.media_windows.close(platform)
        for platform, identity in list(self.workers):
            await self.cancel_check(platform, identity)
