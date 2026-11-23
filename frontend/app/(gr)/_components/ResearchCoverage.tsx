'use client';
import {researchCoverage, type operationCoverage} from '@/lib/research/coverage';
import {uiLabel} from '@/lib/research/labels';
import type {Task} from '@/lib/research/local';
import {sourceImages} from '@/lib/research/images';

function Operations({value, empty}: {value: ReturnType<typeof operationCoverage>; empty: string}) {
  if (!value.records) return <span className="text-ink-3">{empty}</span>;
  const parts: string[] = [];
  if (value.localLoads) parts.push(`本地读取 ${value.localLoads} 条（成功 ${value.localSucceeded} 条）`);
  else {
    parts.push(`请求尝试记录 ${value.requests} 次${value.unknownRequests ? '（仅已知数）' : ''}`);
    if (value.notSent) parts.push(`未派发 ${value.notSent} 条`);
  }
  if (value.failedSent) parts.push(`请求失败 ${value.failedSent} 条`);
  if (value.unknownRequests) parts.push(`${value.unknownRequests} 条请求数未知`);
  if (value.failedUnknown) parts.push(`${value.failedUnknown} 条失败记录，是否派发未知`);
  if (value.commandOperations) parts.push(`命令操作 ${value.commandOperations} 次（不等于 HTTP 次数）`);
  if (value.running) parts.push(`执行中 ${value.running} 条`);
  return <><span>{parts.join('；')}</span><span className="mt-1 block text-ink-3">记录状态：{value.statuses.map(uiLabel).join('、')}</span></>;
}

export default function ResearchCoverage({task, supported = []}: {task: Task; supported?: string[]}) {
  const coverage = researchCoverage(task, supported);const images=sourceImages(task);
  const max = Math.max(1, ...coverage.rows.map(row => row.documents));
  const counts = coverage.rows.filter(row => row.documents > 0);
  return <details aria-label="本次调研覆盖" className="mt-5 border-b border-rule pb-5">
    <summary className="cursor-pointer font-display text-lg">调研范围与缺口 · {coverage.documentsRecorded ? coverage.rows.reduce((n,r)=>n+r.documents,0) : "未记录"} 份已存资料 · 查看平台执行情况</summary>
    <p className="mt-2 text-[13px] leading-relaxed text-ink-3">请求尝试包含连接失败，不证明平台收到请求。按当前查看版本的已存记录展示，可能包含此前轮次保留的资料。网页链接读取不等于在每个平台内搜索；未选择、未执行或未取得结果，都不代表该平台没有相关内容。</p>
    {task.codex_run && <p className="mt-2 text-sm">此处 Codex 生成功能只汇总已保存证据，不会重新搜索下列平台。</p>}
    {(!coverage.selectionRecorded || !coverage.runsRecorded || !coverage.documentsRecorded) && <p className="mt-2 text-sm text-ink-3">此版本部分字段未记录：{[!coverage.selectionRecorded && '平台选择', !coverage.runsRecorded && '执行记录', !coverage.documentsRecorded && '文档列表'].filter(Boolean).join('、')}。缺失字段不按零次执行或零条结果处理。</p>}
    <div className="mt-4 grid gap-3 md:grid-cols-2">
      {coverage.rows.map(row => <article key={row.platform} className="min-w-0 border border-rule-soft bg-paper px-4 py-3 text-[13px]">
        <div className="flex flex-wrap items-baseline justify-between gap-2"><h3 className="font-medium">{row.platform === 'unknown' ? '来源未标注' : uiLabel(row.platform)}</h3><span className="text-ink-2">{row.status}</span></div>
        <p className="mt-1 text-xs text-ink-3">平台选择：{row.selected === null ? '未记录' : row.selected ? '已选择' : '未选择'}；已存文档记录：{coverage.documentsRecorded ? row.documents : '未记录'}；报告引用文档：{row.citedDocuments ?? '无法可靠统计'}</p>
        <dl className="mt-2 space-y-2 leading-relaxed">
          <div><dt className="inline font-medium">搜索：</dt><dd className="inline"><Operations value={row.search} empty="未记录平台搜索"/></dd></div>
          <div><dt className="inline font-medium">读取：</dt><dd className="inline"><Operations value={row.fetch} empty="未记录读取"/></dd></div>
          {!!row.other.records && <div><dt className="inline font-medium">其他记录：</dt><dd className="inline"><Operations value={row.other} empty="未记录"/></dd></div>}
        </dl>
        <p className="mt-2 text-xs text-ink-3">读取层级：{row.depths.length ? row.depths.map(uiLabel).join('、') : '未记录'}。仅元数据、简介或摘要不等于已阅读正文、视频或图片。</p>
      </article>)}
    </div>
    {counts.length > 0 && <figure className="mt-4 max-w-xl" aria-label="已存资料分布">
      <figcaption className="mb-2 text-xs text-ink-3">本次已存资料分布，不代表平台内容不存在。</figcaption>
      {counts.map(row => <div key={row.platform} className="mb-2 grid grid-cols-[6rem_1fr_2rem] items-center gap-3 text-xs"><span>{uiLabel(row.platform)}</span><span className="h-1.5 bg-rule-soft" aria-hidden="true"><span className="block h-full bg-rubric" style={{width:`${row.documents / max * 100}%`}}/></span><span>{row.documents}</span></div>)}
    </figure>}
    <div className="mt-4 border-t border-rule-soft pt-3 text-sm">
      <h3 className="font-medium">图片覆盖</h3>
      <p className="mt-1 text-ink-3">已缓存 {images.cached.length} 张来源图片，发现候选总数 {images.candidates.length} 条（包含已缓存项）；详情见报告下方“来源图片”。缓存只证明取得并校验了图像文件，不代表完成视觉分析；候选和缩略图地址不等于已读取图片。</p>
    </div>
  </details>;
}
