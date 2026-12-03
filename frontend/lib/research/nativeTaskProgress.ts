export function nativeTaskProgress(status: unknown, events: readonly unknown[]) {
  const leafIds = new Set<string>();
  const finishedLeaves = new Set<string>();
  let totalLeaves = 0;
  let firstRoundComplete = false;
  let phase = 0;
  let followup = false;

  for (const event of events) {
    if (!event || typeof event !== 'object') continue;
    const entry = event as Record<string, unknown>;
    const branchId = typeof entry.branch_id === 'string' ? entry.branch_id : '';
    switch (entry.event) {
      case 'research_branch_added':
        if (entry.origin === 'native_outline_leaf' && branchId) leafIds.add(branchId);
        break;
      case 'research_branch_progress':
        if (leafIds.has(branchId) && (entry.phase === 'completed' || entry.phase === 'no_evidence')) {
          finishedLeaves.add(branchId);
        }
        break;
      case 'leaf_research_started':
        if (typeof entry.leaf_count === 'number' && Number.isSafeInteger(entry.leaf_count) && entry.leaf_count >= 0) {
          totalLeaves = entry.leaf_count;
        }
        phase = Math.max(phase, 1);
        break;
      case 'leaf_research_completed':
        firstRoundComplete = true;
        break;
      case 'source_started':
      case 'native_web_search':
      case 'research_context_loaded':
        phase = Math.max(phase, 1);
        break;
      case 'leaf_followup_planned':
        followup = true;
        break;
      case 'gptr_write_started':
      case 'report':
        phase = 2;
        break;
    }
  }

  const statuses = ['queued', 'running', 'pausing', 'paused', 'cancelled', 'interrupted', 'failed', 'completed'];
  return {
    status: typeof status === 'string' && statuses.includes(status) ? status : 'unknown',
    phase,
    followup,
    totalLeaves,
    finishedLeaves: firstRoundComplete ? totalLeaves : Math.min(finishedLeaves.size, totalLeaves),
  };
}

export type NativeTaskProgressSummary = ReturnType<typeof nativeTaskProgress>;
export type SavedNativeTaskProgress = NativeTaskProgressSummary & {updated_at: string | null};
