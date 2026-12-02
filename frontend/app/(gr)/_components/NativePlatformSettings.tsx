'use client';

import {useEffect, useRef, useState} from 'react';
import {researchFetch} from '@/lib/research/hostApp';
import {nativePlatformsChangedEvent, platformPlanReadiness, useNativePlatformInventory, type NativePlatform} from '@/lib/research/nativePlatforms';
import PlatformAuthorization from './PlatformAuthorization';
import PlatformSessionImport, {type BrowserLogin, type LoginBrowser, type SessionImport} from './PlatformSessionImport';

type Login = {id: string; state: string; official_url: string; expires_at: string};
type Check = {
  id: string; version: number; state: string; started_at: string; finished_at: string | null; reason?: string;
  sample_ref: string; adapter_version: string; budget: {used: number; limit: number; accounting: string};
  capabilities: Record<string, {state: string; reason?: string}>;
};
type ConnectionDetail = {
  platform: NativePlatform;
  connection: {
    version: number; enabled: boolean | null; updated_at: string | null; configurable: boolean;
    route_label: string; reference_name: string | null; free_confirmation_required: boolean;
    login_available: boolean; setup: string;
    authorization_portal?: string | null; credential_form_available?: boolean;
    session_import?: SessionImport | null;
  };
  login: Login | null;
  probe: {sample: string; accounting: string; max_operations: number; adapter_version: string} | null;
  recent_checks: Check[];
};

const configurationText: Record<string, string> = {ready: '配置可用', unconfigured: '未配置', disabled: '已断开', not_implemented: '尚未接入'};
const authorizationText: Record<string, string> = {not_required: '无需账号', missing: '待授权', waiting_user: '等待用户操作', unverified: '待验证', authorized: '授权验证通过', denied: '授权或权限受限', expired: '令牌已过期'};
const networkText: Record<string, string> = {unverified: '待检测', responded: '平台已响应', failed: '连接失败'};
const capabilityText: Record<string, string> = {unverified: '待验证', checking: '检测中', available: '样本通过', limited: '本次样本受限', unsupported: '未支持'};
const checkText: Record<string, string> = {checking: '检测中', completed: '样本检测已完成', failed: '检测中断', cancelled: '已取消', interrupted: '服务重启后中断'};
const labels: Record<string, string> = {
  session: '账号会话',
  search_excerpt: '搜索卡片文字',
  search: '搜索', read: '正文读取', full_text: '全文', abstract: '摘要', claims: '权利要求', description: '简介或说明书',
  metadata: '基础信息', video_metadata: '视频基础信息', readme: 'README 正文', issues: 'Issue 正文', releases: 'Release 说明',
  repositories: '仓库', discussions: 'Discussion', discussion_search: 'Discussion 搜索', discussion_text: 'Discussion 正文',
  post_text: '帖子正文', comments: '评论', video_download: '视频下载', media_download: '媒体下载', subtitles: '字幕',
  original_images: '来源原图', screenshots: '页面截图', video_frames: '视频画面', site_discovery: '按站点发现',
  native_search: '站内检索', official_data_api: '官方数据 API', explicit_abstract: '可识别的摘要',
  official_domain_query_builder: '官方页面查询入口', automatic_fetch: '自动读取原文', manual_import: '手动导入',
  fulltext_availability: '全文目录查询', legal_status: '法律状态', cursor_paging: '游标分页',
};
const reasons: Record<string, string> = {
  platform_configuration_changed: '配置已在其他窗口更新，请刷新后重试。', platform_check_running: '已有检测正在进行。',
  platform_in_use: '仍有研究任务正在使用此平台。请在对应任务中明确停止，或等待完成后再断开。',
  platform_reconnect_first: '请先恢复连接配置。', platform_check_confirmation_required: '请先确认检测可能消耗平台请求额度。',
  platform_local_configuration_incomplete: '本机配置尚不可用，请按照配置说明检查后刷新。',
  platform_free_quota_confirmation_required: '请确认只使用免费额度。', platform_check_daily_limit: '今天的本机检测次数已用完。',
  authorization_or_permission_denied: '授权无效或权限不足', token_expired: '令牌已过期，请更新授权信息',
  invalid_platform_credentials: '授权信息格式无效。请核对官网发放的字段和有效期。',
  platform_credential_storage_failed: 'Windows 无法加密保存授权信息，请确认本机用户配置可用。',
  platform_credentials_unreadable: '当前 Windows 账户无法读取已保存的授权信息，请重新授权。',
  platform_credentials_require_local_ui: '请在本机网页输入授权信息。',
  invalid_media_session: '无法导入。请选择当前平台的 MediaCrawler 会话 JSON，核对格式和文件大小。',
  mediacrawler_runtime_unavailable: '本机 MediaCrawler 尚未就绪。请检查后台运行环境，然后刷新状态。',
  browser_bridge_unavailable: '请打开 Chrome，并确认 OpenCLI 扩展已连接。',
  browser_tab_unavailable: 'OpenCLI 已连接，但未能打开或接管抖音搜索页。此次未检测到登录状态。',
  browser_results_unavailable: '已打开抖音搜索页，但未加载可读的视频卡片。',
  media_login_window_unavailable: '登录窗口未就绪或已关闭。请重新打开登录窗口，并在检测完成前保留它。',
  media_login_not_finished: '还未读取到登录状态。请先在独立窗口完成登录，再点「完成登录并检测」。',
  media_login_expired: '登录窗口已关闭或超时。请重新打开登录窗口。',
  rate_limited: '平台限流', quota_exhausted: '额度用尽', access_restricted: '访问受限', network_failed: '网络请求失败',
  sample_content_missing: '本次样本没有可读内容', unrecognized_response: '响应格式或平台结构异常',
  credential_reference_unavailable: '凭据引用未就绪或已断开', check_budget_exhausted: '达到检测预算',
  invalid_local_configuration: '现有后台配置无效，请核对配置引用及格式。',
  response_too_large: '响应超出大小限制', check_timeout: '超出检测时间', check_failed: '适配器未能完成检测',
  service_restarted: '本地服务已重启', cancelled_by_user: '用户已取消',
};
const preferred = ['github', 'web', 'bilibili', 'douyin', 'xiaohongshu', 'zhihu', 'wechat', 'youtube', 'x', 'google_patents', 'epo_ops', 'openalex', 'espacenet', 'wipo', 'cnipa'];

