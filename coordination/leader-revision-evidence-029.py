"""Offline: a refreshed same-ID document must not erase old cited evidence."""
import json, tempfile, socket
from pathlib import Path
from research_service.models import ResearchBrief, Revision
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.evidence import materialize
def denied(*a,**k):raise RuntimeError('No network permitted')
socket.create_connection=denied
socket.socket.connect=denied
socket.getaddrinfo=denied
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='research-history-probe-') as directory:
    store=Store(str(Path(directory)/'fixture.sqlite3'))
    task=store.create(ResearchBrief(query='synthetic revision traceability',sources=['web'],max_source_calls=0).model_dump())
    original={'document_id':'web:fixture','platform':'web','title':'Synthetic article','url':'https://example.com/article','read_depth':'page_text','description':'OLD_BODY_SENTINEL '+('older observed text '*50)}
    task['documents']=[original];materialize(task)
    old=next(e for e in task['evidence'] if e['locator']['field']=='description')
    task['report']='Earlier report cites '+old['evidence_id'];task['status']='completed';store.save(task)
    service=ResearchService(store)
    task=service.revise(task['task_id'],Revision(hard_conditions=['new condition']))
    # Simulated successful refresh from the adapter; no source request executed.
    task['documents'].append({**original,'description':'NEW_BODY_SENTINEL '+('new observed text '*50)})
    materialize(task);store.save(task);current=store.get(task['task_id'])
    result={'mode':'offline_actual_service_revision_and_materialize_simulated_refresh','revision_id':current['revision_id'],
            'prior_report_kept':old['evidence_id'] in current['revisions'][0]['report'],
            'old_quote_retained_anywhere_in_export':old['quote'] in json.dumps(current,ensure_ascii=False),
            'current_evidence_resolves_old_id':any(e['evidence_id']==old['evidence_id'] for e in current['evidence']),
            'revision_fields':list(current['revisions'][0]),'old_evidence_id':old['evidence_id'],'calls_reserved':current['calls_reserved']}
    store.db.close()
(root/'reports/leader-revision-evidence-029.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result))
