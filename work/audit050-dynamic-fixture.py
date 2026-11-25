"""Isolated audit050 synthetic UI fixture; never a real research result."""
import asyncio, json, os, sys, time, socket, uuid, threading
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/'work/audit050-dynamic.sqlite3'
MANIFEST=ROOT/'work/audit050-dynamic-manifest.json'
MARK='隔离验收050'
def deny(*a,**k): raise RuntimeError('audit050_external_network_denied')
def guard():
    original_connect=socket.socket.connect; original_pair=socket.socketpair
    local=threading.local()
    def connect(sock,address):
        if getattr(local,'internal_pair',False) and address[0] in ('127.0.0.1','::1'): return original_connect(sock,address)
        return deny()
    def pair(*args,**kwargs):
        local.internal_pair=True
        try: return original_pair(*args,**kwargs)
        finally: local.internal_pair=False
    socket.socket.connect=connect; socket.socket.connect_ex=deny; socket.getaddrinfo=deny; socket.socketpair=pair

def report(title):
    return f'''# {MARK} {title}

此报告全部为本地合成夹具，不是真实研究；模型与来源网络请求均为零。

## 重复标题

第一节合成结论。[本地证据](https://example.org/audit050/evidence)

| 项目 | 结果 |
| --- | --- |
| 模型真实调用 | 0 |
| 来源真实调用 | 0 |

## 重复标题

第二节用于检验独立目录锚点与滚动定位。

```research-diagram
{{"title": "隔离验收050 合成结构图（非真实研究）", "kind": "flow", "nodes": [{{"id": "A", "label": "合成输入"}}, {{"id": "B", "label": "本地事件"}}, {{"id": "C", "label": "隔离报告"}}], "edges": [{{"from": "A", "to": "B"}}, {{"from": "B", "to": "C"}}], "source_urls": ["https://example.org/audit050/evidence"]}}
```

## 限制

没有外网研究，没有验证真实模型、搜索质量或账单。'''

def worker():
    guard()
    sys.path.insert(0,str(ROOT))
    from research_service.native_dispatch import read_control
    request=json.loads(sys.stdin.readline()); query=request['plan']['query']
    assert MARK in query
    control=Path(os.environ['RESEARCH_NATIVE_CONTROL_FILE']); cancel=Path(os.environ['RESEARCH_NATIVE_CANCEL_FILE'])
    delay=float(os.environ.get('AUDIT050_STEP_SECONDS','6'))
    def emit(event,**fields): print(json.dumps(dict(event=event,fixture=True,**fields),ensure_ascii=False),flush=True)
    previous=None
    def tick(seconds):
        nonlocal previous
        elapsed=0
        while elapsed<seconds:
            if cancel.exists(): sys.exit(0)
            state=json.loads(read_control(control)) if control.exists() else {'seq':0,'paused':False}
            if state['seq']!=previous:
                previous=state['seq']
                emit('paused' if state['paused'] else 'dispatch_resumed',control_seq=previous,inflight_operations={'model':0,'source':0})
            time.sleep(.1)
            if not state['paused']: elapsed+=.1
    emit('fixture_guard',external_network=False,real_model_calls=0,real_source_calls=0)
    emit('research_branch_added',branch_id='audit050-root',parent_branch_id=None,question=query,origin='root')
    tick(delay)
    emit('research_branch_added',branch_id='audit050-child',parent_branch_id='audit050-root',question=MARK+' 合成分支',origin='gptr_detailed_subtopic')
    emit('research_branch_progress',branch_id='audit050-child',phase='searching')
    tick(delay)
    emit('source_started',branch_id='audit050-child',platform='web',operation='search',query=MARK+' 合成来源事件（非请求）')
    emit('source',branch_id='audit050-child',source={'platform':'web','url':'https://example.org/audit050/evidence','title':MARK+' 本地合成证据','content':'本地构造的示例文字。未读取公网。','read_depth':'text_excerpt','document_id':'audit050-document','image_candidates':[{'asset_id':'a'*64,'document_id':'audit050-document','source_url':'https://example.org/audit050/evidence','url':'http://127.0.0.1:8775/audit050/image.png','alt':'隔离验收050 本地候选（安全过滤预期不展示）'}]})
    tick(delay)
    emit('model_started',branch_id='audit050-child',provider='fixture',model=MARK+' 合成模型事件（非调用）')
    emit('research_branch_progress',branch_id='audit050-child',phase='organizing')
    tick(delay)
    emit('research_branch_progress',branch_id='audit050-child',phase='writing')
    tick(delay)
    emit('research_branch_fragment',branch_id='audit050-child',question=MARK+' 合成分支',markdown=report('部分成果'),validation='pending_final_report',final_report=False)
    tick(delay)
    if '失败' in query:
        emit('failed',error='audit050_synthetic_failure_after_fragment'); return
    emit('research_branch_progress',branch_id='audit050-child',phase='completed')
    emit('report',markdown=report(query))

