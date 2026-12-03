'use client';

import {useEffect, useState} from 'react';
import {researchFetch, researchHostApp} from '@/lib/research/hostApp';

const endpoint = '/api/local/api/native/platforms/douyin/browser-connection';
const button = 'rounded-sm border border-ink/20 px-3 py-2 hover:bg-ink/5 disabled:opacity-50';
const extension = 'https://github.com/jackwener/OpenCLI/releases/download/v1.8.6/opencli-extension-v1.0.22.zip';
const errors: Record<string, string> = {
  unconfigured: '请先安装 Node.js 和下方指定版本的 OpenCLI。',
  douyin_browser_unavailable: '找不到 Chrome，或浏览器未能启动。请安装 Chrome 后再试。',
  douyin_daemon_version: '运行中的 OpenCLI 服务版本不兼容。请将服务切换到 1.8.6 后再试。',
  douyin_binding_unavailable: '保存绑定失败，请检查本地配置目录的写入权限。',
  douyin_pairing_unavailable: '没有确认到专用窗口。请保持专用窗口打开，并确认其中的 OpenCLI 扩展已启用。',
  browser_bridge_unavailable: '专用窗口的 OpenCLI 扩展未连接。请启用扩展后再试。',
  browser_tab_unavailable: '未能打开抖音搜索页，请重试检测。',
  login_required: '请在专用窗口扫码登录，再点「检测搜索并绑定」。',
  blocked: '抖音限制了本次访问。请在专用窗口按抖音页面上的提示操作。',
  browser_results_unavailable: '抖音搜索页面暂未返回可读的视频卡片，请稍后重试检测。',
  network_error: '本次站内搜索超时，请检查专用窗口能否打开抖音。',
};

type Connection = {state: string; auto_start: boolean; verified_at: string | null; browser_available: boolean; opencli_available: boolean};

async function request<T>(action = '', body?: object, signal?: AbortSignal): Promise<T> {
  const response = await researchFetch(endpoint + action, {
    cache: 'no-store', signal, ...(body && {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(errors[result.error] || '操作未完成，请检查本机服务后重试。');
  return result;
}

export function warmDouyinBrowser() {
  return request('/warmup', {}).catch(() => undefined);
}

export default function DouyinBrowserConnection({disabled, onVerified}: {disabled: boolean; onVerified: () => void}) {
  const hosted = !!researchHostApp();
  const [status, setStatus] = useState<Connection>();
  const [auto, setAuto] = useState(true);
  const [busy, setBusy] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    function refresh() {
      request<Connection>('', undefined, controller.signal).then(result => {
        if (controller.signal.aborted) return;
        setStatus(result);
        if (result.verified_at) setAuto(result.auto_start);
      }).catch((failure: Error) => {if (!controller.signal.aborted) setError(failure.message);});
    }
    refresh();
    window.addEventListener('focus', refresh);
    return () => {controller.abort(); window.removeEventListener('focus', refresh);};
  }, []);

  async function run(action: string, autoStart = auto) {
    setBusy(action);
    setError('');
    setNotice('');
    try {
      if (action === '/open') {
        await request(action, {});
        setNotice('已打开专用窗口。请在抖音完成扫码，再回这里检测。');
        return;
      }
      const result = await request<Connection>(action, {auto_start: autoStart});
      setStatus(result);
      setAuto(result.auto_start);
      setNotice(action === '/pair' ? '绑定成功，已从抖音站内取得视频卡片。' : '已保存自动连接设置。');
      if (action === '/pair') onVerified();
      else if (autoStart) void warmDouyinBrowser();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy('');
    }
  }

  const verified = !!status?.verified_at;
  const blocked = disabled || !!busy;
  const dependenciesReady = status?.browser_available && status.opencli_available;
  return <section className="space-y-2 rounded-sm border border-ink/15 p-3 text-sm" aria-label="抖音站内浏览器连接">
    <h4 className="font-semibold">抖音站内浏览器连接</h4>
    <p>用专用 Chrome 窗口扫码一次。之后调研选中抖音时，Agent 会恢复这个窗口的连接并搜索。</p>
    {status && <p className="text-ink/75">扩展 {status.state === 'connected' ? '已连接' : status.state === 'unpaired' ? '待绑定' : status.state === 'disconnected' ? '待重连' : '连接异常'}
      {' · '}站内搜索{verified ? `上次通过 ${new Date(status.verified_at!).toLocaleString('zh-CN')}` : '待验证'}</p>}
    {hosted ? <a className="inline-block underline" href="http://127.0.0.1:3100/native/projects?authorize=douyin" target="_blank" rel="noopener noreferrer">在本机网页绑定或重新登录</a> : <>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={button} disabled={blocked || !dependenciesReady} onClick={() => void run('/open')}>{verified ? '打开专用窗口／重新登录' : '打开专用窗口登录'}</button>
        <button type="button" className={button} disabled={blocked || !dependenciesReady} onClick={() => void run('/pair')}>{busy === '/pair' ? '正在检测站内搜索…' : verified ? '重新检测搜索' : '检测搜索并绑定'}</button>
      </div>
      <label className="flex items-center gap-2"><input type="checkbox" checked={auto} disabled={blocked} onChange={event => {
        if (verified) void run('/preference', event.target.checked);
        else setAuto(event.target.checked);
      }}/>打开 Agent Researcher 时自动连接抖音</label>
    </>}
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert" className="text-rubric">{error}</p>}
    <details open={status && !dependenciesReady ? true : undefined}>
      <summary className="cursor-pointer">首次安装和连接失败时</summary>
      <ol className="mt-2 list-decimal space-y-1 pl-5">
        <li>安装 Chrome 和 Node.js。在终端运行 <code>npm install -g @jackwener/opencli@1.8.6</code>，装好后刷新此页。</li>
        <li>用上面的按钮打开专用窗口。若扩展尚未安装，下载并解压 <a className="underline" href={extension} target="_blank" rel="noopener noreferrer">OpenCLI 扩展 1.0.22</a>，在专用窗口的 <code>chrome://extensions</code> 开启「开发者模式」，点击「加载已解压的扩展程序」。</li>
        <li>在该窗口完成抖音扫码，回此页点「检测搜索并绑定」。登录到期时，在同一窗口重新扫码。</li>
      </ol>
    </details>
  </section>;
}
