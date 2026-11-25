"""One offline ASGI workbench journey; synthetic reports and held research tasks."""
import asyncio
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid
from unittest.mock import patch
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from offline_transport_guard import deny_external_network


async def verify(a):
    from research_service import native_chat, native_report_chat, native_api
    dispatched=[];model_calls=[];responses=[]
    async def held(task_id):
        dispatched.append(task_id)
        await asyncio.Event().wait()
    a.native.run=held
    class Model:
        def __init__(self,config,secret,event): self.event=event
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def complete(self,model,prompt,search=False):
            assert search is False
            model_calls.append(prompt)
            self.event('model_started',provider='api',model=model)
            return json.dumps(responses.pop(0),ensure_ascii=False)
    config=({'base_url':'https://fixture.invalid/v1','model':'fixture-model','max_output_tokens':512},'synthetic-secret')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://testserver') as client:
        async def get(path):
            r=await client.get('/api/native'+path);assert r.status_code==200,(path,r.status_code,r.text);return r.json()
        async def post(path,body,status=200):
            r=await client.post('/api/native'+path,json=body);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
        async def start(draft):
            body={'expected_version':draft['version'],'expected_hash':draft['plan_hash'],'idempotency_key':uuid.uuid4().hex,'provider':'api','model':'fixture-model','confirmed':True}
            task=await post('/drafts/'+draft['draft_id']+'/start',body)
            again=await post('/drafts/'+draft['draft_id']+'/start',body)
            assert again['task_id']==task['task_id']
            return task
        async def synthesize(task,report,status='completed'):
            await asyncio.sleep(0)
            await a.native.cancel(task['task_id'])
            task=a.native.get(task['task_id'])
            task.update(status=status,report=report,sources=[{'platform':'web','url':'https://example.org/saved-fixture','title':'Synthetic saved evidence','content':'Tactile sensor saved fixture content.','read_depth':'text_excerpt','content_truncated':True}])
            a.native.save(task);return task
        with patch.object(native_chat,'NativeAPI',Model),patch.object(native_report_chat,'NativeAPI',Model),patch.object(native_chat,'api_configuration',return_value=config),patch.object(native_report_chat,'api_configuration',return_value=config),patch.object(native_api,'api_configuration',return_value=config):
            cat=await post('/categories',{'title':'Workbench fixture'},201)
            root=await post('/nodes',{'title':'Root fixture','category_id':cat['category_id']},201)
            draft=root['draft'];root_id=root['node']['node_id']
            responses.append({'reply':'Draft prepared','questions':[],'patch':{'query':'Tactile sensor fixture investigation','outline_tree':[{'title':'Overview','children':[{'title':'Comparison','children':[]}]}]}})
            turn=await post('/drafts/'+draft['draft_id']+'/turns',{'expected_version':draft['version'],'expected_hash':draft['plan_hash'],'idempotency_key':uuid.uuid4().hex,'message':'Prepare the fixture outline'},202)
            worker=a.native_chat.workers.get(turn['turn_id'])
            if worker: await worker
            assert (await get('/turns/'+turn['turn_id']))['status']=='completed'
            draft=await get('/drafts/'+draft['draft_id'])
            assert draft['plan']['outline']==['Overview'] and not draft['plan']['sources']
            draft=await post('/drafts/'+draft['draft_id']+'/update',{'expected_version':draft['version'],'actor':'user','patch':{'sources':['arxiv'],'region':'China','report_type':'research_report'}})
            assert 'sources' in draft['manual_fields']
            parent=await synthesize(await start(draft),'# Synthetic parent\nSaved root report.')
            parent_snapshot=copy.deepcopy(parent)
            child=await post('/nodes',{'title':'Child fixture','parent_id':root_id,'base_task_id':parent['task_id']},201)
            child_id=child['node']['node_id'];draft=child['draft']
            assert draft['plan']['outline']==[] and draft['plan']['query']=='' and draft['plan']['sources']==['arxiv']
            draft=await post('/drafts/'+draft['draft_id']+'/update',{'expected_version':draft['version'],'actor':'agent','patch':{'query':'Child tactile materials','outline':['Materials']}})
            child_task=await synthesize(await start(draft),'# Synthetic child\nChild finding.')
            redo=await post('/nodes/'+child_id+'/drafts',{'base_task_id':child_task['task_id']},201)
            retry_task=await synthesize(await start(redo['draft']),'# Partial synthetic retry','failed')
            detail=await get('/nodes/'+child_id)
            assert len(detail['versions'])==2
            summary=await post('/nodes/'+root_id+'/summaries',{'children':[{'node_id':child_id,'task_id':child_task['task_id']}],'confirmed':True},201)
            summary_task=await start(summary['draft'])
            assert summary_task['research_context']['inputs'][0]['report']==child_task['report']
            assert summary_task['research_context']['inputs'][0]['task_id']==child_task['task_id']
            assert a.native.get(parent['task_id'])==parent_snapshot
            inventory=await get('/tasks/'+child_task['task_id']+'/report-turns')
            assert inventory['available'] and len(inventory['report_hash'])==64
            responses.append({'answer':'Saved child finding explained.','evidence':['Saved source is an excerpt.'],'inferences':['Interpretation remains limited.'],'references':['s1']})
            question={'expected_report_hash':inventory['report_hash'],'idempotency_key':uuid.uuid4().hex,'message':'Explain this conclusion'}
            turn=await post('/tasks/'+child_task['task_id']+'/report-turns',question,202)
            same=await post('/tasks/'+child_task['task_id']+'/report-turns',question,202)
            assert same['turn_id']==turn['turn_id']
            worker=a.native_report_chat.workers.get(turn['turn_id'])
            if worker: await worker
            answered=await get('/report-turns/'+turn['turn_id'])
            assert answered['status']=='completed' and answered['answer']['references'][0]['url']==child_task['sources'][0]['url']
            assert len((await get('/tasks/'+child_task['task_id']+'/report-turns'))['turns'])==1
            assert (await post('/report-turns/'+turn['turn_id']+'/cancel',{}))['status']=='completed'
            await post('/tasks/'+child_task['task_id']+'/report-turns',{**question,'idempotency_key':uuid.uuid4().hex,'expected_report_hash':'0'*64},409)
            cont_key={'idempotency_key':uuid.uuid4().hex}
            continued=await post('/tasks/'+retry_task['task_id']+'/continue',cont_key,201)
            assert (await post('/tasks/'+retry_task['task_id']+'/continue',cont_key,201))['draft']['draft_id']==continued['draft']['draft_id']
            assert continued['continuation']['unknown_requests_replayed'] is False and continued['continuation']['provider']=='api'
            resumed=await start(continued['draft'])
            assert resumed['previous_task_id']==retry_task['task_id'] and resumed['report']==''
            assert a.native.get(retry_task['task_id'])==retry_task
            await post('/nodes/'+child_id+'/update',{'favorite':True})
            await post('/nodes/'+child_id+'/open',{})
            assert (await get('/library?favorites=true'))['nodes'][0]['node_id']==child_id
            assert (await get('/library?recent=true'))['nodes'][0]['node_id']==child_id
            assert (await get('/library?q=Child'))['nodes'][0]['path'][0]['node_id']==root_id
            assert len((await get('/nodes/'+root_id+'/tree'))['nodes'])==2
            library=await get('/library')
            assert len(library['nodes'])==1 and library['categories'][0]['root_count']==1
            assert a.native.get(parent['task_id'])==parent_snapshot and a.native.get(child_task['task_id'])==child_task
            # Historical same-plan tasks are explicitly imported by task identity, never guessed.
            legacy_tasks=[]
            for number in range(2):
                legacy=copy.deepcopy(child_task)
                legacy.update(task_id=uuid.uuid4().hex,report='Historical standalone report '+str(number))
                legacy.pop('node_id',None);legacy.pop('node_version',None)
                with a.store.db:
                    a.store.db.execute('INSERT INTO native_tasks VALUES (?,?,?)',(legacy['task_id'],uuid.uuid4().hex,json.dumps(legacy)))
                legacy_tasks.append(legacy)
                assert 'node' not in await get('/tasks/'+legacy['task_id'])
            imported=await post('/nodes',{'title':'Explicit legacy imports'},201)
            import_id=imported['node']['node_id']
            for legacy in legacy_tasks:
                view=await post('/nodes/'+import_id+'/import',{'task_id':legacy['task_id']})
            assert [v['task_id'] for v in view['versions']]==[t['task_id'] for t in legacy_tasks]
            again=await post('/nodes/'+import_id+'/import',{'task_id':legacy_tasks[0]['task_id']})
            assert len(again['versions'])==2
            await post('/nodes/'+root_id+'/import',{'task_id':legacy_tasks[0]['task_id']},409)
            for legacy in legacy_tasks: assert a.native.get(legacy['task_id'])==legacy
            assert len(model_calls)==2 and len(dispatched)==5,(len(model_calls),len(dispatched))
            for task_id in list(a.native.workers): await a.native.cancel(task_id)
    return {'held_research_tasks':len(dispatched),'asgi_fake_model_calls':len(model_calls),'real_source_requests':0,'real_subprocesses':0}



