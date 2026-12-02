'use client';

import type {FormEvent} from 'react';
import {researchHostApp} from '@/lib/research/hostApp';

type Field = {id: string; label: string; masked?: boolean; placeholder?: string};
const forms: Record<string, {instructions: string; fields: Field[]}> = {
  github: {
    instructions: '登录 GitHub 后进入个人访问令牌页面，创建可读取目标仓库 Discussions 的令牌。回到这里粘贴令牌。',
    fields: [{id: 'token', label: '个人访问令牌（PAT）', masked: true}],
  },
  epo_ops: {
    instructions: '登录 EPO 开发者门户，注册免费 OPS 应用，再复制应用的 Consumer Key 和 Consumer Secret。',
    fields: [{id: 'consumer_key', label: 'Consumer Key', masked: true}, {id: 'consumer_secret', label: 'Consumer Secret', masked: true}],
  },
  douyin: {
    instructions: '登录抖音开放平台，确认应用获准使用视频垂搜权限 aweme.dy.video_search。填写已获批应用的 client token、设备标识和令牌到期时间。',
    fields: [
      {id: 'app_id', label: '应用 ID'},
      {id: 'token', label: 'Client Token', masked: true},
      {id: 'device_id', label: '平台分配的设备 ID'},
      {id: 'expires_at', label: 'Token 到期时间（含时区）', placeholder: '2026-12-03T12:00:00+08:00'},
    ],
  },
};

export default function PlatformAuthorization({platform, portal, freeOnly, disabled, verified, initiallyOpen, onSave}: {
  platform: string; portal: string; freeOnly: boolean; disabled: boolean; verified: boolean; initiallyOpen: boolean;
  onSave(fields: Record<string, string>, freeOnly: boolean): void;
}) {
  const form = forms[platform];
  if (!form) return null;
  const title = verified ? '更新授权' : '登录并授权';
  const link = 'font-medium text-rubric underline underline-offset-4';
  if (researchHostApp()) {
    return <a className={link} href={`http://127.0.0.1:3100/native/projects?authorize=${platform}`} target="_blank" rel="noreferrer noopener">在本机浏览器{title}</a>;
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled) return;
    const element = event.currentTarget;
    const values = new FormData(element);
    const fields = Object.fromEntries(form.fields.map(field => [field.id, String(values.get(field.id) || '')]));
    const confirmed = values.has('free_only');
    element.reset();
    onSave(fields, confirmed);
  }

  return <details open={initiallyOpen || undefined} className="rounded-sm border border-ink/20">
    <summary className="cursor-pointer px-3 py-2.5 font-medium text-rubric">{title}</summary>
    <div className="space-y-3 border-t border-ink/15 px-3 py-3 text-sm">
      <p>{form.instructions}</p>
      <a className={link} href={portal} target="_blank" rel="noreferrer noopener">打开官方登录或授权页面 ↗</a>
      <form aria-label="平台授权" autoComplete="off" action="#" method="post" onSubmit={submit}>
        <fieldset disabled={disabled} className="space-y-3">
          {form.fields.map(field => <label key={field.id} className="block">
            {field.label}
            <input name={field.id} type={field.masked ? 'password' : 'text'} autoComplete={field.masked ? 'new-password' : 'off'}
              maxLength={1024} required placeholder={field.placeholder} className="mt-1 block w-full rounded-sm border border-ink/25 bg-paper-hi px-2.5 py-2" />
          </label>)}
          {freeOnly && <label className="flex items-start gap-2"><input type="checkbox" name="free_only" required className="mt-1" />已确认应用使用免费额度，且不会自动计费。</label>}
          <p className="text-xs text-ink/70">凭据由 Windows 为当前账号加密保存。验证会访问平台的官方接口。</p>
          <button type="submit" className="gr-btn disabled:opacity-50">保存并验证授权</button>
        </fieldset>
      </form>
    </div>
  </details>;
}
