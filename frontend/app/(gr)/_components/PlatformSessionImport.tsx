'use client';

import type {FormEvent} from 'react';
import {researchHostApp} from '@/lib/research/hostApp';

export type SessionImport = {runtime_ready: boolean; available: boolean; official_url: string};

export default function PlatformSessionImport({platform, label, setup, disabled, onImport}: {
  platform: string; label: string; setup: SessionImport; disabled: boolean; onImport(file: File): void;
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
    {!ready && <p role="status">{setup.available ? '本机 MediaCrawler 尚未就绪。请检查后台运行环境，然后刷新状态。' : '此环境暂不支持保存会话。可由后台提供专用会话文件。'}</p>}
    {ready && hosted ? <>
      <p>请在本机网页导入 {label} 专用会话文件。</p>
      <a className={link} href={`http://127.0.0.1:3100/native/projects?authorize=${platform}`} target="_blank" rel="noreferrer noopener">在本机网页配置</a>
    </> : ready && <>
      <p>选择已有的 {label} 专用会话 JSON，即可导入并检测登录状态。</p>
      <form aria-label="导入平台会话" method="post" action="#" onSubmit={submit}>
        <fieldset disabled={disabled} className="space-y-3">
          <label className="block text-xs font-medium">会话文件（JSON，最多 64 KB）
            <input type="file" name="session" accept=".json,application/json" required className="mt-1 block w-full min-w-0 text-sm"/>
          </label>
          <button type="submit" className="gr-btn disabled:opacity-50">导入并检测</button>
        </fieldset>
      </form>
    </>}
    <details className="text-xs text-ink/75">
      <summary className="cursor-pointer">还没有会话文件</summary>
      <p className="mt-2">请从已完成 {label} 登录的 MediaCrawler 接入环境取得专用会话 JSON。此设置页目前支持文件导入，官网扫码后的会话交接尚未接入。</p>
      <a className={link} href={setup.official_url} target="_blank" rel="noreferrer noopener">打开 {label} 官网 ↗</a>
    </details>
  </section>;
}