async def saved_summary_without_platforms():
    from research_service.native_research import plan_hash
    from research_service.native_worker import execute
    from testing_phase1_worker import Client, ctx
    url='https://example.org/saved-summary-only'
    ctx.clear();ctx.update(mode='web_dynamic',prompts=[],searches=[],read_urls=[],successful_urls=[url],arxiv=[],unhandled=[],events=[])
    context={'kind':'summary','inputs':[{'node_id':'1'*32,'node_version':1,'task_id':'2'*32,'plan_id':'3'*32,'status':'completed','report':'PRIOR_SYNTHETIC_REPORT_NOT_SOURCE','sources':[{'url':url,'title':'Saved tactile evidence','platform':'web','read_depth':'text_excerpt','content':'SAVED_ONLY_TACTILE_BODY','content_truncated':True}]}]}
    def forbidden(*args,**kwargs):raise AssertionError('Unavailable source must not be constructed or called')
    def event(name,**fields):ctx['events'].append({'event':name,**fields})
    result=await execute({'plan':{'query':'Tactile sensor fixture investigation','outline':['Overview','Comparison'],'sources':['cnipa']},'model':'fixture-model','research_context':context,'context_hash':plan_hash(context)},event,client_factory=Client,web_factory=forbidden,arxiv_factory=forbidden,github_factory=forbidden,openalex_factory=forbidden,google_patents_factory=forbidden,ops_factory=forbidden,x_factory=forbidden,youtube_factory=forbidden,mediacrawler_factory=forbidden)
    assert 'SAVED_ONLY_TACTILE_BODY' in ctx['write_prompt']
    assert 'PRIOR_SYNTHETIC_REPORT_NOT_SOURCE' in ctx['write_prompt'] and 'not an original evidence source' in ctx['write_prompt']
    assert result['sources'][0]['url']==url and result['sources'][0]['reused_from'][0]['task_id']=='2'*32
    assert not ctx['searches'] and not ctx['read_urls'] and not ctx['unhandled']
    assert not any(e['event']=='source_started' for e in ctx['events'])
    assert any(e['event']=='saved_context_only' for e in ctx['events'])
    return {'passed':True,'fake_model_calls':len(ctx['prompts'])}


def main():
    attempts=[]
    with tempfile.TemporaryDirectory(prefix='native-workbench-offline-') as tmp,patch.dict(os.environ,{'RESEARCH_DB':str(Path(tmp)/'isolated.sqlite')}),deny_external_network(attempts),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('No subprocess in workbench fixture')):
        from research_service import app as a
        assert Path(a.store.path).parent==Path(tmp)
        try:
            result=asyncio.run(verify(a));result['saved_summary_without_platforms']=asyncio.run(saved_summary_without_platforms());assert attempts==[]
            print(json.dumps({'scope':'ASGI/SQLite protocol integration only; synthetic reports, not semantic research acceptance',**result,'network_attempts':attempts},indent=2))
        finally:a.store.db.close()
if __name__=='__main__':main()
