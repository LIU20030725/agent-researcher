'use client';

import {useState, type FormEvent} from 'react';
import {researchHostApp} from '@/lib/research/hostApp';

export type BrowserLogin = {id: string; expires_at: string};
export type LoginBrowser = 'chrome' | 'msedge';
export type SessionImport = {runtime_ready: boolean; available: boolean; browser_login?: BrowserLogin | null};

const browserSessions: Record<string, {host: string; cookies: string[]}> = {
  bilibili: {host: 'www.bilibili.com', cookies: ['SESSDATA']},
  xiaohongshu: {host: 'www.xiaohongshu.com', cookies: ['web_session', 'a1']},
  zhihu: {host: 'www.zhihu.com', cookies: ['z_c0', 'd_c0']},
};

export default function PlatformSessionImport({platform, label, setup, configured, disabled, busy, error, notice, onImport, onSession, onOpen, onFinish, onCancel}: {
  platform: string; label: string; setup: SessionImport; configured: boolean; disabled: boolean; onImport(file: File): void;
  onSession(values: Record<string, string>): Promise<boolean>;
  error?: string; notice?: string;
  busy: string; onOpen(browser: LoginBrowser): void; onFinish(id: string): void; onCancel(id: string): void;
}) {
  const link = 'font-medium text-rubric underline underline-offset-4';
  const ready = setup.available && setup.runtime_ready;
  const hosted = !!researchHostApp();
  const login = setup.browser_login;
  const bilibili = platform === 'bilibili';
  const session = browserSessions[platform];
  const [browser, setBrowser] = useState<LoginBrowser>(bilibili ? 'msedge' : 'chrome');

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled || !ready) return;
    const form = event.currentTarget;
    const file = new FormData(form).get('session');
    if (file instanceof File) onImport(file);
    form.reset();
  }

  async function submitSession(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled || !ready || !session) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const cookies = Object.fromEntries(session.cookies.map(name => [name, String(data.get(name) || '').trim()]));
    if (Object.values(cookies).every(Boolean) && await onSession(cookies)) form.reset();
  }

  const independentLogin = <div className="space-y-2">
      <p className="leading-relaxed">在独立窗口点击官网的「登录」。登录后保持窗口打开，回到这里点「完成登录并检测」。验证通过后自动加密保存。</p>
      {login ? <div className="flex flex-wrap gap-2">
        <button type="button" className="gr-btn disabled:opacity-50" disabled={disabled} onClick={() => onFinish(login.id)}>{busy === 'browser-finish' ? '正在验证登录…' : '完成登录并检测'}</button>
        <button type="button" className="px-2 underline disabled:opacity-50" disabled={disabled} onClick={() => onCancel(login.id)}>取消登录</button>
      </div> : <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1">
          登录浏览器
          <select className="rounded-sm border border-ink/20 bg-paper-hi px-2 py-1" value={browser} disabled={disabled}
            onChange={event => setBrowser(event.target.value === 'msedge' ? 'msedge' : 'chrome')}>
            <option value="msedge">Microsoft Edge</option>
            <option value="chrome">Google Chrome</option>
          </select>
        </label>
        <button type="button" className="gr-btn disabled:opacity-50" disabled={disabled} onClick={() => onOpen(browser)}>{busy === 'browser-open' ? '正在打开…' : configured ? `重新登录 ${label}` : `登录 ${label}`}</button>
      </div>}
    </div>;

  return <section aria-label="MediaCrawler 授权" className="space-y-3 rounded-sm border border-ink/20 px-3 py-3 text-sm">
    <h4 className="font-semibold">MediaCrawler 授权</h4>
    {!ready && <p role="status">{setup.available ? '本机 MediaCrawler 运行环境尚未就绪。' : '当前环境暂时无法保存登录会话。'}</p>}
    {ready && (hosted ? <a className={link} href={`http://127.0.0.1:3100/native/projects?authorize=${platform}`} target="_blank" rel="noreferrer noopener">在本机网页连接 {label}</a> : <>
      {session && <details open={bilibili && !configured ? true : undefined} className="space-y-2">
        <summary className="cursor-pointer font-medium">使用常用浏览器登录</summary>
        <ol className="list-decimal space-y-1 pl-5 leading-relaxed">
          <li>在常用 Chrome 或 Edge 打开 <a className={link} href={`https://${session.host}/`} target="_blank" rel="noreferrer noopener">{label}官网</a>，确认已经登录。</li>
          <li>在官网页面按 F12。点开发者工具顶部的「+」或「»」，选「应用程序（Application）」。打开左侧「存储 → Cookie → https://{session.host}」。</li>
          <li>在 Cookie 表格的「名称」列找到 <code>{session.cookies.join('、')}</code>，双击对应行的「值（Value）」单元格，复制到同名输入框。不同平台的值分别填写。</li>
          <li>点「检测并连接」。成功后可关闭开发者工具。以后用同一 Windows 账号打开本项目会自动读取已保存的会话。</li>
        </ol>
        <form aria-label="连接常用浏览器会话" method="post" action="#" onSubmit={submitSession}>
          <fieldset disabled={disabled} className="space-y-2">
            {session.cookies.map(name => <label key={name} className="block text-xs font-medium">{name} 值
              <input type="password" name={name} autoComplete="off" spellCheck={false} required
                className="mt-1 block w-full min-w-0 rounded-sm border border-ink/20 bg-paper-hi px-2 py-2 text-sm"/>
            </label>)}
            <button type="submit" className="gr-btn disabled:opacity-50">{busy === 'session-paste' ? '正在检测…' : '检测并连接'}</button>
          </fieldset>
          <div aria-live="polite" className="mt-2 text-xs leading-relaxed">
            {busy === 'session-paste' && <p role="status">正在验证 {label} 登录状态，请稍候。验证成功后才会清空输入。</p>}
            {error && <p role="alert" className="text-rubric">{error}</p>}
            {notice && <p role="status">{notice}</p>}
          </div>
        </form>
      </details>}
      {bilibili ? <details open={login ? true : undefined} className="space-y-2 border-t border-ink/15 pt-3">
        <summary className="cursor-pointer font-medium">使用独立登录窗口</summary>
        {independentLogin}
      </details> : independentLogin}
    </>)}
    {ready && <p className="text-xs leading-relaxed text-ink/75">会话在本机加密保存。平台撤销授权或会话到期后，可在这里重新连接。</p>}
    {ready && <details className="border-t border-ink/15 pt-3">
      <summary className="cursor-pointer font-medium">{configured ? '更换' : '已有'} {label} 会话 JSON</summary>
      <p className="my-2 text-xs leading-relaxed text-ink/75">选择已有的 {label} 专用会话文件。文件包含登录信息，请在本机导入。</p>
      {hosted ? <a className={link} href={`http://127.0.0.1:3100/native/projects?authorize=${platform}`} target="_blank" rel="noreferrer noopener">在本机网页导入</a> :
        <form aria-label="导入平台会话" method="post" action="#" onSubmit={submit}>
          <fieldset disabled={disabled} className="space-y-3">
            <label className="block text-xs font-medium">会话文件（JSON，最多 64 KB）
              <input type="file" name="session" accept=".json,application/json" required className="mt-1 block w-full min-w-0 text-sm"/>
            </label>
            <button type="submit" className="gr-btn disabled:opacity-50">导入并检测</button>
          </fieldset>
        </form>}
    </details>}
  </section>;
}
