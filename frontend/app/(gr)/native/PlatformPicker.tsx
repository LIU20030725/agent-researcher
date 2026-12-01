'use client';
import {useEffect, useId, useState} from 'react';
import {NativePlatform, platformPlanReadiness, useNativePlatformInventory} from '@/lib/research/nativePlatforms';
import {nativePlatformName} from '@/lib/research/nativePresentation';

type Props = {
  state: ReturnType<typeof useNativePlatformInventory>;
  value: string[]; onChange: (value: string[]) => void; disabled?: boolean; expanded?: boolean;
  domains?: Record<string, string[]> | null;
  onDomainsChange?: (value: Record<string, string[]>) => void;
  onManualImport?: () => void;
  onConfigure?: (platformId: string) => void;
};
const filters = {all: '全部', selected: '已选', unselected: '未选'};
type Filter = keyof typeof filters;

export default function PlatformPicker({state, value, onChange, disabled, domains, onDomainsChange, onManualImport, onConfigure, expanded = false}: Props) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const {inventory, error, loading, refresh} = state;
  const statusPrefix = useId();
  const selectedIds = new Set(value);
  const search = query.trim().toLowerCase();
  const matches = (name: string) => !search || name.toLowerCase().includes(search);
  const groups = new Map<string, NativePlatform[]>();
  for (const platform of inventory?.platforms || []) {
    const selected = selectedIds.has(platform.id);
    if (filter === 'selected' && !selected || filter === 'unselected' && selected) continue;
    if (!matches(platform.category + ' ' + platform.label)) continue;
    const group = groups.get(platform.category) || [];
    group.push(platform);
    groups.set(platform.category, group);
  }
  const unknown = value.filter(id => !inventory?.platforms.some(platform => platform.id === id));
  const visibleUnknown = filter === 'unselected' ? [] : unknown.filter(id => matches(nativePlatformName(id)));
  const unselectedCount = inventory?.platforms.filter(platform => !selectedIds.has(platform.id)).length;
  function saveDomains(id: string, items: string[]) {
    const next = {...domains};
    if (items.length) next[id] = items;
    else delete next[id];
    onDomainsChange?.(next);
  }
  return <fieldset disabled={disabled} className="min-w-0">
    <legend className={expanded ? 'sr-only' : 'mb-3 text-sm'}>资料来源</legend>
    <input type="search" aria-label="搜索平台" placeholder="搜索平台" className="mb-3 w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm" value={query} onChange={event => setQuery(event.target.value)}/>
    <div className="mb-3 flex flex-wrap items-center gap-2" role="group" aria-label="按选择状态筛选平台">
      {(Object.keys(filters) as Filter[]).map(key => <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)} className={'rounded-sm border px-3 py-2 text-xs ' + (filter === key ? 'border-rubric/50 bg-paper-deep' : 'border-ink/20')}>
        {filters[key]}{key === 'selected' ? ' ' + value.length : key === 'unselected' && unselectedCount !== undefined ? ' ' + unselectedCount : ''}
      </button>)}
    </div>
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2 text-xs text-ink/65">
      <p>{inventory?.network_checked ? '状态来自平台接入记录。' : '状态来自本机配置，联网情况待验证。'}</p>
      <button type="button" onClick={refresh} disabled={loading} className="text-rubric underline underline-offset-4 disabled:opacity-50">刷新接入状态</button>
    </div>
    {error && <p role="alert" className="mb-3 text-xs text-rubric">{error}{inventory && ' 当前显示上次读取的状态。'}</p>}
    {loading && <p role="status" className="mb-3 text-xs text-ink/65">正在读取平台接入状态…</p>}
    <div className={expanded ? 'space-y-4' : 'max-h-[380px] space-y-2 overflow-y-auto pr-1'}>
      {[...groups].map(([category, platforms]) => <details key={category} open={expanded || !!search || filter !== 'all' || undefined} className="border-b border-ink/10 pb-2">
        <summary className="cursor-pointer py-1 text-xs text-ink/70">{category}</summary>
        <ul className={expanded ? 'my-3 grid gap-3 sm:grid-cols-2' : 'my-3 space-y-3'}>
          {platforms.map(platform => {
            const selected = selectedIds.has(platform.id);
            const statusId = statusPrefix + '-' + platform.id;
            return <li key={platform.id} className={'min-w-0 border p-3 ' + (selected ? 'border-rubric/45 bg-paper-deep/40' : 'border-ink/15')}>
              <label className="flex cursor-pointer items-start gap-2 text-sm font-medium">
                <input type="checkbox" aria-describedby={statusId} className="mt-1" checked={selected} onChange={event => onChange(event.target.checked ? [...value, platform.id] : value.filter(id => id !== platform.id))}/>{platform.label}
              </label>
              <p id={statusId} className="mt-2 text-xs text-ink/75">{platformPlanReadiness(platform, domains?.[platform.id])}</p>
              {onConfigure && platform.implemented && !platform.explicit_domains_required && !platform.manual_import_implemented &&
                ['unconfigured', 'login_required', 'unavailable', 'authorization_expired'].includes(platform.state) &&
                <button type="button" onClick={() => onConfigure(platform.id)} className="mt-1 inline-flex min-h-8 items-center text-xs text-rubric underline underline-offset-4">配置 {platform.label}</button>}
              <details className="mt-2 text-xs text-ink/65"><summary className="cursor-pointer underline-offset-4 hover:underline">内容范围与接入帮助</summary>
                <p className="mt-2 leading-relaxed">{platform.content_scope}</p>
                <p className="mt-1 leading-relaxed">{platform.note}</p>
                {platform.manual_import_implemented && onManualImport && (selected
                  ? <button type="button" onClick={onManualImport} className="mt-2 text-rubric underline underline-offset-4">打开专利页面导入</button>
                  : <p className="mt-2">勾选此平台后可在当前方案导入公开页面。</p>)}
              </details>
              {selected && onDomainsChange && platform.explicit_domains_required && <DomainInput title={platform.label} example={platform.domain_example} value={domains?.[platform.id] || []} onChange={items => saveDomains(platform.id, items)}/>}
            </li>;
          })}
        </ul>
      </details>)}
    </div>
    {visibleUnknown.length > 0 && <div className="mt-3 space-y-2">{visibleUnknown.map(id => <label key={id} className="flex items-center gap-2 text-xs text-ink/70"><input type="checkbox" checked onChange={() => onChange(value.filter(selected => selected !== id))}/>{nativePlatformName(id)} · 接入状态未记录</label>)}</div>}
    {!loading && !error && !groups.size && !visibleUnknown.length && <p role="status" className="text-xs text-ink/70">没有符合筛选条件的平台。</p>}
    {inventory && <p className="mt-4 text-xs leading-relaxed text-ink/65">可将接入受限的平台保留在方案内。执行情况会记录在报告的来源覆盖中。</p>}
  </fieldset>;
}

function DomainInput({title, example, value, onChange}: {title:string; example?:string; value:string[]; onChange:(value:string[])=>void}) {
  const joined=value.join(', ');
  const [text,setText]=useState(joined);
  useEffect(()=>{if(text.split(/[\s,，;；]+/).filter(Boolean).join(', ')!==joined)setText(joined);},[joined]);
  return <label className="mt-4 block text-xs text-ink/65">{title} · 指定官网域名
    <input className="mt-2 w-full border border-ink/25 bg-paper-hi px-3 py-2 text-sm" value={text} maxLength={2000} placeholder={example || '例如 example.org，多项用逗号分隔'} onChange={event=>{setText(event.target.value);onChange(event.target.value.split(/[\s,，;；]+/).filter(Boolean));}}/>
    <span className="mt-1 block text-xs text-ink/65">填写域名，例如 example.org。留空时该渠道不执行。</span>
  </label>;
}
