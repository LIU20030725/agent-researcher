// Additive, task-view-only integration into the actual upstream static frontend.
// The original source tree and style sheets remain unmodified.
document.addEventListener('DOMContentLoaded', () => {
  const id = new URLSearchParams(location.search).get('task_id');
  const output = document.getElementById('output');
  if (!id) {
    const notice = document.createElement('p');
    notice.textContent = 'M0 preview: original GPT Researcher UI. Model research is not configured. Open a Codex task link to view collected sources.';
    document.getElementById('researchForm').prepend(notice);
    document.getElementById('researchForm').addEventListener('submit', event => {
      event.preventDefault(); event.stopImmediatePropagation();
      output.textContent = 'Original backend research is pending model/free-source configuration; no paid fallback was called.';
    }, true);
    return;
  }
  document.getElementById('submitButton').disabled = true;
  async function refresh() {
    try {
      const response = await fetch('/api/research/' + encodeURIComponent(id));
      if (!response.ok) throw new Error('Task unavailable');
      const task = await response.json();
      document.getElementById('task').value = task.brief.query;
      output.replaceChildren();
      const status = document.createElement('p');
      status.textContent = `${task.task_id} · revision ${task.revision_id} · ${task.status}`;
      output.append(status);
      for (const run of task.source_runs) {
        const line = document.createElement('p');
        line.textContent = `${run.platform} / ${run.operation || 'source'}: ${run.status} (${run.result_count})`;
        output.append(line);
      }
      const report = document.getElementById('reportContainer');
      report.replaceChildren();
      const summary = document.createElement('pre');
      summary.style.whiteSpace = 'pre-wrap';
      summary.textContent = task.report || 'Collecting source metadata…';
      report.append(summary);
      for (const doc of task.documents) {
        const p = document.createElement('p');
        const a = document.createElement('a');
        a.textContent = doc.title;
        a.href = doc.url;
        a.target = '_blank'; a.rel = 'noopener noreferrer';
        p.append(a, document.createTextNode(` · ${doc.read_depth}${doc.platform === 'bilibili' ? ' · subtitles: ' + doc.subtitle_status : ''}`));
        report.append(p);
      }
      if (['queued', 'running'].includes(task.status)) setTimeout(refresh, 1000);
    } catch (error) { output.textContent = 'Unable to read task. Refresh to retry.'; }
  }
  refresh();
});
