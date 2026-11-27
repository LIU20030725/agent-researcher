'use client';
import {useEffect, useMemo, useRef, useState} from 'react';
import {nativeFailure, nativeModelFailure, nativePlatformName, nativeSourceDepth, nativeSourceScope} from '@/lib/research/nativePresentation';
import {publicSourceUrl} from '@/lib/research/nativeReport';
import type {NativeDraftPlan} from '@/lib/research/nativeDraft';
import ConfirmedDomains from './ConfirmedDomains';
import ResearchOutline from './ResearchOutline';
import {platformStateLabel} from '@/lib/research/nativePlatforms';

type Event = Record<string, any> & {event: string; sequence: number; time?: string};
type Stage = 'confirmation' | 'search' | 'read' | 'analysis' | 'report';
const stages: {id: Stage; title: string}[] = [{id: 'confirmation', title: '确认'}, {id: 'search', title: '搜索'}, {id: 'read', title: '读取'}, {id: 'analysis', title: '分析'}, {id: 'report', title: '报告'}];
const names: Record<string, string> = {research_branch_added:'建立研究分支',research_branch_progress:'分支进度',research_branch_fragment:'保存分支正文片段',source_scope_excluded:'按日期范围排除来源',pause_requested:'请求暂停',paused:'已暂停新操作',resume_requested:'请求恢复',dispatch_resumed:'恢复派发操作',pause_inflight_updated:'暂停期间请求收尾',started: '开始研究', model_started: '调用模型', model_completed: '模型返回结果', model_usage: '记录模型用量', model_failed: '模型执行未完成', source_started: '检索资料', source: '保存已读取资料', source_candidate: '保留未读线索', source_read_cache_hit: '复用已保存资料', source_read_failed: '来源读取未完成', source_failed: '检索未完成', search: '搜索资料', search_started: '开始搜索', search_completed: '搜索完成', search_empty: '未取得结果', search_cache_hit: '复用检索结果', read: '读取资料', candidate_discovered: '发现候选资料', content_prefetched: '读取资料', query_translated: '转换检索词', native_web_search: '使用 Codex 搜索', conduct_started: '开始调研', conduct_completed: '完成调研', detailed_started: '开始详细调研', detailed_completed: '完成详细调研', research_started: '开始调研', research_completed: '完成调研', write_started: '开始撰写报告', writing: '撰写报告', report: '保存报告', failed: '执行未完成', cancelled: '研究已停止', research_context_loaded: '载入已保存资料', research_context_consumed: '使用已保存的研究上下文', shared_evidence_selected: '选取相关资料', platform_status: '记录平台接入状态'};
function title(event: Event) {const name = event.event.replace(/^gptr_/, ''); if (name === 'research_branch_fragment_rejected') return event.reason_code === 'fragment_source_citations_unverified' ? '阶段内容未保存：引用未核对' : '阶段内容未保存'; const nativeNames:Record<string,string>={source_excluded:'按日期范围排除来源',source_component_status:'记录来源分项状态',source_route_selected:'选择资料检索路径'}; return nativeNames[name] || (name === 'research_branch_fragment' ? '保存阶段内容' : event.event === 'source_started' && event.operation === 'read' ? '开始读取资料' : names[name] || '研究进度记录');}
function stage(event: Event): Stage {
  const name = event.event.replace(/^gptr_/, '');
  if (name === 'started') return 'confirmation';
  if (/report|writ/.test(name) || name.startsWith('research_branch_fragment')) return 'report';
  if (name === 'source' || name === 'source_excluded' || name === 'source_scope_excluded' || /read|prefetch/.test(name) || (name === 'source_started' && event.operation === 'read') || name === 'research_context_loaded') return 'read';
  if (/search|query|candidate|source_started|source_failed|source_component_status|source_route_selected|platform_status/.test(name)) return 'search';
  return 'analysis';
}
function historySources(events: Event[]) {
  const sources = new Map<string, Record<string, any>>();
  events.forEach(event => {if (event.event === 'source' && event.source?.url) sources.set(event.source.url, event.source);});
  return [...sources.values()];
}
export default function NativeActivity({task, compact = false}: {compact?: boolean; task: {task_id: string; plan: NativeDraftPlan | any; events: Event[]; report: string; status: string; created_at?: string}}) {
  const detail = useRef<HTMLDivElement>(null);
  const [snapshot, setSnapshot] = useState<{event: Event; sources: Record<string, any>[]; recordedCount: number} | null>(null), [planOpen, setPlanOpen] = useState(false);
  const grouped = useMemo(() => stages.map(group => ({...group, events: task.events.filter(event => stage(event) === group.id)})), [task.events]);
  const latest = task.events[task.events.length - 1];
  function inspect(event: Event) {
    const history = task.events.filter(item => item.sequence <= event.sequence);
    // Hold a copy: incoming poll responses cannot mutate the historical view being read.
    setSnapshot(JSON.parse(JSON.stringify({event, sources: historySources(history), recordedCount: history.length}))); setPlanOpen(false);
  }
  const selected = snapshot?.event;
  useEffect(() => {if (compact && (snapshot || planOpen) && typeof detail.current?.scrollIntoView === 'function') detail.current.scrollIntoView({block:'nearest',behavior:'smooth'});}, [compact, snapshot?.event.sequence, planOpen]);
  const knownDetails = selected ? [['来源分项', selected.event === 'source_component_status' ? ({repositories:'代码仓库',issues:'问题记录',releases:'发布记录',discussions:'讨论'} as Record<string,string>)[selected.component] : null], ['分项状态', selected.event === 'source_component_status' ? ({ok:'已取得结果',no_content:'未取得内容',unverified:'未验证',unconfigured:'未配置',rate_limited:'当前限流',failed:'请求未完成'} as Record<string,string>)[selected.state] || '状态待确认' : null], ['检索路径', selected.event === 'source_route_selected' ? ({official_api:'官方接口',site_discovery:'指定站点发现'} as Record<string,string>)[selected.access_mode] || '路径待确认' : null], ['研究问题', selected.query||selected.question], ['分支阶段', ({searching:'检索中',reading:'读取中',organizing:'整理中',researching:'正在调研',researched:'已取得调研结果',writing:'正在写作',completed:'已完成',failed:'未完成'} as Record<string,string>)[selected.phase]], ['实际检索词', selected.dispatched_query], ['标题', selected.title], ['结果数量', selected.count ?? selected.result_count], ['已存来源数', selected.source_count], ['模型', selected.model], ['提供方', selected.provider], ['接入状态', selected.event === 'platform_status' ? platformStateLabel(selected.state) : null], ['内容范围', selected.content_scope], ['请求计量', selected.request_accounting === 'tool_operation_internal_http_unknown' ? '来源操作（工具内部 HTTP 次数未知）' : null]].filter(([, value]) => value !== undefined && value !== null && value !== '') : [];
  return <details className="mt-5 text-sm" open={!task.report}>
    <summary className="cursor-pointer">研究过程 · {task.events.length} 条真实记录</summary>
    <div className={compact ? "mt-4 min-w-0 space-y-5 break-words" : "mt-4 grid gap-5 lg:grid-cols-[250px_minmax(0,1fr)]"}>
      <div className={compact ? "min-w-0 space-y-3" : "max-h-[480px] space-y-3 overflow-y-auto pr-2"}><button type="button" onClick={() => {setPlanOpen(true); setSnapshot(null);}} className={'w-full border px-3 py-2 text-left text-xs ' + (planOpen ? 'border-rubric text-rubric' : 'border-ink/20 text-ink/65')}>查看本次固定方案</button>{grouped.filter(group => group.events.length).map(group => <details key={group.id} open><summary className="cursor-pointer text-xs text-ink/55">{group.title} · {group.events.length}</summary><ol className="mt-2 space-y-1">{group.events.map(event => <li key={event.sequence}><button type="button" onClick={() => inspect(event)} aria-pressed={selected?.sequence === event.sequence} className={'w-full border-l px-3 py-2 text-left text-xs ' + (selected?.sequence === event.sequence ? 'border-rubric bg-paper-hi text-rubric' : 'border-ink/15 text-ink/65 hover:bg-paper-hi')}><span className="mr-2 text-ink/40">{event.sequence}</span>{title(event)}{event.platform && <span className="mt-1 block pl-4 text-ink/45">{nativePlatformName(event.platform)}</span>}</button></li>)}</ol></details>)}</div>
      <div ref={detail} className={"min-w-0 break-words border border-ink/15 bg-paper-hi " + (compact ? "p-4" : "p-5")}>
        <div className="mb-4 flex items-center justify-between gap-3"><p className="text-xs text-ink/50">{planOpen ? '已确认方案' : snapshot ? '历史快照 · 第 ' + snapshot.event.sequence + ' 条' : '实时进度'}</p>{(snapshot || planOpen) && <button type="button" onClick={() => {setSnapshot(null); setPlanOpen(false);}} className="text-xs text-rubric underline underline-offset-4">回到实时进度</button>}</div>
        {planOpen ? <><h3 className="font-display text-lg">{task.plan.query}</h3>{task.plan.purpose && <p className="mt-3 text-sm text-ink/65">{task.plan.purpose}</p>}<div className="mt-4"><ResearchOutline outline={task.plan.outline} tree={task.plan.outline_tree} compact/></div><p className="mt-4 text-xs text-ink/55">资料来源：{task.plan.sources.map(nativePlatformName).join('、')}</p><ConfirmedDomains domains={task.plan.source_domains}/>{task.plan.region && <p className="mt-2 text-xs text-ink/55">地域：{task.plan.region}</p>}{(task.plan.date_from || task.plan.date_to) && <p className="mt-2 text-xs text-ink/55">时间：{task.plan.date_from || '不限'} 至 {task.plan.date_to || '不限'}</p>}</> : selected && snapshot ? <>
          <h3 className="font-display text-lg">{title(selected)}</h3>{selected.time && <p className="mt-2 text-xs text-ink/45">{new Date(selected.time).toLocaleString('zh-CN')}</p>}
          <dl className="mt-4 space-y-3">{knownDetails.map(([label, value]) => <div key={String(label)}><dt className="text-xs text-ink/45">{label}</dt><dd className="mt-1 break-words text-sm text-ink/75">{String(value)}</dd></div>)}</dl>
          {publicSourceUrl(selected.url) && <a href={publicSourceUrl(selected.url)!} target="_blank" rel="noopener noreferrer" className="mt-4 inline-block break-all text-xs text-rubric underline underline-offset-4">打开当时记录的链接 ↗</a>}
          {selected.event === 'model_failed' && <p className="mt-4 text-sm text-rubric">{nativeModelFailure(selected.error_code).message}{nativeModelFailure(selected.error_code).detail && ' · ' + nativeModelFailure(selected.error_code).detail}</p>}
          {['source_failed', 'source_read_failed'].includes(selected.event) && <p className="mt-4 text-sm text-rubric">{nativeFailure(selected)}</p>}
          {selected.event === 'source_candidate' && <p className="mt-4 text-sm text-ink/60">当时只保存了候选线索，没有正文读取记录。</p>}
          {selected.source && <div className="mt-4"><p className="text-sm">{selected.source.title || '已读取资料'}</p><p className="mt-1 text-xs text-ink/50">{nativeSourceDepth(selected.source)}</p>{nativeSourceScope(selected.source)&&<p className="mt-1 text-xs text-ink/50">{nativeSourceScope(selected.source)}</p>}{selected.source.content && <details className="mt-3"><summary className="cursor-pointer text-xs">查看当时保存的内容</summary><pre className="mt-3 max-h-64 overflow-y-auto whitespace-pre-wrap break-words font-body text-xs leading-relaxed text-ink/65">{selected.source.content}</pre></details>}</div>}
          {typeof selected.markdown === 'string' && <details className="mt-4"><summary className="cursor-pointer text-xs">{selected.event.replace(/^gptr_/, '') === 'research_branch_fragment' ? '阶段内容 · 待最终报告核对' : '查看当时的报告文本'}</summary><pre className="mt-3 max-h-72 overflow-y-auto whitespace-pre-wrap break-words font-body text-xs leading-relaxed">{selected.markdown}</pre></details>}
          <details className="mt-5 border-t border-ink/15 pt-3"><summary className="cursor-pointer text-xs text-ink/55">截至此步已保存来源（{snapshot.sources.length}）</summary><ul className="mt-3 space-y-2 text-xs text-ink/65">{snapshot.sources.map((source, index) => <li key={source.url || index}>{source.title || source.url} · {nativeSourceDepth(source)}</li>)}</ul></details>
          <p className="mt-4 text-[11px] text-ink/45">回看内容固定在所选记录；后台新进度继续保存。</p>
        </> : <><h3 className="font-display text-lg">{latest ? title(latest) : '等待任务产生记录'}</h3>{latest?.time && <p className="mt-2 text-xs text-ink/45">{new Date(latest.time).toLocaleString('zh-CN')}</p>}{typeof latest?.query === 'string' && <p className="mt-4 text-sm text-ink/65">{latest.query}</p>}<p className="mt-5 text-xs text-ink/50">选择步骤，查看当时的问题、资料和结果。</p></>}
      </div>
    </div>
  </details>;
}
