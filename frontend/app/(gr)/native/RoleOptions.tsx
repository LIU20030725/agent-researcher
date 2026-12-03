'use client';

import {ResearchRole, RolePlanning} from '@/lib/research/nativeDraft';

const roles: Record<ResearchRole, string> = {
  general: '通用 · 按问题',
  rd: '研发',
  procurement: '采购',
  product: '产品经理',
  market: '市场（含用户满意中心）',
  patent: '专利人士',
};

export function RolePreparation({planning}: {planning?: RolePlanning}) {
  if (!(planning?.preparation.length || planning?.gaps.length)) return null;
  return <details className="mt-2">
    <summary className="cursor-pointer">平台准备与资料缺口</summary>
    <ul className="mt-2 space-y-1">
      {planning.preparation.map(item => <li key={item.id}><strong>{item.label}</strong> · {item.action}。{item.reason}。</li>)}
      {planning.gaps.map(gap => <li key={gap}>{gap}</li>)}
    </ul>
  </details>;
}

export default function RoleOptions({role, disabled, onChange}: {
  role: ResearchRole;
  disabled: boolean;
  onChange: (role: ResearchRole) => void;
}) {
  return <label className="flex flex-wrap items-center gap-3 text-xs">
    <span className="w-10 text-ink/65">角色</span>
    <select value={role} disabled={disabled} onChange={event => onChange(event.target.value as ResearchRole)}
      className="max-w-full border border-ink/25 bg-paper-hi px-2 py-1.5 disabled:opacity-40">
      {Object.entries(roles).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
    </select>
  </label>;
}
