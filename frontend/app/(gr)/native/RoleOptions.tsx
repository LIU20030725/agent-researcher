'use client';

import {useEffect, useId, useState} from 'react';
import {api} from '@/lib/research/local';
import {draftRequest, DraftRequestError, NativeDraft, ResearchRole, ResearchRoleOption, RolePlanning, RolePreview} from '@/lib/research/nativeDraft';
import {nativePlatformName} from '@/lib/research/nativePresentation';
import ResearchDialog from './ResearchDialog';
import ResearchOutline from './ResearchOutline';

type Choice = {role: ResearchRole; focus?: string[]; restore?: boolean};
const allRoles: ResearchRoleOption[] = [
  {id: 'general', label: '通用 · 按问题', focus: []},
  {id: 'rd', label: '研发', focus: []},
  {id: 'procurement', label: '采购', focus: []},
  {id: 'product', label: '产品经理', focus: []},
  {id: 'market', label: '市场（含用户满意中心）', focus: []},
  {id: 'patent', label: '专利人士', focus: []},
];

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

function Difference({heading, added, removed}: {heading: string; added: string[]; removed: string[]}) {
  return <div>
    <h3 className="mb-2 font-medium">{heading}</h3>
    {!added.length && !removed.length ? <p className="text-ink/65">选项保持原样。</p> : <>
      {!!added.length && <p>新增 · {added.join('、')}</p>}
      {!!removed.length && <p>移除 · {removed.join('、')}</p>}
    </>}
  </div>;
}

