"""Own local fake app-server tree; no network or model provider access."""
import asyncio,json,os,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
MODE=sys.argv[1];DIRECTORY=Path(sys.argv[2]);SCRIPT=Path(__file__).resolve()
def record(name,**data):
    with (DIRECTORY/'events.jsonl').open('a',encoding='utf-8') as stream:stream.write(json.dumps({'event':name,'pid':os.getpid(),**data})+'\n')
if MODE=='--leaf':
    record('leaf_started')
    while True:
        (DIRECTORY/'heartbeat').write_text(str(time.time()),encoding='ascii')
        time.sleep(.1)
elif MODE=='--server':
    from research_service.codex_bridge import DISABLED_FEATURES
    record('server_started')
    for line in sys.stdin:
        item=json.loads(line);method=item.get('method');result={}
        if method=='config/read':result={'config':{'model_provider':'openai','forced_login_method':'chatgpt','web_search':'live','features':{k:False for k in DISABLED_FEATURES},'mcp_servers':{}}}
        elif method=='account/read':result={'account':{'type':'chatgpt'}}
        elif method=='thread/start':result={'thread':{'id':'fixture-thread'}}
        elif method=='mcpServerStatus/list':result={'data':[]}
        elif method=='turn/start':
            child=subprocess.Popen([sys.executable,str(SCRIPT),'--leaf',str(DIRECTORY)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            record('turn_dispatched',child_pid=child.pid)
            result={'turn':{'id':'fixture-turn'}}
        elif method=='turn/interrupt':record('turn_interrupted')
        if 'id' in item:
            print(json.dumps({'id':item['id'],'result':result}),flush=True)
            if method=='turn/start' and os.environ.get('PHASE1_TREE_MODE')=='normal':
                for _ in range(100):
                    if (DIRECTORY/'heartbeat').exists():break
                    time.sleep(.02)
                print(json.dumps({'method':'item/completed','params':{'threadId':'fixture-thread','item':{'type':'agentMessage','text':json.dumps({'text':'fixture completion'})}}}),flush=True)
                print(json.dumps({'method':'turn/completed','params':{'threadId':'fixture-thread','turn':{'id':'fixture-turn','status':'completed'}}}),flush=True)
elif MODE=='--worker':
    from unittest.mock import patch
    from offline_transport_guard import deny_external_network
    from research_service import native_worker,native_codex
    original=asyncio.create_subprocess_exec
    async def spawn(*args,**kwargs):
        if len(args)>1 and args[1]=='app-server':
            process=await original(sys.executable,str(SCRIPT),'--server',str(DIRECTORY),**kwargs)
            record('app_process_spawned',child_pid=process.pid)
            return process
        if args and args[0]=='taskkill':return await original(*args,**kwargs)
        raise AssertionError('Unexpected child process prohibited')
    async def version(binary):pass
    record('worker_started')
    attempts=[]
    from contextlib import nullcontext
    mode=os.environ.get('PHASE1_TREE_MODE','cancel')
    if mode!='cancel':
        async def transport_execute(request,event):
            async with native_codex.NativeCodex(event=event) as client:
                text=await client.complete('fixture-no-model','fixture request')
            event('report',markdown=text)
        native_worker.execute=transport_execute
    with deny_external_network(attempts),patch.object(native_codex,'executable',return_value=sys.executable),patch.object(native_codex,'verify_version',side_effect=version),patch('asyncio.create_subprocess_exec',side_effect=spawn),patch('research_service.owned_job.OwnedJob.attach',side_effect=RuntimeError('fixture_job_assignment_failed')) if mode=='bind_fail' else nullcontext():
        try:asyncio.run(native_worker.main())
        finally:record('worker_exiting',network_attempts=len(attempts))
else:raise SystemExit('invalid fixture mode')
