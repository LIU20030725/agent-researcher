'use client';

import {nativeAgentLimit} from '@/lib/research/nativeDraft';

export default function ParallelAgents({reportType, value, disabled, onChange}: {
  reportType: string;
  value?: number | null;
  disabled?: boolean;
  onChange: (value: number) => void;
}) {
  const maximum = nativeAgentLimit(reportType);
  if (!maximum) return null;
  return <label className="flex flex-wrap items-center gap-3 text-xs">
    <span className="text-ink/70">并发取证上限</span>
    <select value={value ?? 5} disabled={disabled} onChange={e => onChange(Number(e.target.value))}
      className="rounded-sm border border-ink/25 bg-paper-hi px-2 py-1.5 disabled:opacity-40">
      {Array.from({length: maximum}, (_, index) => index + 1).map(count =>
        <option key={count} value={count}>{count === 1 ? '1（串行）' : count}</option>)}
    </select>
  </label>;
}