export default function RoleOptions({draft, disabled, onActive, onReload, onApply}: {
  draft: NativeDraft; disabled: boolean; onActive: (active: boolean) => void;
  onReload: () => Promise<NativeDraft>; onApply: (preview: RolePreview) => Promise<void>;
}) {
  const id = useId();
  const [catalog, setCatalog] = useState(allRoles);
  const [catalogFailed, setCatalogFailed] = useState(false);
  const [choice, setChoice] = useState<Choice | null>(null);
  const [focusText, setFocusText] = useState('');
  const [focusList, setFocusList] = useState<string[]>([]);
  const [preview, setPreview] = useState<RolePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const role = draft.plan.research_role || 'general';
  const previousFocus = draft.plan.role_focus || [];
  const roleOption = catalog.find(item => item.id === choice?.role);
  const focus = [...new Set([...focusList, ...focusText.split('\n').map(item => item.trim()).filter(Boolean)])];
  const proposedFocus = preview?.role_focus ?? [];
  const focusEdited = !!preview && (proposedFocus.length !== focus.length || proposedFocus.some(item => !focus.includes(item)));
  const hasManualSources = draft.role_source_preferences?.explicit_empty || !!draft.role_source_preferences?.added.length ||
    !!draft.role_source_preferences?.removed.length || draft.manual_fields.includes('sources');

  useEffect(() => {
    let current = true;
    api('/api/native/research-roles').then(result => {
      if (current && Array.isArray(result.roles)) setCatalog(result.roles);
    }).catch(() => {if (current) setCatalogFailed(true);});
    return () => {current = false;};
  }, []);

  async function fetchPreview(row: NativeDraft, next: Choice, retry: boolean): Promise<RolePreview> {
    try {
      return await draftRequest<RolePreview>('/' + row.draft_id + '/role-preview', {
        expected_version: row.version, expected_hash: row.plan_hash, research_role: next.role,
        role_focus: next.focus, restore_recommendations: next.restore,
      });
    } catch (issue) {
      if (retry && issue instanceof DraftRequestError && issue.status === 409) {
        return fetchPreview(await onReload(), next, false);
      }
      throw issue;
    }
  }

  async function refresh(next: Choice, row = draft) {
    setChoice(next); setBusy(true); setError(''); setPreview(null);
    try {
      const proposed = await fetchPreview(row, next, true);
      setPreview(proposed);
    } catch (issue) {
      setError(issue instanceof Error ? issue.message : '暂时无法读取角色建议。');
    } finally {setBusy(false);}
  }

  function open(next: Choice) {
    const choices = catalog.find(item => item.id === next.role)?.focus || [];
    setFocusList((next.focus || []).filter(item => choices.includes(item)));
    setFocusText((next.focus || []).filter(item => !choices.includes(item)).join('\n'));
    onActive(true);
    void refresh(next);
  }

  function dismiss() {
    setChoice(null); setPreview(null); setError('');
    onActive(false);
  }
  function close() {
    if (!busy) dismiss();
  }

  async function apply() {
    if (!preview || !choice || busy || focusEdited) return;
    setBusy(true); setError('');
    try {
      await onApply(preview);
      dismiss();
    } catch (issue) {
      if (issue instanceof DraftRequestError && issue.status === 409) {
        try {
          const live = await onReload();
          await refresh({...choice, focus}, live);
          setError('方案有新版本，请核对重新计算后的差异。');
        } catch (reloadError) {
          setError(reloadError instanceof Error ? reloadError.message : '暂时无法读取最新草稿。');
        }
      } else setError(issue instanceof Error ? issue.message : '暂时无法保存角色修订。');
    } finally {setBusy(false);}
  }

  return <div className="flex flex-wrap items-start gap-3">
    <label htmlFor={id} className="w-10 pt-2 text-xs text-ink/65">角色</label>
    <div className="min-w-0 flex-1 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <select id={id} value={role} disabled={disabled || busy} onChange={event => open({role: event.target.value as ResearchRole, focus: previousFocus})}
          className="max-w-full border border-ink/25 bg-paper-hi px-2 py-1.5 disabled:opacity-40">
          {catalog.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
        <button type="button" className="border border-ink/25 px-2 py-1.5 disabled:opacity-40" disabled={disabled || busy}
          onClick={() => open({role, focus: previousFocus})}>本次关注</button>
      </div>
      {!!previousFocus.length && <p className="mt-2 leading-relaxed text-ink/65">{previousFocus.join(' · ')}</p>}
      {catalogFailed && <p role="status" className="mt-2 text-ink/65">预设关注项暂不可读，仍可填写本次关注。</p>}
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
        {!!draft.plan.query.trim() && <button type="button" disabled={disabled || busy} onClick={() => open({role, focus: previousFocus})}
          className="text-rubric underline underline-offset-4 disabled:opacity-40">{draft.role_planning?.stale ? '按新条件查看建议' : '查看角色建议'}</button>}
        {hasManualSources && <button type="button" disabled={disabled || busy} onClick={() => open({role, focus: previousFocus, restore: true})}
          className="text-rubric underline underline-offset-4 disabled:opacity-40">恢复推荐平台</button>}
      </div>
    </div>
    <ResearchDialog open={!!choice} title={choice?.restore ? '恢复推荐平台' : '角色修订预览'} onClose={close}
      footer={<div className="flex justify-end gap-3"><button type="button" disabled={busy} onClick={close} className="border border-ink/25 px-3 py-2 text-xs">取消</button>
        <button type="button" disabled={!preview || busy || focusEdited} onClick={() => void apply()} className="gr-btn disabled:opacity-40">{busy ? '正在处理…' : '接受修订'}</button></div>}>
      <div className="space-y-5 text-sm">
        <fieldset disabled={busy}>
          <legend className="mb-2 text-xs text-ink/65">{roleOption?.label} · 本次关注</legend>
          {!!roleOption?.focus.length && <div className="flex flex-wrap gap-x-4 gap-y-2">
            {roleOption.focus.map(item => <label key={item} className="flex items-center gap-1.5 text-xs">
              <input type="checkbox" checked={focusList.includes(item)} onChange={event => setFocusList(items => event.target.checked ? [...items, item] : items.filter(value => value !== item))}/>{item}
            </label>)}
          </div>}
          <label className="mt-3 block text-xs text-ink/65">其他关注（每行一项）
            <textarea value={focusText} onChange={event => setFocusText(event.target.value)} rows={2} maxLength={1450}
              className="mt-1 block w-full border border-ink/25 bg-paper-hi p-2 text-sm"/>
          </label>
          {(focusEdited || !preview) && <button type="button" disabled={busy || focus.length > 8 || focus.some(item => item.length > 180)}
            onClick={() => choice && void refresh({...choice, focus})} className="mt-2 text-xs text-rubric underline underline-offset-4 disabled:opacity-40">更新预览</button>}
          {(focus.length > 8 || focus.some(item => item.length > 180)) && <p className="mt-2 text-xs text-rubric">可填写 8 项关注，每项最多 180 字。</p>}
        </fieldset>
        {error && <p role="alert" className="text-rubric">{error}</p>}
        {busy && !preview && <p role="status">正在生成提纲和平台差异…</p>}
        {preview && <>
          {preview.already_confirmed && <p className="border-l-2 border-rubric/50 pl-3 text-ink/70">接受后保存新的方案版本。原任务仍可从历史版本打开。</p>}
          <section className="space-y-2 border-t border-ink/15 pt-3" aria-label="提纲差异">
            <Difference heading="提纲差异" added={preview.outline.added} removed={preview.outline.removed}/>
            <details open><summary className="cursor-pointer text-xs text-ink/65">修订后提纲</summary>
              <div className="mt-2"><ResearchOutline outline={[]} tree={preview.outline.after} compact/></div>
            </details>
            {!!preview.outline.before.length && <details><summary className="cursor-pointer text-xs text-ink/65">当前提纲</summary>
              <div className="mt-2"><ResearchOutline outline={[]} tree={preview.outline.before} compact/></div>
            </details>}
          </section>
          <section className="space-y-2 border-t border-ink/15 pt-3" aria-label="平台差异">
            <Difference heading="平台差异" added={preview.platforms.added.map(nativePlatformName)} removed={preview.platforms.removed.map(nativePlatformName)}/>
            {preview.explicit_empty ? <p className="text-xs text-ink/65">你已明确清空平台。</p> :
              preview.sources_locked ? <p className="text-xs text-ink/65">本次保留你手动选择的平台。下方建议可在平台面板中按需添加。</p> :
              !preview.recommendations.length && <p className="text-xs text-ink/65">当前条件暂无推荐平台。</p>}
            {!!preview.recommendations.length && <ul className="space-y-1 text-xs text-ink/75">{preview.recommendations.map(item =>
              <li key={item.id}><strong>{item.label}</strong> · {item.reason}。{preview.platforms.after.includes(item.id) ? '已纳入本次初选。' : '本次未纳入。'}</li>)}</ul>}
            <RolePreparation planning={preview}/>
          </section>
        </>}
      </div>
    </ResearchDialog>
  </div>;
}
