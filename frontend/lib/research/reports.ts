import {researchFetch} from '@/lib/research/hostApp';
import {uiLabel} from './labels';
import { reportLabel, type BriefValue } from './brief';
import { parseEvent, type ResearchEvent } from './events';
import { reduceRun, type RunState, type Source } from './run';

/** A chat turn as the backend keeps it. The extra fields are this UI's and older clients ignore them. */
export interface StoredChatMessage {
  role: 'user' | 'assistant';
  content: string;
  timestamp?: number;
  pinned?: boolean;
  seconds?: number;
  usedWeb?: boolean;
}

/** A report in the backend's store (`/api/reports`). `orderedData` holds the raw `/ws` events of the run. */
export interface StoredReport {
  status?: string;
  id: string;
  question: string;
  answer: string;
  orderedData?: unknown[];
  chatMessages?: StoredChatMessage[];
  timestamp?: number;
  brief?: Partial<BriefValue>;
}

export interface ReportRow {
  status?: string;
  id: string;
  title: string;
  question: string;
  type: string;
  date: string;
  month: string;
  timestamp: number;
  sources: number;
  words: number;
  /** Most cited sites first. */
  domains: string[];
  time: string;
}

/** Older reports were saved without receive times, so their events all sit at zero. */
export const storedEvents = (orderedData: unknown[] = []): ResearchEvent[] =>
  orderedData.flatMap((raw) => {
    const t = raw && typeof raw === 'object' && typeof (raw as { t?: unknown }).t === 'number' ? (raw as { t: number }).t : 0;
    const event = parseEvent(raw, t);
    return event ? [event] : [];
  });

export const storedRun = (report: StoredReport): RunState =>
  reduceRun(report.question ?? '', storedEvents(report.orderedData), { saved: { report: report.answer ?? '' } });

export const reportTitle = (run: RunState) => run.report.match(/^#\s+(.+)$/m)?.[1]?.trim() || run.query;

export const domainsByCitations = (sources: Source[]) => {
  const weight = new Map<string, number>();
  for (const s of sources) weight.set(s.domain, (weight.get(s.domain) ?? 0) + s.citations + (s.cited ? 1 : 0));
  return Array.from(weight.entries())
    .sort((a, b) => b[1] - a[1])
    .map(([domain]) => domain);
};

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;

export function summarize(report: StoredReport): ReportRow {
  const run = storedRun(report);
  const when = new Date(report.timestamp || 0);
  return {
    id: report.id,
    status: report.status,
    title: reportTitle(run),
    question: report.question ?? '',
    type: (report as any).status ? uiLabel((report as any).status) : reportLabel(report.brief?.report_type),
    date: report.timestamp ? when.toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' }) : '日期未知',
    month: report.timestamp ? when.toLocaleDateString('zh-CN', { month: 'long', year: 'numeric' }) : '日期未知',
    timestamp: when.getTime(),
    sources: run.sources.length,
    words: run.words,
    domains: domainsByCitations(run.sources),
    time: run.elapsed > 0 ? clock(run.elapsed) : '',
  };
}

const json = async <T>(res: Response): Promise<T> => {
  if (!res.ok) throw new Error(`后端返回错误：${res.status}。`);
  return (await res.json()) as T;
};

export const listReports=async():Promise<StoredReport[]>=>{const value=await json<any>(await researchFetch('/api/local/api/research',{cache:'no-store'}));return (Array.isArray(value)?value:value.tasks||[]).map((t:any)=>({id:t.task_id,question:t.query,answer:'',timestamp:Date.parse(t.updated_at||t.created_at)||0,brief:{},status:typeof t.status==='string'?t.status:'unknown'}));};
export async function getReport(id:string):Promise<StoredReport|null>{const r=await researchFetch('/api/local/api/research/'+encodeURIComponent(id),{cache:'no-store'});if(r.status===404)return null;const t=await json<any>(r);return {id:t.task_id,question:t.brief.query,answer:t.report,timestamp:Date.parse(t.created_at)||0};}
export const saveReport=async(_r:StoredReport)=>{throw new Error('Reports are owned by the local task store.');};
export const updateReport=async(_id:string,_p:Partial<StoredReport>)=>{throw new Error('Use explicit revision actions.');};
export const deleteReport=async(_id:string,_keepalive=false)=>{throw new Error('Task deletion is not supported.');};

interface ReportsState {
  status: 'idle' | 'loading' | 'ready' | 'error';
  reports: StoredReport[];
}

let state: ReportsState = { status: 'idle', reports: [] };
const listeners = new Set<() => void>();
const set = (next: ReportsState) => {
  state = next;
  listeners.forEach((l) => l());
};

/** Every report on the backend, shared by the home screen and the archive so moving between them doesn't flash. */
export const reportsStore = {
  get: () => state,
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  async refresh() {
    set({ ...state, status: state.status === 'ready' ? 'ready' : 'loading' });
    try {
      set({ status: 'ready', reports: await listReports() });
    } catch {
      set({ ...state, status: 'error' });
    }
  },
  upsert(report: StoredReport) {
    set({ ...state, reports: [report, ...state.reports.filter((r) => r.id !== report.id)] });
  },
  drop(id: string) {
    set({ ...state, reports: state.reports.filter((r) => r.id !== id) });
  },
};
