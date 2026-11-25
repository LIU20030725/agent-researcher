import type {ResearchNode, ResearchTaskVersion} from './nativeProjects';
import {taskHref} from './nativeProjects';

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
