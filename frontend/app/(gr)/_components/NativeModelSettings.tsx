'use client';
import {useEffect, useState} from 'react';
import {api} from '@/lib/research/local';
import {CodexStatus, codexStatusText} from '@/lib/research/codex';

export default function NativeModelSettings() {
  const [refresh, setRefresh] = useState(0), [checking, setChecking] = useState(true);
  const [codex, setCodex] = useState<CodexStatus | null>(null);
  const [modelApi, setModelApi] = useState<{model?:string;credential_present?:boolean} | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [provider, setProvider] = useState<'codex' | 'api'>('codex');
  const [selectionError, setSelectionError] = useState('');
  useEffect(() => {
    const sync = () => {try {setProvider(localStorage.getItem('native-entry-provider') === 'api' ? 'api' : 'codex');} catch {}};
    sync();
    window.addEventListener('native-entry-change', sync);
    return () => window.removeEventListener('native-entry-change', sync);
  }, []);
  function chooseProvider(value: 'codex' | 'api') {
    setSelectionError('');
    if (value === provider) return;
    const event = new CustomEvent('native-entry-select', {detail: value, cancelable: true});
    if (!window.dispatchEvent(event)) {setSelectionError('当前方案正在处理或已确认，暂不能切换连接方式。'); return;}
    try {localStorage.setItem('native-entry-provider', value);} catch {setSelectionError('无法保存连接方式，请检查浏览器存储设置。'); return;}
    setProvider(value);
    window.dispatchEvent(new Event('native-entry-change'));
  }
  function connectionSwitch(value: 'codex' | 'api', label: string) {
    const selected = provider === value;
    return <button type="button" role="switch" aria-checked={selected} aria-label={'使用' + label + '连接'} onClick={() => chooseProvider(selected ? (value === 'codex' ? 'api' : 'codex') : value)} className="flex min-h-11 shrink-0 items-center gap-3 rounded-sm px-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-rubric">
      <span className="text-xs text-ink/60">{selected ? '已启用' : '未启用'}</span>
      <span aria-hidden="true" className={'relative inline-flex h-6 w-11 items-center rounded-full border transition-colors ' + (selected ? 'border-ink bg-ink' : 'border-ink/30 bg-ink/10')}><span className={'absolute h-4 w-4 rounded-full bg-paper-hi shadow-sm transition-transform ' + (selected ? 'translate-x-6' : 'translate-x-1')}/></span>
    </button>;
  }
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
    <p className="mt-4 text-sm text-ink/60">选择一种模型连接方式，开启其中一项会关闭另一项。确认研究方案后才会开始使用。</p>
    <p className="mt-2 text-xs text-ink/60" role="status">当前选择：{provider === 'codex' ? 'Codex（ChatGPT 授权）' : '模型 API（按 token 计费）'}</p>
    {selectionError && <p role="alert" className="mt-3 text-sm text-rubric">{selectionError}</p>}
    {errors.map(error => <p key={error} role="alert" className="mt-3 text-sm text-rubric">{error}</p>)}
    <div className="mt-5 space-y-5" aria-live="polite">
      <section><div className="flex items-center justify-between gap-4"><h4 className="text-sm font-medium">Codex</h4>{connectionSwitch('codex', 'Codex')}</div><p className="mt-2 text-sm text-ink/65">{checking ? '正在读取授权状态…' : !codex ? '状态未读取' : codexStatusText(codex)}</p>{!checking && codex && codex.error === 'chatgpt_login_required' && <p className="mt-2 text-xs text-ink/55">在本机运行 <code>codex login</code>，选择 ChatGPT 登录后刷新状态。</p>}</section>
      <section><div className="flex items-center justify-between gap-4"><h4 className="text-sm font-medium">模型 API</h4>{connectionSwitch('api', '模型 API')}</div><p className="mt-2 text-sm text-ink/65">{checking ? '正在读取本机配置…' : !modelApi ? '状态未读取' : modelApi.model && modelApi.credential_present ? '已配置：' + modelApi.model : '尚未配置可用的模型和凭据'}</p>{!checking && modelApi?.model && modelApi.credential_present && <p className="mt-2 text-xs text-ink/55">尚未验证连通；使用时产生模型 token 费用。</p>}
        <details className="mt-3 text-xs text-ink/55"><summary className="cursor-pointer">API 配置位置</summary><p className="mt-3 break-words leading-relaxed">后端读取 <code>RESEARCH_MODEL_CONFIG</code> 指定的 JSON；未指定时读取项目内 <code>work/model-config.local.json</code>。</p><p className="mt-2 leading-relaxed">配置包含 base_url、model、max_output_tokens 和 api_key_env。凭据在后端本机配置，本页不收集或显示密钥。</p></details>
      </section>
    </div>
  </section>;
}
