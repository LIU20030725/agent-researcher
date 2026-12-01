import type {RefObject} from 'react';
import type {NativePlatformInventory} from '@/lib/research/nativePlatforms';
import {publicSourceUrl} from '@/lib/research/nativeEvidence';
import {nativeFailure, nativePlatformName, nativeSourceDepth, nativeSourceScope, type nativeCoverage} from '@/lib/research/nativePresentation';

type Row = ReturnType<typeof nativeCoverage>[number];
const searchLabels = {
  completed: '有已完成的检索',
  attempted: '有检索尝试，未记录完成',
  unrecorded: '未记录平台检索',
};
const rejectionLabels: Record<string, string> = {
  outside_confirmed_platform_scope: '不在已确认平台范围内',
  outside_confirmed_site_scope: '不在已确认站点范围内',
  outside_confirmed_publication_dates: '发布日期超出已确认范围',
  non_content_error_page: '读取到错误页，未保存为资料',
};

function SourceUrl({value}: {value: unknown}) {
  const url = publicSourceUrl(value);
  return url ? <a href={url} target="_blank" rel="noopener noreferrer" className="break-all text-rubric underline underline-offset-2">{url}</a>
    : <span>原始链接不可用</span>;
}

export default function NativeReportCoverage({disclosure, rows, inventory, sourceCount, onToggle}: {
  disclosure: RefObject<HTMLDetailsElement>; rows: Row[]; inventory: NativePlatformInventory | null; sourceCount: number;
  onToggle?: (open: boolean) => void;
}) {
  const consumed = rows.filter(row => (row.referenced ?? 0) > 0 || row.includedContext > 0);
  const searched = rows.filter(row => !consumed.includes(row) && row.searchState !== 'unrecorded');
  const gaps = rows.filter(row => !consumed.includes(row) && row.searchState === 'unrecorded');
  const outsideScope = inventory?.platforms.filter(platform => !rows.some(row => row.platform === platform.id));
  const groups = [
    {title: '正文引用或纳入上下文', rows: consumed},
    {title: '有检索记录，未见分析记录', rows: searched},
    {title: '未见检索或分析记录', rows: gaps},
  ];
  return <details ref={disclosure} id="native-report-coverage" onToggle={event => onToggle?.(event.currentTarget.open)} className="mb-4 min-w-0 border-y border-ink/15 px-3 py-2 text-xs text-ink/75">
    <summary className="cursor-pointer scroll-mt-16 py-1 font-medium text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-rubric">来源覆盖 · {sourceCount} 条资料</summary>
    <p className="mt-3 max-w-2xl leading-relaxed">按当前报告版本的检索记录、写作上下文记录和正文引用展示。跨平台发现的材料按主来源统计引用。</p>
    {groups.map(group => <section key={group.title} className="mt-4">
      <h2 className="font-medium text-ink">{group.title} · {group.rows.length} 个平台</h2>
      {group.rows.length > 0 && <ul className="mt-2 divide-y divide-ink/10 border-y border-ink/10">
        {group.rows.map(row => <li key={row.platform} className="space-y-1.5 py-3">
          <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1"><strong className="font-medium text-ink">{row.name}</strong><span>{row.selected ? '方案已选' : '方案未选 · 有历史或执行记录'}</span></p>
          <p className="break-words">{searchLabels[row.searchState]} · {row.label} · 关联资料 {row.count} 条</p>
          {Number.isInteger(row.latestSearch?.candidate_count) && Number.isInteger(row.latestSearch?.adopted_count) &&
            <p>最近一次有结果记录的检索 · 候选 {row.latestSearch!.candidate_count} 条 · 新增或升级证据 {row.latestSearch!.adopted_count} 条</p>}
          {row.failures.length > 0 && <p>最近记录的异常 · {nativeFailure(row.failures[row.failures.length - 1])}</p>}
          <p>{row.referenced === null ? '正文引用未记录' : '正文引用 ' + row.referenced + ' 条'}{row.includedContext > 0 && ' · 写作上下文记录 ' + row.includedContext + ' 条'}</p>
          {row.referenced === 0 && row.searchState !== 'unrecorded' && <p>{row.count
            ? '本渠道的主来源未被正文引用，查看下方逐条记录。'
            : '本渠道未留下可供正文引用的资料，查看下方候选、范围排除和上方异常记录。'}</p>}
          {row.evidence.length > 0 && <ul className="space-y-1 pt-1">
            {row.evidence.map(({source, index, cited, inContext}) => <li key={index}>
              <details className="border-l border-ink/15 pl-3">
                <summary className="cursor-pointer break-words py-1.5 font-medium text-ink">{source.title || '资料来源'} · {cited ? '已引用' : cited === null ? '已保存' : '未引用'}</summary>
                <div className="space-y-1 pb-2">
                  <p><SourceUrl value={source.representative_url || source.url}/></p>
                  <p>已保存范围 · {nativeSourceDepth(source)}{nativeSourceScope(source) && ' · ' + nativeSourceScope(source)}</p>
                  <p>{cited ? '正文已引用，计入主来源 ' + nativePlatformName(source.platform) : cited === null ? '正文引用尚无可查记录。' : '正文未引用。'}</p>
                  <p>{inContext ? '写作上下文记录显示保留了该资料的内容。' : '没有逐条写作上下文记录。'}{!cited && cited !== null && ' 未记录未引用的具体原因。'}</p>
                  {typeof source.content === 'string' && source.content.trim() && <p className="whitespace-pre-wrap break-words text-ink/70">{source.content.slice(0, 500)}{source.content.length > 500 && '…'}</p>}
                </div>
              </details>
            </li>)}
          </ul>}
          {row.rejected.length > 0 && <details className="pt-1">
            <summary className="cursor-pointer text-ink">已排除的候选或资料 · {row.rejected.length + row.additionalRejections} 次</summary>
            <ul className="mt-2 space-y-2">
              {row.rejected.map((event, index) => <li key={event.sequence ?? index}><p>{rejectionLabels[event.reason] || '已排除，具体原因未记录'}</p><SourceUrl value={event.url}/></li>)}
            </ul>
            {row.additionalRejections > 0 && <p className="mt-2">另有 {row.additionalRejections} 次范围排除，仅记录了计数。</p>}
          </details>}
          {row.candidateOnly.length > 0 && <details className="pt-1">
            <summary className="cursor-pointer text-ink">仅有检索线索 · {row.candidateOnly.length} 条</summary>
            <ul className="mt-2 space-y-2">
              {row.candidateOnly.map(({event, failure}) => <li key={event.url}>
                <p className="break-words">{event.title || '候选来源'} · {failure ? nativeFailure(failure) : event.usable_body === false ? '未取得可保存的内容' : '未记录保留正文'}</p>
                <SourceUrl value={event.url}/>
              </li>)}
            </ul>
          </details>}
        </li>)}
      </ul>}
    </section>)}
    {outsideScope && outsideScope.length > 0 && <details className="mt-4">
      <summary className="cursor-pointer text-ink">未选且未见执行记录 · {outsideScope.length} 个平台</summary>
      <p className="mt-2 max-w-2xl leading-relaxed" aria-label="当前目录中的未选平台">{outsideScope.map(platform => platform.label).join('、')}</p>
    </details>}
  </details>;
}
