'use client';
import {useEffect, useState} from 'react';
import {api} from '@/lib/research/local';

export default function NativeModelSettings() {
  const [refresh, setRefresh] = useState(0), [checking, setChecking] = useState(true);
  const [codex, setCodex] = useState<{authenticated?:boolean;auth_mode?:string;models?:unknown[]} | null>(null);
  const [modelApi, setModelApi] = useState<{model?:string;credential_present?:boolean} | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  useEffect(() => {
    let disposed = false;
    setChecking(true); setErrors([]);
    Promise.allSettled([api('/api/codex/status'), api('/api/native/api-status')]).then(([connection, configured]) => {
      if (disposed) return;
      setCodex(connection.status === 'fulfilled' ? connection.value : null);
      setModelApi(configured.status === 'fulfilled' ? configured.value : null);
      setErrors([...(connection.status === 'rejected' ? ['Codex 状态读取失败。'] : []), ...(configured.status === 'rejected' ? ['API 配置状态读取失败。'] : [])]);
      setChecking(false);
    });
    return () => {disposed = true;};
  }, [refresh]);
  return <section>
    <div className="flex items-center justify-between gap-4"><h3 className="font-display text-xl">模型连接</h3><button type="button" disabled={checking} className="gr-btn-line disabled:opacity-40" onClick={() => setRefresh(value => value + 1)}>{checking ? '正在检查…' : '刷新状态'}</button></div>
    <p className="mt-4 text-sm text-ink/60">在研究方案中选择模型并确认开始。</p>
    {errors.map(error => <p key={error} role="alert" className="mt-3 text-sm text-rubric">{error}</p>)}
    <div className="mt-5 space-y-5" aria-live="polite">
      <section><h4 className="text-sm font-medium">Codex</h4><p className="mt-2 text-sm text-ink/65">{checking ? '正在读取授权状态…' : !codex ? '状态未读取' : codex.authenticated === true && codex.auth_mode === 'chatgpt' ? '已连接本机 ChatGPT 授权' : '尚未连接 ChatGPT 授权'}</p>{!checking && codex && !(codex.authenticated === true && codex.auth_mode === 'chatgpt') && <p className="mt-2 text-xs text-ink/55">在本机运行 <code>codex login</code>，选择 ChatGPT 登录后刷新状态。</p>}</section>
      <section><h4 className="text-sm font-medium">模型 API</h4><p className="mt-2 text-sm text-ink/65">{checking ? '正在读取本机配置…' : !modelApi ? '状态未读取' : modelApi.model && modelApi.credential_present ? '已配置：' + modelApi.model : '尚未配置可用的模型和凭据'}</p>{!checking && modelApi?.model && modelApi.credential_present && <p className="mt-2 text-xs text-ink/55">尚未验证连通；使用时产生模型 token 费用。</p>}
        <details className="mt-3 text-xs text-ink/55"><summary className="cursor-pointer">API 配置位置</summary><p className="mt-3 break-words leading-relaxed">后端读取 <code>RESEARCH_MODEL_CONFIG</code> 指定的 JSON；未指定时读取项目内 <code>work/model-config.local.json</code>。</p><p className="mt-2 leading-relaxed">配置包含 base_url、model、max_output_tokens 和 api_key_env。凭据在后端本机配置，本页不收集或显示密钥。</p></details>
      </section>
    </div>
  </section>;
}
