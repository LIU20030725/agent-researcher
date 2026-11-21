"""Real -m worker protocol with actual installed GPTR and fully fake model transport."""
import asyncio, hashlib, html, json, os, subprocess, sys, tempfile, time
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch,AsyncMock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from research_service import gptr
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief

CONFIG=dict(base_url='https://model.test.invalid/v1',model='fixture-only-model',api_key_env='TEST_ONLY_FAKE_KEY',max_model_calls=4,max_output_tokens=256,max_total_input_bytes=100000)
DOC=dict(document_id='fixture:one',platform='fixture',original_id='one',url='https://example.invalid/evidence',title='SAVED_EVIDENCE_SENTINEL',description='Recorded test abstract. No model or network inference.',read_depth='abstract')
BRIEF=ResearchBrief(query='Compare fixture industrial inspection',hard_conditions=['local deployment'],generate_report=True,bilibili_backend='cli').model_dump()
records=[]

def audit(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []

def child_env(path,mode='normal'):
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP')}
    env.update(PYTHONPATH=str(ROOT/'tests/gptr_harness'),PYTHONIOENCODING='utf-8',RESEARCH_WORKER_KEY='TEST_ONLY_NOT_A_REAL_KEY',TEST_GPTR_AUDIT=str(path),TEST_GPTR_MODE=mode)
    return env

def normal_protocol(tmp):
    path=tmp/'normal.jsonl'
    p=subprocess.run([sys.executable,'-m','research_service.gptr_worker'],input=json.dumps({'brief':BRIEF,'documents':[DOC],'model':CONFIG,'ledger_path':str(tmp/'normal-ledger.jsonl')}).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=ROOT,env=child_env(path),timeout=60)
    try: result=json.loads(p.stdout.decode('utf-8'))
    except Exception: result={'invalid_stdout':p.stdout.decode('utf-8',errors='replace')[:500]}
    dispatch=audit(path)
    passed=p.returncode==0 and result.get('ok') is True and bool(result.get('model_ledger')) and any(r['has_saved_document'] for r in dispatch)
    records.append(dict(name='real -m worker canonical retriever + evidence context',status='pass' if passed else 'fail',expected='valid JSON, ok=true, nonempty ledger, saved evidence visible to model stub',actual={'exit_code':p.returncode,'result':result,'fake_dispatches':dispatch},severity='P1'))
    # Only deterministic test text; no real credentials/config inherited.
    (ROOT/'reports/testing-007-worker-stderr.txt').write_text(p.stderr.decode('utf-8',errors='replace'),encoding='utf-8')

async def terminated_protocol(tmp,mode):
    path=tmp/(mode+'.jsonl')
    store=Store(str(tmp/(mode+'.sqlite')))
    service=ResearchService(store)
    service.source.search=AsyncMock(return_value=[DOC.copy()]);service.source.fetch=AsyncMock(return_value=DOC.copy())
    real_spawn=asyncio.create_subprocess_exec
    real_wait_for=asyncio.wait_for
    async def spawn(*args,**kwargs):
        kwargs['env']=child_env(path,'hang')
        return await real_spawn(*args,**kwargs)
    async def wait_for(awaitable,timeout):
        if mode!='timeout' or timeout!=240: return await real_wait_for(awaitable,timeout)
        running=asyncio.ensure_future(awaitable)
        # Trigger timeout only after fake model dispatch, so unknown cost is meaningful.
        for _ in range(800):
            if path.exists():
                running.cancel()
                try: await running
                except asyncio.CancelledError: pass
                raise asyncio.TimeoutError()
            if running.done(): return await running
            await asyncio.sleep(.05)
        return await real_wait_for(running,1)
    try:
        with patch.object(gptr,'LEDGERS',tmp/'ledgers'),patch.object(gptr,'model_config',return_value=(CONFIG,'TEST_ONLY_NOT_A_REAL_KEY')),patch('research_service.service.model_config',return_value=(CONFIG,'TEST_ONLY_NOT_A_REAL_KEY')),patch('research_service.gptr.asyncio.create_subprocess_exec',new=spawn),patch('research_service.gptr.asyncio.wait_for',new=wait_for):
            task=service.create(ResearchBrief(**BRIEF))
            worker=service.workers[task['task_id']]
            for _ in range(800):
                if path.exists() or worker.done():break
                await asyncio.sleep(.05)
            if mode=='cancel': got=await service.cancel(task['task_id'])
            else:
                await real_wait_for(worker,10)
                got=store.get(task['task_id'])
        model_run=got.get('model_run',{})
        ledger=model_run.get('ledger',[])
        reservation=model_run.get('budget_reserved') or model_run.get('reservation') or model_run.get('reserved_budget')
        # Evidence includes full model_run to review schema changes, not only this check.
        retained=bool(ledger) and any(item.get('status')=='unknown' and item.get('input_bytes_reserved',0)>0 and item.get('output_tokens_reserved',0)>0 for item in ledger) and isinstance(reservation,dict) and reservation.get('max_calls',0)>0 and reservation.get('max_total_output_tokens',0)>0
        verdict='blocked' if not audit(path) else 'pass' if retained and model_run.get('status')!='running' else 'fail'
        records.append(dict(name='real worker '+mode+' after fake dispatch retains unknown budget',status=verdict,expected='after dispatch: terminate worker, persist unknown outcome with nonzero reserved budget/ledger; never leave model running',actual={'task_status':got['status'],'model_run':model_run,'fake_dispatches':audit(path)},severity='P0'))
    finally:
        for tid in list(service.workers):await service.cancel(tid)
        store.db.close()

if __name__=='__main__':
    hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    with tempfile.TemporaryDirectory(prefix='gptr-test-') as tmp:
        try: normal_protocol(Path(tmp))
        except Exception as e: records.append(dict(name='normal protocol harness',status='blocked',actual=type(e).__name__+': '+str(e)))
        for mode in ('cancel','timeout'):
            try: asyncio.run(terminated_protocol(Path(tmp),mode))
            except Exception as e: records.append(dict(name=mode+' protocol harness',status='blocked',actual=type(e).__name__+': '+str(e)))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    data=dict(role='testing',iteration=7,updated_at=datetime.now(timezone.utc).isoformat(),report='reports/testing-007.html',release_verdict='not_ready',source_hashes=hashes,source_hashes_after=after,source_stable=hashes==after,records=records,real_model_calls=0,real_network_allowed=False,transport='actual subprocess and installed GPTResearcher; fake httpx model response; external socket/DNS denied; Windows internal socketpair bootstrap only exempted',initial_attempt_correction={'verdict':'blocked / precondition unmet, NOT reproduced product ledger loss','fake_dispatches':0,'model_status':'unconfigured','cause':'service imported model_config alias was not patched; broad socket guard also blocked Windows asyncio internal socketpair','corrected':'patch service model_config and allow only socket._fallback_socketpair internal loopback; all external sockets remain denied','preserved_source_hashes':{'gptr.py':'67e3428ae66f6e58c558ef3dad0d489c6c47de61ea59264ecaae66218bb59219','gptr_worker.py':'3bc5feda97eb569ea715ed87432019ac15894e0cf81bbf3f889d62f58a34b328'},'acceptance':'fake dispatch must exist AND persisted unknown ledger has positive input/output reservation AND reserved total budget positive'})
    (ROOT/'reports/testing-007-evidence.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 007</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>GPTR真实子进程协议与中断预算</h1><p>复现：.venv/Scripts/python.exe tests/testing_gptr_007.py。执行真实 python -m research_service.gptr_worker、已安装GPTResearcher及entrypoint，测试sitecustomize仅替换模型HTTP响应并禁止socket/DNS，不调用真实模型。取消/超时在假模型派发标记出现后触发，不把派发前失败误当未知费用。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><p>本报告不能证明真实模型生成质量或付费计量准确。P0中断账本问题必须保留未知和保守预算，不允许以无返回当零调用。失败项open，blocked仅表示测试未触达目标。未修改应用源码。</p></html>'
    (ROOT/'reports/testing-007.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2))
