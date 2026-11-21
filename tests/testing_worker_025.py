import asyncio,copy,hashlib,html,json,os,tempfile
from pathlib import Path
from unittest.mock import patch
import testing_worker_020 as base
from research_service import gptr
ROOT=base.ROOT
async def resume(directory):
    task=base.make_task();prior=copy.deepcopy(task);task['revision_id']=2
    prior.update(report='fallback must not win',model_run={'status':'success'})
    original='# Saved report\r\n中文 exact bytes\n'
    ledger=directory/('a'*32+'-2.jsonl');audit=directory/'audit.jsonl'
    (directory/('a'*32+'-1.report.json')).write_text(json.dumps(dict(schema_version=1,report=original,assessment_complete=False)),encoding='utf-8')
    old=directory/('a'*32+'-1.jsonl');old.write_text('{"index":1,"status":"unknown","input_bytes_reserved":123}\n');old_bytes=old.read_bytes()
    create=asyncio.create_subprocess_exec
    async def launch(*args,**kw):
        kw['env'].update(PYTHONPATH=str(ROOT/'tests/assessment_worker_harness'),TEST_LEDGER=str(ledger),TEST_AUDIT=str(audit),TEST_MODE='success')
        return await create(*args,**kw)
    with patch.object(gptr,'LEDGERS',directory),patch.object(asyncio,'create_subprocess_exec',launch):
        result=await gptr.synthesize(task,(dict(base.CONFIG,max_model_calls=1),'TEST_ONLY'),assessment_only=True,prior_task=prior)
    calls=[json.loads(s) for s in audit.read_text().splitlines()]
    base.check('assessment-only preserves report and uses one assessment dispatch',result.get('report')==original and result.get('engine')=='saved_report' and len(calls)==1 and calls[0]['assessment'] and calls[0]['durable_unknown_before_dispatch'],result)
    base.check('assessment-only records source revision and preserves old unknown',result.get('assessment_run',{}).get('source_revision')==1 and result['assessment_run'].get('mode')=='assessment_only' and old.read_bytes()==old_bytes,calls)
    return result
if __name__=='__main__':
    paths=[ROOT/'research_service'/n for n in ('gptr.py','gptr_worker.py','assessment.py')]
    before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    details=[]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        d=Path(td)
        for mode,budget in [('success',4),('invalid',4),('budget2',2),('kill_assessment',4)]:
            details.append(base.execute(d,mode,budget))
        (d/'resume').mkdir();details.append(asyncio.run(resume(d/'resume')))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=25,records=base.records,source_stable=before==after,source_hashes_before=before,source_hashes_after=after,report='reports/testing-025.html',release_verdict='not_ready',limits=['Real subprocess, mocked model only; socket/DNS denied by harness','Worker only: service resume persistence and actual retrieval coverage remain unverified','Tavily two-permit issue remains open in testing-024'])
    (ROOT/'reports/testing-025-evidence.json').write_text(json.dumps(dict(result=data,details=details),ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/testing-025.html').write_text('<!doctype html><meta charset="utf-8"><h1>Worker释放后复验</h1><p>复现：.venv/Scripts/python.exe tests/testing_worker_025.py。真实子进程假模型，非live。预期/实际逐项见下；失败为open，成功仅限当前稳定快照。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2))
