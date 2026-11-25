'use client';
import {useEffect, useMemo, useState} from 'react';
import {NativePlatformInventory, loadNativePlatforms, platformStateLabel} from '@/lib/research/nativePlatforms';
import {nativePlatformName} from '@/lib/research/nativePresentation';

export default function PlatformPicker({value, onChange, disabled}: {value: string[]; onChange: (value: string[]) => void; disabled?: boolean}) {
  const [inventory, setInventory] = useState<NativePlatformInventory | null>(null), [error, setError] = useState(''), [refresh, setRefresh] = useState(0);
  useEffect(() => {let live = true; loadNativePlatforms().then(result => {if (live) {setInventory(result); setError('');}}).catch(e => {if (live) setError(e.message);}); return () => {live = false;};}, [refresh]);
  const groups = useMemo(() => {
    const categories = new Map<string, NonNullable<NativePlatformInventory['platforms']>>();
    inventory?.platforms.forEach(platform => categories.set(platform.category, [...(categories.get(platform.category) || []), platform]));
    return [...categories];
  }, [inventory]);
  const unknown = value.filter(id => !inventory?.platforms.some(platform => platform.id === id));
  return <fieldset disabled={disabled}><legend className="mb-3 text-sm">资料来源 <span className="ml-1 text-xs text-ink/45">已选 {value.length}</span></legend>
    {error && <div className="mb-3 text-xs text-rubric"><p>{error}</p><button type="button" onClick={() => setRefresh(v => v + 1)} className="mt-2 underline underline-offset-4">重读平台状态</button></div>}
    {!inventory && !error && <p role="status" className="text-xs text-ink/55">正在读取平台接入状态…</p>}
    <div className="max-h-[380px] space-y-2 overflow-y-auto pr-1">{groups.map(([category, platforms]) => {
      const count = platforms.filter(platform => value.includes(platform.id)).length;
      return <details key={category} className="border-b border-ink/10 pb-2"><summary className="cursor-pointer py-1 text-xs text-ink/65">{category}{count > 0 && <span className="ml-2 text-rubric">已选 {count}</span>}</summary><div className="mt-3 space-y-4">{platforms.map(platform => <div key={platform.id}><label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={value.includes(platform.id)} onChange={event => onChange(event.target.checked ? [...value, platform.id] : value.filter(id => id !== platform.id))}/><span>{platform.label}<span className={'mt-1 block text-[10px] ' + (platform.state === 'ready_unverified' ? 'text-ink/50' : 'text-rubric')}>{platformStateLabel(platform.state)}</span></span></label><details className="ml-5 mt-1 text-[10px] text-ink/50"><summary className="cursor-pointer">内容范围与限制</summary><p className="mt-2 leading-relaxed">{platform.content_scope}</p><p className="mt-1 leading-relaxed">{platform.note}</p></details></div>)}</div></details>;
    })}</div>
    {unknown.length > 0 && <div className="mt-3 space-y-2">{unknown.map(id => <label key={id} className="flex items-center gap-2 text-xs text-ink/65"><input type="checkbox" checked onChange={() => onChange(value.filter(selected => selected !== id))}/>{nativePlatformName(id)} · 状态未读取</label>)}</div>}
    {!value.length && <p className="mt-3 text-xs text-rubric">请选择至少一类资料来源。</p>}
    {inventory && <p className="mt-3 text-[10px] leading-relaxed text-ink/45">接入状态来自本机配置，未进行联网探测。受限来源可保留在方案中，执行时会记录未能使用的原因。</p>}
  </fieldset>;
}
