import type {RefObject} from 'react';
import type {NativePlatformInventory} from '@/lib/research/nativePlatforms';
import {nativeFailure, type nativeCoverage} from '@/lib/research/nativePresentation';

type Row = ReturnType<typeof nativeCoverage>[number];
const searchLabels = {
  completed: '有已完成的检索',
  attempted: '有检索尝试，未记录完成',
  unrecorded: '未记录平台检索',
};

export default function NativeReportCoverage({disclosure, rows, inventory, sourceCount}: {
  disclosure: RefObject<HTMLDetailsElement>; rows: Row[]; inventory: NativePlatformInventory | null; sourceCount: number;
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
  return <details ref={disclosure} id="native-report-coverage" className="min-w-0 flex-1 basis-96">
    <summary className="cursor-pointer font-medium text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-rubric">来源覆盖 · {sourceCount} 条资料</summary>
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
        </li>)}
      </ul>}
    </section>)}
    {outsideScope && outsideScope.length > 0 && <details className="mt-4">
      <summary className="cursor-pointer text-ink">未选且未见执行记录 · {outsideScope.length} 个平台</summary>
      <p className="mt-2 max-w-2xl leading-relaxed" aria-label="当前目录中的未选平台">{outsideScope.map(platform => platform.label).join('、')}</p>
    </details>}
  </details>;
}
