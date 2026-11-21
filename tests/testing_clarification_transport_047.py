"""Actual stdio -> loopback HTTP -> frozen ASGI/SQLite and original browser UI."""
import asyncio,hashlib,html,json,os,socket,subprocess,sys,time,traceback,uuid
from pathlib import Path
import testing_clarification_046 as h
from urllib.request import Request,build_opener,ProxyHandler
ROOT=h.ROOT;RUN=ROOT/'tests'/('clarification-047-run-'+uuid.uuid4().hex[:8]);h.RUN=RUN
checks=[];obs={};base=None
def request(path,data=None):
    with build_opener(ProxyHandler({})).open(Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'}),timeout=10) as r:return json.load(r)
def add(name):checks.append(dict(name=name,status='pass'))
async def stdio_case():
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    params=StdioServerParameters(command=sys.executable,args=[str(ROOT/'tests/testing_clarification_046.py'),'child','stdio',str(RUN/'stdio-unused.sqlite'),str(RUN/'stdio.jsonl'),base],env={**os.environ,'PYTHONUTF8':'1'},cwd=str(h.SNAP))
    with open(RUN/'stdio.stderr','w',encoding='utf-8') as err:
      async with stdio_client(params,errlog=err) as (read,write):
       async with ClientSession(read,write) as s:
        await s.initialize();listed=await s.list_tools();tools={t.name:t for t in listed.tools};obs['tools']=[t.model_dump(mode='json') for t in listed.tools]
        assert len(tools)==13
        for name,read_only,idem,world in [('create_clarification_draft',False,False,False),('get_clarification_draft',True,True,False),('update_clarification_draft',False,False,False),('start_confirmed_research',False,True,True)]:
            a=tools[name].annotations;assert(a.readOnlyHint,a.idempotentHint,a.openWorldHint)==(read_only,idem,world)
        add('real subprocess stdio initialization 13 tools typed schemas mutation annotations')
        async def call(name,args,error=False):
            r=await s.call_tool(name,args);assert bool(r.isError)==error,(name,r)
            if error:return r
            return json.loads(next(x.text for x in r.content if x.type=='text'))
        d=await call('create_clarification_draft',dict(draft=h.draft(True)));did=d['draft_id'];before=h.rows(RUN/'server.sqlite')
        assert (await call('get_clarification_draft',dict(draft_id=did)))['draft_id']==did
        assert (await call('get_clarification_draft',dict(draft_id=did,version=1)))['version']==1
        assert before==h.rows(RUN/'server.sqlite');add('stdio real HTTP create/get historical reads zero tasks dispatch and GET row mutations')
        count=len([x for x in h.events(RUN/'server.jsonl') if x['event']=='http'])
        for args in [dict(draft_id='../health'),dict(draft_id=did,version=True)]:await call('get_clarification_draft',args,True)
        for update in [dict(expected_version=True),dict(expected_version=1,extra=True)]:await call('update_clarification_draft',dict(draft_id=did,update=update),True)
        assert len([x for x in h.events(RUN/'server.jsonl') if x['event']=='http'])==count;add('stdio strict bool extra opaque ID rejects before HTTP')
        await call('start_confirmed_research',dict(draft_id=did,start=h.start(d)),True)
        d=await call('update_clarification_draft',dict(draft_id=did,update=dict(expected_version=1,answers=[dict(id='q',resolution='resolved',evidence=h.evidence('scope accepted'))],accept_assumptions=[dict(id='a',resolution='resolved',evidence=h.evidence('metadata accepted'))])))
        payload=dict(draft_id=did,start=h.start(d,'stdio'))
        first=await call('start_confirmed_research',payload);second=await call('start_confirmed_research',payload)
        assert first['task_id']==second['task_id'] and first['new_dispatch_claim'] and not second['new_dispatch_claim'];await asyncio.sleep(.1)
        workers=[x for x in h.events(RUN/'server.jsonl') if x['event']=='worker_spy'];assert len(workers)==1
        obs['stdio_task_id']=first['task_id'];add('stdio actual HTTP unresolved refusal then explicit update fixed ID duplicate start one worker spy')
def main():
    global base
    RUN.mkdir();sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close();assert port not in (8765,8766);base='http://127.0.0.1:'+str(port)
    p,e=h.launch('server',RUN/'server.sqlite','server',port)
    try:
        for i in range(200):
            try:obs['health']=request('/health');break
            except Exception:
                if p.poll() is not None:raise AssertionError('server exited '+(RUN/'server.stderr').read_text())
                time.sleep(.1)
        else:raise AssertionError('server readiness timeout')
        try:asyncio.run(stdio_case())
        except Exception as ex:checks.append(dict(name='stdio integration batch',status='fail',error=str(ex),traceback=traceback.format_exc()))
        d=request('/api/clarifications',h.draft(True));obs['ui_draft_id']=d['draft_id']
        uiout=ROOT/'reports/testing-047-ui-evidence.json'
        proc=subprocess.run(['node',str(ROOT/'tests/testing_clarification_ui_047.cjs'),base,d['draft_id'],str(uiout)],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=180)
        obs['browser_exit']=proc.returncode;obs['browser_stdout']=proc.stdout;obs['browser_stderr']=proc.stderr
        if uiout.exists():
            ui=json.loads(uiout.read_text(encoding='utf-8'));checks.extend(ui['checks']);obs['ui']=ui
        else:checks.append(dict(name='browser completion',status='fail',error=proc.stderr))
        all_events=h.events(e);obs['server_events']=all_events
        ui_workers=[x for x in all_events if x['event']=='worker_spy' and x['task_id']!=obs.get('stdio_task_id')]
        assert len(ui_workers)==1,ui_workers
        final=request('/api/clarifications/'+d['draft_id']);assert final['task_id']==ui_workers[0]['task_id'];assert final['authorization']['channel']=='direct_ui';add('UI actual SQLite fixed task and exactly one worker spy independently confirmed server-side')
        before=h.rows(RUN/'server.sqlite');request('/api/clarifications/'+d['draft_id']);request('/api/clarifications/'+d['draft_id']+'?version=1');request('/api/research/'+final['task_id']);assert h.rows(RUN/'server.sqlite')==before;add('actual loopback HTTP current historical task GET preserve all persisted rows')
        assert not [x for x in all_events if x['event'].startswith('blocked')];add('server no attempted external DNS/network calls')
    except Exception as ex:checks.append(dict(name='transport integration batch',status='fail',error=str(ex),traceback=traceback.format_exc()))
    finally:h.stop(p)
    snapshot=json.loads((h.SNAP/'snapshot.json').read_text());snapshot['unchanged']=all(h.digest((h.SNAP/k).read_bytes())==v for k,v in snapshot['hashes'].items())
    data=dict(role='testing',iteration=47,snapshot=snapshot,checks=checks,observations=obs,runtime_dir=str(RUN),base=base,limits=['Actual stdio subprocess uses frozen MCP module with BASE redirected only to isolated random-port Uvicorn; not cached installed plugin or dynamic host discovery','Actual original pinned HTML/scripts and frozen extension served unchanged; browser POST Origin mapped to configured fixed origin solely for isolated random port','Actual service/SQLite and durable enqueue; only worker run replaced by spy, no source/model semantic execution or real conversation attestation','046 separately covers process ownership and crash recovery; author tests not included'])
    s=json.dumps(data,ensure_ascii=False,indent=2);(ROOT/'reports/testing-047-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-047.html').write_text('<!doctype html><meta charset="utf-8"><h1>047 澄清真实stdio/ASGI/原版UI独立验收</h1><p>复现：.venv/Scripts/python.exe tests/testing_clarification_transport_047.py。先按046准备固定归档。仅合成数据库、随机loopback端口、worker spy。预期和实际结果如下，失败保留open。</p><img style="max-width:100%" src="testing-047-ui-ready.png"><img style="max-width:100%" src="testing-047-ui-task.png"><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');print(json.dumps(dict(checks=checks,runtime_dir=str(RUN)),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
