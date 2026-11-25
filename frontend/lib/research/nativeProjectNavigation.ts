import type {ResearchNode, ResearchTaskVersion} from './nativeProjects';
import {taskHref} from './nativeProjects';

export function nodeProgressLabel(node: ResearchNode): string {
  const states: Record<string, string> = {queued:'等待开始',running:'正在研究',pausing:'正在暂停',paused:'已暂停',completed:'已完成',failed:'研究未完成',cancelled:'已停止',interrupted:'执行中断'};
  const active = [...node.inflight].sort((a,b) => b.version-a.version)[0];
  if (active) return (states[active.status] || '状态待确认') + (node.latest_readable ? ' · 有可读报告' : '');
  if (node.latest_readable) return '报告 · 版本 ' + node.latest_readable.version;
  if (node.pending_draft) return '待确认方案';
  if (node.latest_task) return states[node.latest_task.status] || '状态待确认';
  return node.latest_task === null ? '尚无任务记录' : '状态待确认';
}

// Resolve by persisted node/task identity, never by title or another selected node.
export function nodeReadingTarget(node: ResearchNode): ResearchTaskVersion | null {
  const valid = (v: ResearchTaskVersion | null) => !!v && /^[a-f0-9]{32}$/.test(v.task_id);
  if (valid(node.latest_readable) && node.latest_readable!.has_report) return node.latest_readable;
  return [...node.inflight].filter(v => valid(v) && ['queued', 'running', 'pausing', 'paused'].includes(v.status)).sort((a, b) => b.version - a.version)[0] || null;
}
export function nodeReadingHref(node: ResearchNode): string | null {
  const target = nodeReadingTarget(node);
  return target ? taskHref(target.task_id, node) : null;
}
