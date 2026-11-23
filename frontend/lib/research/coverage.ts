import type {Task} from './local';

export const RESOURCE_POOLS = ['web', 'bilibili', 'youtube', 'x', 'patents', 'arxiv', 'local'];
const list = (value: unknown): Task[] => Array.isArray(value) ? value.filter(v => v && typeof v === 'object') : [];
const strings = (value: unknown): string[] | null => Array.isArray(value) && value.every(v => typeof v === 'string' && v.length > 0) ? [...new Set(value)] : null;
const positive = (value: unknown) => typeof value === 'number' && Number.isInteger(value) && value >= 0;
const pending = new Set(['pending', 'queued', 'reserved', 'running']);
const successful = new Set(['success', 'completed', 'empty']);
const failed = new Set(['failed', 'error', 'network_error', 'timeout', 'rate_limited', 'auth_required', 'unconfigured', 'access_denied', 'signature_rejected', 'redirect_required', 'blocked_url', 'parse_failed', 'too_large', 'encoding_error', 'not_found', 'unavailable']);

/** Supplied and cited are protocol records, not a claim that the model read the full source. */
export function codexEvidenceCoverage(task: Task) {
  const run = task.codex_run;
  const result = {available:false, reason:'此版本未记录可关联的 Codex 引用统计。', suppliedEvidenceCount:null as number | null, citedEvidenceCount:null as number | null, suppliedDocumentIds:null as string[] | null, citedDocumentIds:null as string[] | null};
  if (!run) return result;
  const reportRevision=task.report_origin_revision ?? task.revision_id;
  const preserved=reportRevision===task.revision_id || (Number.isInteger(reportRevision)&&reportRevision<task.revision_id&&Array.isArray(task.revisions)&&task.revisions.some((r:Task)=>r.revision_id===reportRevision&&r.report===task.report&&r.codex_run?.status==='success'&&r.codex_run?.revision_id===reportRevision));
  if (run.status !== 'success' || !Number.isInteger(reportRevision) || run.revision_id !== reportRevision || !preserved) {
    return {...result, reason:'此版本没有成功且版本一致的 Codex 引用记录；不把旧记录算入当前报告。'};
  }
  const supplied = strings(run.supplied_evidence_ids), cited = strings(run.evidence_ids);
  const docs = new Set(list(task.documents).map(d => d.document_id).filter(id => typeof id === 'string'));
  const refs = new Map<string, string>();
  const ambiguous = new Set<string>();
  for (const e of list(task.evidence)) {
    if (typeof e.evidence_id !== 'string' || typeof e.document_id !== 'string') continue;
    if (refs.has(e.evidence_id) && refs.get(e.evidence_id) !== e.document_id) ambiguous.add(e.evidence_id);
    refs.set(e.evidence_id, e.document_id);
  }
  const linked = (ids: string[] | null) => ids && ids.every(id => !ambiguous.has(id) && refs.has(id) && docs.has(refs.get(id)!)) ? [...new Set(ids.map(id => refs.get(id)!))] : null;
  const suppliedDocs = linked(supplied), citedDocs = supplied && cited?.every(id => supplied.includes(id)) ? linked(cited) : null;
  return {...result, available:true, reason: suppliedDocs && citedDocs ? '仅统计可关联到本版本文档的证据 ID；提供与引用均不证明完整阅读或独立核实。' : '部分引用缺少可靠关联，文档引用数保留未知；不把未知计为零。',
    suppliedEvidenceCount:supplied?.length ?? null, citedEvidenceCount:cited?.length ?? null, suppliedDocumentIds:suppliedDocs, citedDocumentIds:citedDocs};
}

export function operationCoverage(records: Task[], local = false) {
  const complete = records.filter(r => !pending.has(r.status));
  const explicit = records.filter(r => positive(r.provider_requests));
  const localLoads = local ? records.filter(r => r.operation === 'load') : [];
  return {
    records:records.length,
    requests:explicit.reduce((sum, r) => sum + r.provider_requests, 0),
    unknownRequests:records.filter(r => !positive(r.provider_requests)).length,
    notSent:records.filter(r => r.provider_requests === 0 && !(local && r.operation === 'load')).length,
    failedSent:records.filter(r => positive(r.provider_requests) && r.provider_requests > 0 && failed.has(r.status)).length,
    failedUnknown:complete.filter(r => !positive(r.provider_requests) && failed.has(r.status)).length,
    running:records.filter(r => pending.has(r.status)).length,
    successful:complete.filter(r => successful.has(r.status)).length,
    localLoads:localLoads.length,
    localSucceeded:localLoads.filter(r => successful.has(r.status)).length,
    commandOperations:records.filter(r => positive(r.command_operation_count)).reduce((sum,r) => sum + r.command_operation_count, 0),
    statuses:[...new Set(records.map(r => typeof r.status === 'string' ? r.status : 'unknown'))],
  };
}

export function researchCoverage(task: Task, supported: string[] = []) {
  const selected = strings(task.brief?.sources);
  const docs = list(task.documents), runs = list(task.source_runs);
  const accounting = codexEvidenceCoverage(task);
  const platforms = [...new Set([...RESOURCE_POOLS, ...supported, ...(selected || []), ...runs.map(r => r.platform || 'unknown'), ...docs.map(d => d.platform || 'unknown')])];
  const rows = platforms.map(platform => {
    const platformRuns = runs.filter(r => (r.platform || 'unknown') === platform);
    const platformDocs = docs.filter(d => (d.platform || 'unknown') === platform);
    // Missing document IDs remain individual records rather than invented identities.
    const uniqueDocs = [...new Map(platformDocs.map((d, i) => [d.document_id || `unrecorded-${i}`, d])).values()];
    const operations = operationCoverage(platformRuns, platform === 'local');
    const isSelected = selected?.includes(platform) ?? null;
    let status = isSelected === null ? '选择状态未记录' : isSelected ? '选中，未记录执行' : '未选择';
    if (uniqueDocs.length) status = '有已存结果';
    else if (operations.running) status = '执行中';
    else if (operations.failedSent) status = '请求失败，未保存文档';
    else if (operations.failedUnknown) status = '失败记录，是否发出未记录';
    else if (operations.localSucceeded) status = '已本地读取，未保存文档';
    else if (operations.requests > 0) status = '有请求尝试，未保存文档';
    else if (operations.notSent) status = isSelected ? '选中，未发出请求' : '记录为未发出请求';
    else if (platformRuns.length) status = '有执行记录，结果未明确';
    return {platform, selected:isSelected, status, documents:uniqueDocs.length,
      citedDocuments:accounting.citedDocumentIds === null ? null : uniqueDocs.filter(d => accounting.citedDocumentIds!.includes(d.document_id)).length,
      depths:[...new Set(uniqueDocs.map(d => typeof d.read_depth === 'string' ? d.read_depth : 'unknown'))],
      search:operationCoverage(platformRuns.filter(r => r.operation === 'search')),
      fetch:operationCoverage(platformRuns.filter(r => ['fetch','load'].includes(r.operation)), platform === 'local'),
      other:operationCoverage(platformRuns.filter(r => !['search','fetch','load'].includes(r.operation)), platform === 'local'),
    };
  });
  return {rows, accounting, selectionRecorded:selected !== null, runsRecorded:Array.isArray(task.source_runs), documentsRecorded:Array.isArray(task.documents)};
}
