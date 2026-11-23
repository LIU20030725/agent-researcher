'use client';
import {uiLabel,uiDate} from '@/lib/research/labels';

import { useEffect, useId, useState } from 'react';
import { DEFAULT_BRIEF, type BriefValue } from '@/lib/research/brief';
import { MCP_PRESETS, checkMcp } from '@/lib/research/mcp';
import { popoverPanel, usePopover } from './popover';
import { openSettings } from './preferences';

export interface Option {
  value: string;
  label: string;
  hint?: string;
}

export const REPORT_TYPES: Option[] = [
  { value: 'research_report', label: "摘要", hint: "受来源预算和模型调用上限约束的摘要" },
  { value: 'detailed_report', label: "详细报告", hint: "仅一个子主题；配置的模型调用上限至少为 7 次" },
  { value: 'deep', label: "深入研究报告", hint: "深度 2、广度 1、并发 1；模型调用上限至少为 10 次" },
  { value: 'resource_report', label: "资料报告", hint: "使用已保存来源池生成资料报告" },
];

export const SOURCES: Option[] = [
  { value: 'web', label: "在线来源" },
  { value: 'local', label: "本地文档", hint: "仅使用配置根目录内明确选择的路径" },
  { value: 'hybrid', label: "在线来源和本地文档" },
];

export const TONES: Option[] = (
  [
    ['Objective', "保持中立，以事实为依据"],
    ['Formal', "采用正式学术语言和结构"],
    ['Analytical', "细致分析数据和理论"],
    ['Persuasive', "论证一个观点"],
    ['Informative', "清楚完整地介绍信息"],
    ['Explanatory', "让复杂概念易于理解"],
    ['Descriptive', "详细描述案例和实例"],
    ['Critical', "评估证据的强弱"],
    ['Comparative', "并列比较不同选择"],
    ['Speculative', "探讨未来的可能性"],
    ['Reflective', "反思过程及其局限"],
    ['Narrative', "以叙事形式呈现发现"],
    ['Humorous', "轻松幽默"],
    ['Optimistic', "侧重收益和积极方面"],
    ['Pessimistic', "侧重限制和风险"],
  ] as const
).map(([value, hint]) => ({ value, label: uiLabel(value), hint }));

export const MCP_STRATEGIES: Option[] = [
  { value: 'fast', label: 'Once per research', hint: 'Fastest. One call with your question' },
  { value: 'deep', label: 'For every question', hint: 'Slower and more thorough' },
];

export { DEFAULT_BRIEF, type BriefValue };

export type BriefField = 'report_type' | 'report_source' | 'tone' | 'domains';