function formatTime(value: string | null | undefined) {
  return value ? new Date(value).toLocaleString('zh-CN', {hour12: false}) : '暂无';
}

function budgetUnit(accounting: string) {
  return accounting === 'tool_operations' ? '次工具操作' : '次 HTTP 请求';
}

async function platformRequest<T>(platform: string, path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const response = await researchFetch(`/api/local/api/native/platforms/${platform}/${path}`, {
    cache: 'no-store', signal,
    ...(body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(reasons[result.error] || '平台操作未完成，请检查本地服务及当前配置。');
  return result as T;
}

const control = 'rounded-sm border border-ink/20 px-3 py-2 text-sm hover:bg-ink/5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-rubric disabled:cursor-not-allowed disabled:opacity-50';

export default function NativePlatformSettings({platformId}: {platformId?: string}) {
  const [selected, setSelected] = useState(platformId || 'github');
  const current = useRef(selected);
  const {inventory, error: inventoryError, loading: inventoryLoading, refresh} = useNativePlatformInventory();
  const [detail, setDetail] = useState<ConnectionDetail | null>(null);
  const [filter, setFilter] = useState('');
  const [freeOnly, setFreeOnly] = useState(false);
  const [busy, setBusy] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [check, setCheck] = useState<Check | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);

  function choose(platform: string) {
    if (current.current === platform) return;
    current.current = platform;
    setSelected(platform);
    setDetail(null);
    setCheck(null);
    setFreeOnly(false);
    setError('');
    setNotice('');
    setBusy('');
  }

  useEffect(() => { if (platformId) choose(platformId); }, [platformId]);
  useEffect(() => {
    const controller = new AbortController();
    platformRequest<ConnectionDetail>(selected, 'connection', undefined, controller.signal).then(result => {
      if (controller.signal.aborted) return;
      setDetail(result);
      const latest = result.recent_checks[0];
      if (latest?.version === result.connection.version && latest.state === 'checking') setCheck(latest);
    }).catch((failure: Error) => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [selected, loadAttempt]);

  const checkId = check?.state === 'checking' ? check.id : undefined;
  useEffect(() => {
    if (!checkId) return;
    const controller = new AbortController();
    let timer: number;
    async function poll() {
      try {
        const result = await platformRequest<Check>(selected, `checks/${checkId}`, undefined, controller.signal);
        if (controller.signal.aborted) return;
        setCheck(result);
        if (result.state === 'checking') timer = window.setTimeout(poll, 900);
        else reloadAfterChange();
      } catch (failure) {
        if (controller.signal.aborted) return;
        setError((failure as Error).message);
        setCheck(null);
      }
    }
    timer = window.setTimeout(poll, 450);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [selected, checkId]);

  function reloadAfterChange() {
    setLoadAttempt(value => value + 1);
    window.dispatchEvent(new Event(nativePlatformsChangedEvent));
  }

  async function change<T>(action: string, path: string, body: object, receive: (result: T) => void | Promise<void>) {
    const platform = selected;
    setError('');
    setNotice('');
    setBusy(action);
    try {
      const result = await platformRequest<T>(platform, path, body);
      if (current.current !== platform) return false;
      reloadAfterChange();
      await receive(result);
      return true;
    } catch (failure) {
      if (current.current === platform) {
        setError((failure as Error).message);
        if (action.startsWith('browser-')) setLoadAttempt(value => value + 1);
      }
      return false;
    } finally {
      if (current.current === platform) setBusy('');
    }
  }

  const matching = (inventory?.platforms || []).filter(row =>
    `${row.label} ${row.id} ${row.category}`.toLowerCase().includes(filter.trim().toLowerCase()));
  const ordered = [...preferred.flatMap(id => matching.filter(row => row.id === id)), ...matching.filter(row => !preferred.includes(row.id))];
  const connection = detail?.connection;
  const platform = detail?.platform;
  const actionsDisabled = !!busy || !!checkId;
  const portal = connection?.credential_form_available ? connection.authorization_portal : null;
  const sessionImport = connection?.session_import;

  async function verifySaved(result: ConnectionDetail, notice: string) {
    setDetail(result);
    setCheck(null);
    setNotice(notice + '，正在检测。');
    try {
      const started = await platformRequest<Check>(selected, 'checks', {version: result.connection.version, confirmed: true});
      if (current.current === selected) setCheck(started);
    } finally {
      if (current.current === selected) setNotice(notice + '。');
    }
  }

  function saveAuthorization(fields: Record<string, string>, freeOnlyConfirmed: boolean) {
    if (!connection) return;
    void change<ConnectionDetail>('authorize', 'credentials', {
      version: connection.version, fields, free_only_confirmed: freeOnlyConfirmed,
    }, result => verifySaved(result, '授权信息已保存'));
  }

  async function importSession(file: File) {
    if (!connection) return;
    let session: unknown;
    try {
      if (file.size > 64 * 1024) throw new Error('file too large');
      session = JSON.parse(await file.text());
      if (!session || typeof session !== 'object' || Array.isArray(session)) throw new Error('invalid file');
    } catch {
      if (current.current === selected) setError(reasons.invalid_media_session);
      return;
    }
    if (current.current !== selected) return;
    await change<ConnectionDetail>('import', 'session-import', {version: connection.version, session},
      result => verifySaved(result, '会话文件已导入'));
  }

  async function receiveVerifiedLogin(result: ConnectionDetail) {
    const id = result.platform.id;
    try {
      await verifySaved(result, '登录已验证并保存');
    } catch (failure) {
      if (current.current === id) setError((failure as Error).message);
    }
  }

  async function connectMediaSession(cookies: Record<string, string>) {
    if (!connection || !sessionImport) return false;
    return change<ConnectionDetail>('session-paste', 'session-import', {
      version: connection.version, session: {cookies}, verify_first: true,
    }, receiveVerifiedLogin);
  }

  function openBrowserLogin(browser: LoginBrowser) {
    if (!detail || !sessionImport) return;
    void change<BrowserLogin>('browser-open', 'browser-login/open', {version: detail.connection.version, browser}, browser_login => {
      setDetail({...detail, connection: {...detail.connection, session_import: {...sessionImport, browser_login}}});
    });
  }

  function finishBrowserLogin(id: string) {
    if (!connection) return;
    void change<ConnectionDetail>('browser-finish', 'browser-login/finish', {version: connection.version, id}, receiveVerifiedLogin);
  }

  function cancelBrowserLogin(id: string) {
    if (!detail || !sessionImport) return;
    void change('browser-cancel', 'browser-login/cancel', {version: detail.connection.version, id}, () => {
      setDetail({...detail, connection: {...detail.connection, session_import: {...sessionImport, browser_login: null}}});
    });
  }

  return <div className="grid gap-6 lg:grid-cols-[minmax(12rem,1fr)_minmax(0,2.25fr)]">
    <div className="min-w-0">
      <label htmlFor="native-platform-filter" className="block text-sm font-medium">筛选平台</label>
      <input id="native-platform-filter" type="search" value={filter} onChange={event => setFilter(event.target.value)} className="mb-3 mt-2 w-full rounded-sm border border-ink/20 bg-paper-hi px-3 py-2 text-sm" placeholder="平台或类别" />
      {inventoryError && <p role="alert" className="text-sm">{inventoryError}</p>}
      {!inventory && inventoryLoading && <p role="status" className="text-sm">正在读取平台列表…</p>}
      {inventory && !ordered.length && <p className="text-sm">没有匹配的平台。</p>}
      <ul aria-label="调研平台" className="max-h-44 space-y-1 overflow-auto pr-1 sm:max-h-[21rem] lg:max-h-[33rem]">
        {ordered.map(row => <li key={row.id}><button type="button" aria-current={selected === row.id ? 'true' : undefined} onClick={() => choose(row.id)} className={`w-full rounded-sm border px-3 py-2 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-rubric ${selected === row.id ? 'border-ink/30 bg-ink/5' : 'border-transparent hover:bg-ink/5'}`}>
          <span className="block text-sm font-medium">{row.label}</span>
          <span className="block text-xs text-ink/70">{platformPlanReadiness(row)}</span>
        </button></li>)}
      </ul>
    </div>

    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">{platform?.label || '平台连接'}</h3>
        <button type="button" className={control} onClick={() => {setError(''); refresh(); setLoadAttempt(value => value + 1);}}>刷新状态</button>
      </div>
      {error && <p role="alert" className="rounded-sm border border-rubric/30 px-3 py-2 text-sm text-ink">{error}</p>}
      {notice && <p role="status" className="text-sm">{notice}</p>}
      {!platform && !error && <p role="status" className="text-sm">正在读取平台详情…</p>}
      {platform && connection && detail && <>
        <p className="text-sm text-ink/80">{connection.route_label}</p>
        <dl className="grid grid-cols-2 gap-3 rounded-sm border border-ink/15 p-3 text-sm sm:grid-cols-3">
          <div><dt className="text-xs text-ink/70">{sessionImport ? 'MediaCrawler 环境' : '本机配置'}</dt><dd>{sessionImport ? (sessionImport.runtime_ready ? '可打开登录窗口' : '未就绪') : (configurationText[platform.configuration_state || ''] || '待确认')}</dd></div>
          <div><dt className="text-xs text-ink/70">{selected === 'github' ? 'Discussions 授权' : '账号授权'}</dt><dd>{authorizationText[platform.authorization_state || ''] || '待确认'}</dd></div>
          <div><dt className="text-xs text-ink/70">连接检测</dt><dd>{networkText[platform.network_state || ''] || '待检测'}</dd></div>
        </dl>
        <p className="text-sm leading-relaxed">{platform.content_scope}</p>
        {selected === 'douyin' && platform.access_mode === 'browser_search' && <div className="space-y-2 rounded-sm border border-ink/15 p-3 text-sm">
          <p className="font-semibold">使用抖音网页版自动搜索</p>
          <p>打开装有 OpenCLI 扩展的 Chrome，在抖音登录一次，再点击下方「检测平台能力」。之后在调研方案勾选抖音，Agent 会自动搜索。</p>
          <div className="flex flex-wrap gap-3">
            <a className="underline" href="https://www.douyin.com/" target="_blank" rel="noopener noreferrer">打开抖音</a>
          </div>
          <details>
            <summary className="cursor-pointer">首次连接 Chrome</summary>
            <ol className="mt-2 list-decimal space-y-1 pl-5">
              {platform.state === 'unconfigured' && <li>本机安装 Node.js 后，运行 <code>npm install -g @jackwener/opencli@1.8.6</code>。</li>}
              <li>下载并解压 <a className="underline" href="https://github.com/jackwener/OpenCLI/releases/download/v1.8.6/opencli-extension-v1.0.22.zip" target="_blank" rel="noopener noreferrer">OpenCLI 浏览器扩展</a>。</li>
              <li>在 Chrome 打开 <code>chrome://extensions</code>，启用「开发者模式」，点击「加载已解压的扩展程序」，选择解压后的目录。</li>
              <li>在同一个 Chrome 登录抖音，保持浏览器运行，再回这里检测。</li>
              <li>如果连接了多个浏览器，运行 <code>opencli profile list</code>，用 <code>opencli profile use &lt;配置 ID&gt;</code> 选择已登录抖音的 Chrome。</li>
            </ol>
          </details>
        </div>}
        {portal && selected === 'douyin' && platform.access_mode === 'browser_search' ? <details>
          <summary className="cursor-pointer text-sm">已有开放平台授权</summary>
          <PlatformAuthorization key={selected} platform={selected} portal={portal} freeOnly={connection.free_confirmation_required}
            disabled={actionsDisabled} verified={false} initiallyOpen={false} onSave={saveAuthorization}/>
        </details> : portal ? <PlatformAuthorization key={selected} platform={selected} portal={portal}
          freeOnly={connection.free_confirmation_required} disabled={actionsDisabled} verified={platform.authorization_state === 'authorized'}
          initiallyOpen={platformId === selected} onSave={saveAuthorization}/> : sessionImport ?
          <PlatformSessionImport key={selected} platform={selected} label={platform.label} setup={sessionImport}
            configured={platform.configuration_state === 'ready'} disabled={actionsDisabled} busy={busy} onImport={file => void importSession(file)}
            error={error} notice={notice} onSession={connectMediaSession} onOpen={openBrowserLogin} onFinish={finishBrowserLogin} onCancel={cancelBrowserLogin}/> :
          <p className="text-sm leading-relaxed text-ink/75">{connection.setup}</p>}
        {platform.configuration_reason && reasons[platform.configuration_reason] && <p className="text-sm">{reasons[platform.configuration_reason]}</p>}
        {!portal && (!sessionImport || !sessionImport.runtime_ready) && connection.reference_name && <p className="break-words text-xs text-ink/75">后台配置引用 <code>{connection.reference_name}</code></p>}
        {platform.access_mode === 'site_discovery' && !platform.manual_import_implemented && <p className="text-sm leading-relaxed text-ink/75">
          {platform.explicit_domains_required ? '在调研方案填写该机构的官网域名，并勾选此来源。' : '在调研方案勾选此来源，Agent 会按限定站点查找公开页面。'}
          搜索与正文读取取决于当前模型入口和站点响应。
        </p>}
        {connection.configurable && <div className="space-y-2 rounded-sm border border-ink/15 p-3">
          {!portal && connection.free_confirmation_required && connection.enabled !== true && <label className="flex items-start gap-2 text-sm"><input className="mt-1" type="checkbox" checked={freeOnly} onChange={event => setFreeOnly(event.target.checked)} />我已确认该项目使用免费配额，且不会自动计费。</label>}
          <div className="flex flex-wrap gap-2">
            {!portal && !sessionImport && connection.enabled !== true && <button type="button" className={control} disabled={actionsDisabled || (connection.free_confirmation_required && !freeOnly)} onClick={() => void change<ConnectionDetail>('save', 'connection', {
              version: connection.version, free_only_confirmed: freeOnly,
            }, result => {setDetail(result); setCheck(null); setNotice('平台配置已保存，等待检测。');})}>保存连接配置</button>}
            {!portal && connection.login_available && connection.enabled === true && <button type="button" className={control} disabled={actionsDisabled} onClick={() => void change<Login>('login', 'login', {version: connection.version}, login => setDetail({...detail, login}))}>查看官方授权步骤</button>}
            {connection.enabled !== false && !(selected === 'douyin' && platform.access_mode === 'browser_search') && (!sessionImport || connection.enabled === true || platform.configuration_state === 'ready') && <button type="button" className={control} disabled={actionsDisabled} onClick={() => void change<ConnectionDetail>('disconnect', 'disconnect', {version: connection.version}, result => {setDetail(result); setCheck(null); setNotice('已断开该路线的后续调研访问。');})}>{selected === 'douyin' ? '断开开放平台授权' : '断开本项目连接'}</button>}
          </div>
          {!portal && detail.login?.state === 'waiting_user' && <div className="text-sm leading-relaxed">
            <p>请在官方页面完成登录或准备授权，再按上方说明配置后台引用。返回后点击检测。</p>
            <a target="_blank" rel="noreferrer noopener" href={detail.login.official_url} className="font-medium underline underline-offset-4">在新窗口打开官方页面</a>
            <p className="text-xs text-ink/70">等待至 {formatTime(detail.login.expires_at)}</p>
          </div>}
          {!portal && detail.login?.state === 'verified' && <p className="text-sm">本次授权检测已通过。</p>}
          {!portal && detail.login?.state === 'expired' && <p className="text-sm">本次授权引导已超时，请重新打开步骤。</p>}
        </div>}

        <div className="space-y-2 rounded-sm border border-ink/15 p-3">
          <h4 className="text-sm font-semibold">能力检测</h4>
          {detail.probe ? <>
            <p className="text-xs leading-relaxed text-ink/80">样本 {detail.probe.sample}，最多 {detail.probe.max_operations} {budgetUnit(detail.probe.accounting)}。检测会访问平台，可能占用免费请求额度。</p>
            {platform.configuration_state !== 'ready' && <p className="text-xs text-ink/80">
              {sessionImport?.runtime_ready ? '先完成上方登录，再检测搜索。' : '先按上方说明准备运行环境或授权，再进行检测。'}
            </p>}
            <p className="text-xs text-ink/70">最近检测 {formatTime(platform.checked_at)}{platform.check_state === 'stale' ? '（已过期）' : ''}。检测只覆盖本次样本。</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" className={control} disabled={actionsDisabled || platform.configuration_state !== 'ready'} onClick={() => void change<Check>('check', 'checks', {version: connection.version, confirmed: true}, setCheck)}>{sessionImport ? '检测登录与搜索' : '检测平台能力'}</button>
              {checkId && <button type="button" className={control} disabled={!!busy} onClick={() => void change<Check>('cancel', `checks/${checkId}/cancel`, {}, setCheck)}>取消检测</button>}
            </div>
            {check && <p role="status" className="text-xs">{checkText[check.state]}，已用 {check.budget.used}/{check.budget.limit} {budgetUnit(check.budget.accounting)}{check.reason && reasons[check.reason] ? `，${reasons[check.reason]}` : ''}</p>}
          </> : <p className="text-xs text-ink/75">此路线尚无独立样本检测。下方列出接入范围。</p>}
          <ul className="grid gap-1 text-sm sm:grid-cols-2">
            {Object.entries(platform.capability_states || {}).map(([key, item]) => <li key={key} className="rounded-sm bg-ink/5 px-2 py-1">
              {labels[key] || key} · {capabilityText[item.state] || '待验证'}{item.reason && reasons[item.reason] && <span className="block text-xs text-ink/70">{reasons[item.reason]}</span>}
            </li>)}
          </ul>
          {!!detail.recent_checks.length && <details className="text-xs text-ink/75">
            <summary className="cursor-pointer py-1">最近检测记录</summary>
            <ul className="space-y-1 pl-3">{detail.recent_checks.map(result => <li key={result.id}>{formatTime(result.finished_at || result.started_at)} · {checkText[result.state]} · {result.budget.used}/{result.budget.limit} {budgetUnit(result.budget.accounting)} · {result.adapter_version}</li>)}</ul>
          </details>}
        </div>
      </>}
    </div>
  </div>;
}
