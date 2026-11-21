import asyncio,copy,hashlib,html,io,json,logging,sys,uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import testing_detailed_037 as base
from research_service.detailed import private_parser_diagnostics
from research_service.storage import Store
from research_service import gptr
ROOT=base.ROOT
paths=list((ROOT/'research_service').glob('*.py'));before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
folder=ROOT/'tests'/('privacy-043-'+uuid.uuid4().hex[:8]);folder.mkdir()
with ThreadPoolExecutor(max_workers=2) as pool:details=list(pool.map(lambda args:base.case(folder,*args),[('success','success',7),('invalid','invalid',7),('kill','kill',7)]))
for item in details:
    d=Path(item['directory']);out=(d/'stdout-synthetic-only.txt').read_bytes();err=(d/'stderr-synthetic-only.txt').read_bytes();trace=base.readlines(d/'trace.jsonl')
    markers=['THREAD_STDOUT_PRIVATE_SENTINEL','THREAD_STDERR_PRIVATE_SENTINEL','THREAD_EXCEPTION_PRIVATE_SENTINEL','THREAD_LOG_PRIVATE_SENTINEL','PRIVATE_MODEL_RESPONSE_SENTINEL','PRIVATE_MODEL_ERROR_SENTINEL']
    base.check(item['name']+' actual thread and prebound logger zero diagnostic leakage',any(x['function']=='independent_thread_privacy_probe' for x in trace) and all(m.encode() not in out+err for m in markers),{'stdout_bytes':len(out),'stderr_bytes':len(err),'thread_probe_executed':any(x['function']=='independent_thread_privacy_probe' for x in trace)})
    if item['name']=='invalid':base.check('fixed safe failure marker retained once',err.count(b'detailed_subtopics_invalid_or_failed')==1 and item['result'].get('ok') is False,{'marker_count':err.count(b'detailed_subtopics_invalid_or_failed')})
stdout,stderr,threshold=sys.stdout,sys.stderr,logging.root.manager.disable
try:
    with private_parser_diagnostics():raise asyncio.CancelledError()
except asyncio.CancelledError:pass
base.check('cancellation restores stdout stderr logging threshold',sys.stdout is stdout and sys.stderr is stderr and logging.root.manager.disable==threshold)
killed=next(x for x in details if x['name']=='kill');store=Store(str(folder/'recovery.sqlite'));store.save(copy.deepcopy(base.task))
with patch.object(gptr,'LEDGERS',Path(killed['directory'])):store.recover()
recovered=store.get(base.task['task_id']);store.db.close();base.check('post-kill SQLite recovery remains unknown with display-only draft',recovered['status']=='waiting_for_input' and recovered['model_run']['status']=='unknown' and recovered.get('stage_draft')==killed['draft'] and recovered['report']=='')
after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
data=dict(role='testing',iteration=43,records=base.records,source_stable=before==after,hashes_before=before,hashes_after=after,report='reports/testing-043.html',release_verdict='not_ready',limits=['Actual original Detailed/Pydantic parser and executor-thread instrumentation; model HTTP mocked, source/embedding blocked','Injected thread stdout/stderr/old-stream logger.exception within actual Subtopics dispatch; checked both process outputs','Legitimate structured report/context output is not classified as diagnostic leakage; parser response/exception sentinels prohibited','037/039 original failures and037 interrupted fixture unchanged; no live source/model or primary DB'])
(ROOT/'reports/testing-043-evidence.json').write_text(json.dumps(dict(result=data,details=details),ensure_ascii=False,indent=2),encoding='utf-8')
(ROOT/'reports/testing-043.html').write_text('<!doctype html><meta charset="utf-8"><h1>Detailed日志P1独立复验</h1><p>复现：.venv/Scripts/python.exe tests/testing_privacy_043.py。实际parser线程、成功7次/失败2次/派发后取消恢复；失败open，原037/039记录保留。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'checks':len(base.records),'failures':[r for r in base.records if r['status']!='pass'],'stable':before==after},ensure_ascii=False))