function Choice({
  label,
  options,
  value,
  onChange,
  defaultOpen = false,
}: {
  label: string;
  options: Option[];
  value: string;
  onChange: (value: string) => void;
  defaultOpen?: boolean;
}) {
  const { open, setOpen, root } = usePopover<HTMLSpanElement>(defaultOpen);
  const id = useId();
  const current = options.find((o) => o.value === value) ?? options[0];

  useEffect(() => {
    if (open) root.current?.querySelector<HTMLElement>('[role="option"][aria-selected="true"]')?.focus({ preventScroll: true });
  }, [open, root]);

  const closeAndFocus = () => {
    setOpen(false);
    root.current?.querySelector<HTMLElement>('[aria-haspopup="listbox"]')?.focus({ preventScroll: true });
  };

  return (
    <span ref={root} className="relative inline-block">
      <button
        type="button"
        className="gr-select"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={id}
        aria-label={`${label}: ${current.label}`}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault();
            setOpen(true);
          }
        }}
      >
        {current.label}
      </button>
      {open && (
        <ul
          id={id}
          role="listbox"
          aria-label={label}
          onBlur={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOpen(false);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              e.preventDefault();
              e.stopPropagation();
              closeAndFocus();
              return;
            }
            const items = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('[role="option"]'));
            const index = items.indexOf(document.activeElement as HTMLButtonElement);
            const next = e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1
              : e.key === 'ArrowDown' ? (index + 1) % items.length
              : e.key === 'ArrowUp' ? (index - 1 + items.length) % items.length : null;
            if (next !== null && items.length) {
              e.preventDefault();
              items[next].focus({ preventScroll: true });
            }
          }}
          data-popover
          className={`${popoverPanel} gr-scroll left-[-14px] max-h-[min(360px,60vh)] w-[min(300px,calc(100vw-24px))] overflow-auto py-2`}
        >
          {options.map((o) => (
            <li key={o.value} role="none">
              <button
                type="button"
                role="option"
                aria-selected={o.value === value}
                tabIndex={-1}
                onClick={() => {
                  onChange(o.value);
                  closeAndFocus();
                }}
                className="flex w-full items-start gap-3 px-4 py-2.5 text-left outline-none transition-colors hover:bg-paper focus-visible:bg-paper"
              >
                <i
                  className={`mt-[7px] h-[7px] w-[7px] flex-none ${o.value === value ? 'bg-rubric' : 'shadow-[inset_0_0_0_1px_#5F574B]'}`}
                  aria-hidden="true"
                />
                <span>
                  <span className="block text-[15px] font-medium leading-snug text-ink">{o.label}</span>
                  {o.hint && <span className="mt-0.5 block text-[13px] leading-snug text-ink-3">{o.hint}</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </span>
  );
}

const toSite = (raw: string) =>
  raw
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, '')
    .replace(/^www\./, '')
    .split(/[/?#\s]/)[0];

const isSite = (site: string) => /^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(site);

/** The site list with a field to add more, used by the sentence popover and by Settings. */
export function SitesEditor({ value, onChange, autoFocus = false }: { value: string[]; onChange: (sites: string[]) => void; autoFocus?: boolean }) {
  const [draft, setDraft] = useState('');
  const [invalid, setInvalid] = useState(false);

  const add = () => {
    const site = toSite(draft);
    if (!site) return;
    if (!isSite(site)) {
      setInvalid(true);
      return;
    }
    if (!value.includes(site)) onChange([...value, site]);
    setDraft('');
    setInvalid(false);
  };

  return (
    <>
      {value.length > 0 && (
        <ul className="mt-3 flex flex-wrap gap-1.5">
          {value.map((site) => (
            <li key={site}>
              <button
                type="button"
                onClick={() => onChange(value.filter((s) => s !== site))}
                aria-label={`移除 ${site}`}
                className="inline-flex h-7 items-center gap-2 bg-paper px-2.5 font-code text-[11.5px] shadow-[inset_0_0_0_1px_rgba(29,25,21,0.26)] transition-colors hover:text-rubric"
              >
                {site}
                <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 flex gap-2">
        <label className="min-w-0 flex-1">
          <span className="sr-only">添加网站</span>
          <input
            autoFocus={autoFocus}
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value);
              setInvalid(false);
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                add();
              }
            }}
            placeholder="添加网站，例如 reuters.com"
            aria-invalid={invalid}
            className="gr-input h-9 w-full bg-paper px-3 text-[14px] outline-none shadow-[inset_0_0_0_1px_rgba(29,25,21,0.26)] focus:shadow-[inset_0_0_0_1px_#1A1612] aria-[invalid=true]:shadow-[inset_0_0_0_1px_#B8381C]"
          />
        </label>
        <button type="button" onClick={add} className="gr-btn-line h-9">
          添加
        </button>
      </div>
      {invalid && <p className="mt-2 text-[12.5px] text-rubric">网站格式不正确，请使用 reuters.com 这样的域名</p>}
    </>
  );
}

const sitesLabel = (sites: string[]) =>
  sites.length === 0
    ? "任意网站"
    : sites.length === 1
      ? `仅 ${sites[0]}`
      : sites.length === 2
        ? `仅 ${sites[0]} 和 ${sites[1]}`
        : `仅 ${sites[0]} 等 ${sites.length} 个网站`;

function Sites({ value, onChange, defaultOpen = false }: { value: string[]; onChange: (sites: string[]) => void; defaultOpen?: boolean }) {
  const { open, setOpen, root } = usePopover<HTMLSpanElement>(defaultOpen);
  const id = useId();

  return (
    <span ref={root} className="relative inline-block">
      <button
        type="button"
        className="gr-select"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={id}
        aria-label={`允许读取的网站：${sitesLabel(value)}`}
        onClick={() => setOpen((o) => !o)}
      >
        {sitesLabel(value)}
      </button>
      {open && (
        <div
          id={id}
          role="dialog"
          aria-label="允许读取的网站"
          data-popover
          className={`${popoverPanel} left-[-14px] w-[min(330px,calc(100vw-24px))] p-4 sm:left-auto sm:right-[-14px]`}
        >
          <p className="gr-meta">仅读取这些网站</p>
          <SitesEditor value={value} onChange={onChange} autoFocus />
          <div className="mt-4 flex items-center justify-between border-t border-rule-soft pt-3 text-[13.5px]">
            <button type="button" onClick={() => onChange([])} disabled={!value.length} className="text-ink-2 hover:text-ink disabled:opacity-40">
              允许任意网站
            </button>
            <button type="button" onClick={() => setOpen(false)} className="font-medium hover:text-rubric">
              完成
            </button>
          </div>
        </div>
      )}
    </span>
  );
}

export default function Brief({
  value,
  onChange,
  openField,
  documents,
}: {
  value: BriefValue;
  onChange: (value: BriefValue) => void;
  openField?: BriefField;
  documents?: number;
}) {
  const set = (key: 'report_type' | 'report_source' | 'tone') => (v: string) => onChange({ ...value, [key]: v });
  const article = /^[aeiou]/i.test(value.tone) ? 'an' : 'a';
  const readsWeb = value.report_source !== 'local';
  const readsDocs = value.report_source !== 'web';

  return (
    <div>
      <div className="text-[16px] leading-[1.9] text-ink-2">
        撰写{' '}
        <Choice label="报告类型" options={REPORT_TYPES} value={value.report_type} onChange={set('report_type')} defaultOpen={openField === 'report_type'} />{' '}
        ，来源为 <Choice label="来源" options={SOURCES} value={value.report_source} onChange={set('report_source')} defaultOpen={openField === 'report_source'} />{' '}
        ，采用 <Choice label="语气" options={TONES} value={value.tone} onChange={set('tone')} defaultOpen={openField === 'tone'} /> 语气
        {readsWeb ? (
          <>
            ，限定网站为 <Sites value={value.domains} onChange={(domains) => onChange({ ...value, domains })} defaultOpen={openField === 'domains'} />.
          </>
        ) : (
          '.'
        )}
        
      </div>
      {readsDocs && documents !== undefined && (
        <p className="mt-1 text-[13.5px] text-ink-3">
          {documents
            ? `读取已明确选择的 ${documents} 份文档。`
            : "请在设置中填写明确的本地路径；不支持上传。"}
        </p>
      )}
    </div>
  );
}

const names = (list: string[]) => (list.length <= 2 ? list.join(' and ') : `${list[0]} and ${list.length - 1} more`);

/** MCP is set up in Settings; the sentence says it is on, and opens it. */
function McpClause({ value }: { value: BriefValue }) {
  if (!value.mcp_enabled) return null;
  const check = checkMcp(value.mcp_configs);
  const open = () => openSettings('mcp');
  if (check.state === 'invalid') {
    return (
      <>
        {' '}
        <button type="button" className="gr-select !text-rubric" onClick={open}>
          The MCP config needs fixing
        </button>
        .
      </>
    );
  }
  return (
    <>
      {' '}
      {check.state === 'empty' ? 'MCP is on, ' : 'Also asks '}
      <button type="button" className="gr-select" onClick={open}>
        {check.state === 'empty'
          ? 'with no servers yet'
          : `${names(check.servers.map((s) => MCP_PRESETS.find((p) => p.server.name === s.name)?.label ?? s.name))} over MCP`}
      </button>
      .
    </>
  );
}
