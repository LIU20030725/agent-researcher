import type {NativeTaskProgressSummary} from '@/lib/research/nativeTaskProgress';

const stages = ['准备方案', '收集资料', '撰写报告'];
const statusLabels: Record<string, string> = {
  queued: '等待启动',
  pausing: '正在暂停',
  paused: '已暂停',
  cancelled: '已停止',
  interrupted: '已中断',
  failed: '调研失败',
  completed: '调研完成',
};

export default function NativeTaskProgress({status, phase, followup, totalLeaves, finishedLeaves}: NativeTaskProgressSummary) {
  const complete = status === 'completed';
  const active = status === 'running';
  const label = statusLabels[status] ?? (followup && phase === 1 ? '正在补充取证' : stages[phase]);
  const hasCounts = phase === 1 && totalLeaves > 0 && !followup;

  return <section aria-label="调研进度" className="mb-3 max-w-md">
    <div role="status" className="mb-1.5 flex flex-wrap items-center justify-between gap-x-3 text-xs">
      <span className="font-medium text-ink">{label}</span>
      {hasCounts && <span className="tabular-nums text-ink/65">首轮取证 {finishedLeaves}/{totalLeaves} 个小节</span>}
    </div>
    <div className="grid grid-cols-3 gap-1" aria-hidden="true">
      {stages.map((stage, index) => <div key={stage} className="relative h-1.5 overflow-hidden rounded-full bg-ink/10">
        {(complete || index < phase) && <span className="absolute inset-0 bg-rubric"/>}
        {!complete && index === phase && status !== 'queued' && (hasCounts
          ? <span className="absolute inset-y-0 left-0 bg-rubric/70" style={{width: `${finishedLeaves / totalLeaves * 100}%`}}/>
          : <span className={'absolute inset-0 bg-rubric/40 ' + (active ? 'motion-safe:animate-pulse' : '')}/>)}
      </div>)}
    </div>
  </section>;
}
