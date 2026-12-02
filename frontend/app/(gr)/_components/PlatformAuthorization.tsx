'use client';

import type {FormEvent} from 'react';
import {researchHostApp} from '@/lib/research/hostApp';

type Field = {id: string; label: string; masked?: boolean; placeholder?: string};
const forms: Record<string, {instructions: string[]; fields: Field[]}> = {
  github: {
    instructions: ['公开仓库、Issue 和 Release 可以匿名读取。此表单用于启用 Discussions。',
      '登录 GitHub，打开个人访问令牌页面，创建令牌并确认它有权读取目标仓库的 Discussions。',
      '复制生成的令牌，回到这里保存并验证授权。'],
    fields: [{id: 'token', label: '个人访问令牌（PAT）', masked: true}],
  },
  epo_ops: {
    instructions: ['登录 EPO 开发者门户，在 Open Patent Services（OPS）创建应用。',
      '从应用详情复制 Consumer Key 和 Consumer Secret，并确认使用免费额度。',
      '回到这里填入两个值，点击保存并验证授权。'],
    fields: [{id: 'consumer_key', label: 'Consumer Key', masked: true}, {id: 'consumer_secret', label: 'Consumer Secret', masked: true}],
  },
  douyin: {
    instructions: ['登录抖音开放平台，进入应用详情并申请视频垂搜权限 aweme.dy.video_search。',
      '权限获批后按开放平台文档获取 Client Token，准备应用 ID、平台分配的设备 ID 和带时区的到期时间。',
      '回到这里填写四项并确认免费额度。检测通过后，到期前可继续使用。'],
    fields: [
      {id: 'app_id', label: '应用 ID'},
      {id: 'token', label: 'Client Token', masked: true},
      {id: 'device_id', label: '平台分配的设备 ID'},
      {id: 'expires_at', label: 'Token 到期时间（含时区）', placeholder: '2026-12-03T12:00:00+08:00'},
    ],
  },
  x: {
    instructions: ['在常用的 Chrome 或 Edge 登录 X，保持 x.com 页面打开。',
      '按 F12，点开发者工具顶部「+」或「»」，选「应用程序（Application）」，在左侧打开「存储 → Cookie → https://x.com」。',
      '在「名称」列分别找到 auth_token 和 ct0，将两行的「值（Value）」填到下方同名输入框，点击保存并验证授权。'],
    fields: [{id: 'auth_token', label: 'auth_token 值', masked: true}, {id: 'ct0', label: 'ct0 值', masked: true}],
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
      <ol className="list-decimal space-y-1 pl-5 leading-relaxed">
        {form.instructions.map(instruction => <li key={instruction}>{instruction}</li>)}
      </ol>
      <a className={link} href={portal} target="_blank" rel="noreferrer noopener">打开官方登录或授权页面 ↗</a>
      <form aria-label="平台授权" autoComplete="off" action="#" method="post" onSubmit={submit}>
        <fieldset disabled={disabled} className="space-y-3">
          {form.fields.map(field => <label key={field.id} className="block">
            {field.label}
            <input name={field.id} type={field.masked ? 'password' : 'text'} autoComplete={field.masked ? 'new-password' : 'off'}
              maxLength={1024} required placeholder={field.placeholder} className="mt-1 block w-full rounded-sm border border-ink/25 bg-paper-hi px-2.5 py-2" />
          </label>)}
          {freeOnly && <label className="flex items-start gap-2"><input type="checkbox" name="free_only" required className="mt-1" />已确认应用使用免费额度，且不会自动计费。</label>}
          <p className="text-xs text-ink/70">授权由 Windows 为当前账号加密保存。同一账号重开本项目时会读取保存的授权，凭据到期或被撤销后可在这里更新。</p>
          <button type="submit" className="gr-btn disabled:opacity-50">保存并验证授权</button>
        </fieldset>
      </form>
    </div>
  </details>;
}