def application():
    os.environ['RESEARCH_DB']=str(DB)
    sys.path.insert(0,str(ROOT))
    guard()
    import research_service.app as a
    assert Path(a.store.path).resolve()==DB.resolve()
    processes=[]
    async def spawn(*args,**kwargs):
        assert args[1:]==('-m','research_service.native_worker')
        process=await asyncio.create_subprocess_exec(sys.executable,str(Path(__file__).resolve()),'worker',**kwargs)
        processes.append(process)
        return process
    a.native.spawn=spawn
    from fastapi.responses import JSONResponse,PlainTextResponse
    @a.app.middleware('http')
    async def restrict(request,call_next):
        path=request.url.path
        if path=='/api/codex/status': return JSONResponse({'authenticated':True,'auth_mode':'chatgpt','fixture':True,'models':[{'id':'audit050-fixture','display_name':'隔离验收050 本地合成（无模型调用）'}]})
        if path=='/api/native/api-status': return JSONResponse({'credential_present':False,'fixture':True})
        if request.method!='GET' and (not path.startswith('/api/native/') or any(x in path for x in ('/turns','report-turns','/images','/patent'))):
            return JSONResponse({'detail':'隔离验收050禁止真实派发入口'},403)
        if request.method!='GET':
            raw=await request.body()
            if b'"provider"' in raw and json.loads(raw).get('provider')=='api': return JSONResponse({'detail':'fixture requires codex label; no API configuration'},403)
        return await call_next(request)
    @a.app.get('/audit050/identity')
    def identity(): return {'marker':'audit050-dynamic-synthetic-only','database':str(DB),'real_dispatch_enabled':False,'workers':list(a.native.workers),'worker_processes':[{'pid':p.pid,'returncode':p.returncode} for p in processes],'step_seconds':6}
    @a.app.get('/audit050/evidence')
    def evidence(): return PlainTextResponse(MARK+' 本地合成证据，无外网请求。')
    return a

async def prepare(a):
    from research_service.native_projects import NodeInput,CategoryInput,RedoInput
    from research_service.native_drafts import StartNativeDraft
    def node(title,**kw): return a.native_projects.create(NodeInput(title=MARK+' '+title,plan={'query':MARK+' '+title,'outline':['重复标题','限制'],'sources':['web'],'report_type':'detailed_report'},**kw))
    async def saved(item):
        d=item['draft']; req=StartNativeDraft(expected_version=d['version'],expected_hash=d['plan_hash'],idempotency_key=uuid.uuid4().hex,model='audit050-fixture',confirmed=True)
        t=await a.native_drafts.start(d['draft_id'],req)
        same=await a.native_drafts.start(d['draft_id'],req); assert same['task_id']==t['task_id']
        await a.native.workers[t['task_id']]
        t=a.native.get(t['task_id']); assert t['status']=='completed',t
        assert any(e['event']=='research_branch_fragment' for e in t['events'])
        return t
    category=a.native_projects.category(CategoryInput(title=MARK+' 独立合成场景'))
    root=node('已保存根报告',category_id=category['category_id']); rt=await saved(root)
    child=node('已保存子报告',parent_id=root['node']['node_id'],base_task_id=rt['task_id']); ct=await saved(child)
    redo=a.native_projects.redo(child['node']['node_id'],RedoInput(base_task_id=ct['task_id'])); second=await saved(redo)
    scenarios=[]
    for name in ['完成与暂停恢复','取消并保留部分成果','失败与部分成果']:
        item=node(name,parent_id=root['node']['node_id'],base_task_id=rt['task_id'])
        scenarios.append({'name':name,'node_id':item['node']['node_id'],'draft_id':item['draft']['draft_id'],'url':'http://127.0.0.1:3100/native/drafts/'+item['draft']['draft_id']})
    result={'label':MARK,'db':str(DB),'service_started':False,'real_model_requests':0,'real_source_requests':0,'network_guard':'socket connect/connect_ex/getaddrinfo denied in parent and worker','synthetic_activity_counters':'model_calls/source_calls are emitted fixture counts, NOT real calls','root_id':root['node']['node_id'],'root_url':'http://127.0.0.1:3100/native/projects/'+root['node']['node_id'],'child_id':child['node']['node_id'],'saved_tasks':[rt['task_id'],ct['task_id'],second['task_id']],'scenarios':scenarios}
    MANIFEST.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='worker': worker()
    elif mode=='prepare':
        if DB.exists(): raise SystemExit('Refusing to overwrite existing audit050 fixture database')
        os.environ['AUDIT050_STEP_SECONDS']='0.1'
        a=application(); asyncio.run(prepare(a)); a.store.db.close()
    elif mode=='serve':
        assert DB.exists() and MANIFEST.exists(), 'Run prepare first'
        os.environ['AUDIT050_STEP_SECONDS']='6'
        a=application()
        import uvicorn
        uvicorn.run(a.app,host='127.0.0.1',port=8775,access_log=True)
    else: raise SystemExit('prepare | serve | worker')
