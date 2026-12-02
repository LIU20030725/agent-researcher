'use client';

import type {FormEvent} from 'react';
import {researchHostApp} from '@/lib/research/hostApp';

export type SessionImport = {runtime_ready: boolean; available: boolean};

export default function PlatformSessionImport({platform, label, setup, configured, disabled, onImport}: {
  platform: string; label: string; setup: SessionImport; configured: boolean; disabled: boolean; onImport(file: File): void;
}) {
  const link = 'font-medium text-rubric underline underline-offset-4';
  const ready = setup.available && setup.runtime_ready;
  const hosted = !!researchHostApp();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled || !ready) return;
    const form = event.currentTarget;
    const file = new FormData(form).get('session');
    if (file instanceof File) onImport(file);
    form.reset();
  }

  return <section aria-label="MediaCrawler 授权" className="space-y-3 rounded-sm border border-ink/20 px-3 py-3 text-sm">
    <h4 className="font-semibold">MediaCrawler 授权</h4>
    {!configured && <div className="space-y-2 leading-relaxed">
      <p className="font-medium">首次使用：目前无法在这里登录 {label}</p>
      <p>官网扫码后，登录状态保存在浏览器里。MediaCrawler 默认也只保存浏览器资料，插件所需的 JSON 需要由支持导出的接入环境另行提供。</p>
      <p>如果手上没有文件，点底部「完成」关闭设置。继续调研时，取消勾选 {label}，改选已就绪的平台。</p>
    </div>}
    {!ready && <p role="status">{setup.available ? '本机 MediaCrawler 运行环境尚未就绪，暂时无法导入。' : '当前环境暂时无法保存会话文件。'}</p>}
    {ready && <details className="border-t border-ink/15 pt-3">
      <summary className="cursor-pointer font-medium">{configured ? '更换' : '已有'} {label} 会话 JSON</summary>
      <p className="my-2 text-xs leading-relaxed text-ink/75">使用你的接入环境提供的 {label} 专用会话文件。文件包含账号登录信息，请在本机导入。</p>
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
