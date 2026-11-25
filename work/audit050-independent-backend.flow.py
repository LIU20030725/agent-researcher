"""Additional independent draft/project/MCP boundaries, synthetic data only."""
import asyncio, json, os, sys, tempfile, uuid, hashlib
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from offline_transport_guard import deny_external_network

async def verify(a,m):
    from research_service.native_drafts import AgentUpdateNativeDraft
    from research_service.native_projects import SummaryInput, SummaryChild
    from research_service import native_chat as chat_module
    results=[]; held=[]
    def record(name,passed,**detail): results.append(dict(case=name,passed=bool(passed),**detail))
    async def fake_run(tid): held.append(tid)
    a.native.run=fake_run
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://testserver') as client:
        async def post(path,body,expected=None):
            r=await client.post('/api/native'+path,json=body)
            if expected is not None: assert r.status_code==expected,(path,r.status_code,r.text)
            return r
        async def via_mcp(fn,*args):
            captured=[]
            with patch.object(m,'request',lambda path,data=None: captured.append((path,data))): fn(*args)
            assert len(captured)==1
            path,data=captured[0]
            return await client.post(path,json=data)
        async def launch(draft,report,status='completed'):
            r=await post('/drafts/'+draft['draft_id']+'/start',dict(expected_version=draft['version'],expected_hash=draft['plan_hash'],idempotency_key=uuid.uuid4().hex,model='synthetic-no-model',confirmed=True),200)
            task=r.json(); await a.native.workers[task['task_id']]; a.native.workers.pop(task['task_id'])
            task=a.native.get(task['task_id']); task.update(status=status,report=report,sources=[{'url':'https://synthetic.invalid/evidence','title':'Fixture','content':'Synthetic immutable evidence','read_depth':'abstract'}]); a.native.save(task)
            return task
        root=(await post('/nodes',dict(title='Synthetic fixed project',plan={'query':'Fixed question','outline':['Initial'],'sources':['arxiv']}),201)).json()
        draft=root['draft']; root_id=root['node']['node_id']
        draft=(await post('/drafts/'+draft['draft_id']+'/update',dict(expected_version=draft['version'],actor='user',patch={'sources':['arxiv'],'hard_conditions':['Must retain H'],'exclusions':['Exclude E']}),200)).json()
        before=a.native_drafts.get(draft['draft_id'])
        response=await via_mcp(m.update_native_draft,draft['draft_id'],AgentUpdateNativeDraft(expected_version=draft['version'],patch={'sources':['web']}))
        record('mcp_agent_source_change_matches_api_manual_guard',response.status_code==409 and a.native_drafts.get(draft['draft_id'])==before,http_status=response.status_code)
        proposal={'reply':'Synthetic proposal','questions':[],'patch':{'sources':['web']}}
        class FakePlanner:
            def __init__(self,*args): pass
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
            async def complete(self,*args,**kwargs): return json.dumps(proposal)
        async def chat_turn(d):
            r=await post('/drafts/'+d['draft_id']+'/turns',dict(expected_version=d['version'],expected_hash=d['plan_hash'],idempotency_key=uuid.uuid4().hex,message='Synthetic change'),202)
            turn=r.json()
            worker=a.native_chat.workers.get(turn['turn_id'])
            if worker: await worker
            return a.native_chat.get(turn['turn_id'])
        with patch.object(chat_module,'api_configuration',return_value=({'model':'synthetic'},'synthetic-secret')):
            a.native_chat.client_factory=FakePlanner
            turn=await chat_turn(draft)
            record('api_planner_cannot_patch_manual_sources',turn['status']=='failed' and turn['error']=='invalid_model_response' and a.native_drafts.get(draft['draft_id'])==before,status=turn['status'])
            proposal['patch']={'outline_tree':[{'title':'Revised','children':[{'title':'Nested'}]}]}
            turn=await chat_turn(draft); draft=a.native_drafts.get(draft['draft_id'])
            record('planner_outline_creates_new_version_preserving_manual_controls',turn['status']=='completed' and draft['version']==before['version']+1 and draft['plan']['sources']==['arxiv'] and draft['plan']['hard_conditions']==['Must retain H'] and draft['plan']['outline']==['Revised'])
        parent=await launch(draft,'# Synthetic parent V1')
        frozen=json.loads(json.dumps(parent))
        bad_child=await post('/nodes',dict(title='Blocked child',parent_id=root_id,base_task_id=parent['task_id'],plan={'query':'Child','outline':['One'],'sources':['web']}))
        record('child_creation_cannot_override_inherited_manual_source',bad_child.status_code==409,http_status=bad_child.status_code)
        child=(await post('/nodes',dict(title='Synthetic child',parent_id=root_id,base_task_id=parent['task_id'],plan={'query':'Child','outline':['One']}),201)).json()
        child_task=await launch(child['draft'],'# Synthetic child V1')
        selection=[SummaryChild(node_id=child['node']['node_id'],task_id=child_task['task_id'])]
        bad_summary=await via_mcp(m.prepare_native_summary,root_id,SummaryInput(children=selection,confirmed=True,patch={'hard_conditions':[],'exclusions':[]}))
        record('mcp_summary_patch_cannot_remove_explicit_parent_constraints',bad_summary.status_code==409,http_status=bad_summary.status_code,actual_manual_fields=bad_summary.json().get('draft',{}).get('manual_fields'))
        summary=(await via_mcp(m.prepare_native_summary,root_id,SummaryInput(children=selection,confirmed=True))).json()['draft']
        summary_before=a.native_drafts.get(summary['draft_id'])
        changed=await via_mcp(m.update_native_draft,summary['draft_id'],AgentUpdateNativeDraft(expected_version=summary['version'],patch={'hard_conditions':[],'exclusions':[]}))
        record('summary_draft_retains_constraint_locks_for_later_agent_updates',changed.status_code==409,http_status=changed.status_code,inherited_manual_fields=summary_before['manual_fields'])
        # An unrelated edit to the original draft must not mutate a confirmed task or summary input.
        await post('/drafts/'+draft['draft_id']+'/update',dict(expected_version=draft['version'],actor='user',patch={'sources':['web']}),200)
        context=a.native_drafts.context_for(summary['draft_id'],summary['version'])
        record('post_confirmation_edit_preserves_task_and_summary_fixed_input',a.native.get(parent['task_id'])==frozen and context['inputs'][0]['task_id']==child_task['task_id'] and context['inputs'][0]['report']=='# Synthetic child V1')
        stopped=dict(child_task,status='failed'); a.native.save(stopped)
        continued=await post('/tasks/'+child_task['task_id']+'/continue',dict(idempotency_key=uuid.uuid4().hex,patch={'sources':['web']}))
        record('continuation_inherits_manual_source_guard',continued.status_code==409,http_status=continued.status_code)
        valid=(await post('/tasks/'+child_task['task_id']+'/continue',dict(idempotency_key=uuid.uuid4().hex),201)).json()['draft']
        changed_query=(await post('/drafts/'+valid['draft_id']+'/update',dict(expected_version=valid['version'],actor='agent',patch={'query':'Different question'}),200)).json()
        blocked_start=await post('/drafts/'+valid['draft_id']+'/start',dict(expected_version=changed_query['version'],expected_hash=changed_query['plan_hash'],idempotency_key=uuid.uuid4().hex,model='synthetic-no-model',confirmed=True))
        record('continuation_confirmation_rejects_changed_question',blocked_start.status_code==409,http_status=blocked_start.status_code)
        # Author verification of newly added project summary fields.
        card=(await post('/nodes',dict(title='State fixture',plan={'query':'State fixture','outline':['One'],'sources':['arxiv']}),201)).json()
        card_id=card['node']['node_id']
        record('project_without_task_has_exact_pending_draft',card['node']['latest_task'] is None and card['node']['pending_draft']['draft_id']==card['draft']['draft_id'])
        readable=await launch(card['draft'],'# Readable version')
        redo=(await post('/nodes/'+card_id+'/drafts',dict(base_task_id=readable['task_id']),201)).json()
        record('new_unconsumed_draft_is_pending',redo['node']['pending_draft']['draft_id']==redo['draft']['draft_id'])
        failed=await launch(redo['draft'],'',status='failed')
        node=a.native_projects.get(card_id)['node']
        record('latest_failed_task_does_not_erase_older_readable_or_invent_pending',node['latest_task']['task_id']==failed['task_id'] and node['latest_task']['status']=='failed' and node['latest_readable']['task_id']==readable['task_id'] and node['pending_draft'] is None)
        older=(await post('/nodes/'+card_id+'/drafts',dict(base_task_id=failed['task_id']),201)).json()['draft']
        newer=(await post('/nodes/'+card_id+'/drafts',dict(base_task_id=failed['task_id']),201)).json()['draft']
        newest=await launch(newer,'',status='cancelled')
        node=a.native_projects.get(card_id)['node']
        record('older_unconsumed_draft_cannot_hide_newer_cancelled_task',node['latest_task']['task_id']==newest['task_id'] and node['pending_draft'] is None)
        reserved=(await post('/nodes/'+card_id+'/drafts',dict(base_task_id=newest['task_id']),201)).json()['draft']
        from research_service.native_research import NativeConflict
        async def reject_start(*args,**kwargs): raise NativeConflict('Synthetic launch unavailable')
        with patch.object(a.native,'start',reject_start):
            await post('/drafts/'+reserved['draft_id']+'/start',dict(expected_version=reserved['version'],expected_hash=reserved['plan_hash'],idempotency_key=uuid.uuid4().hex,model='synthetic-no-model',confirmed=True),409)
        node=a.native_projects.get(card_id)['node']
        record('reserved_version_without_task_is_pending_not_latest_task',node['latest_task']['task_id']==newest['task_id'] and node['pending_draft']['draft_id']==reserved['draft_id'])
        user_change=await post('/drafts/'+summary['draft_id']+'/update',dict(expected_version=summary['version'],actor='user',patch={'hard_conditions':[],'exclusions':[]}),200)
        record('user_preview_can_explicitly_change_summary_constraints',user_change.json()['plan']['hard_conditions']==[] and user_change.json()['plan']['exclusions']==[])
    return results,len(held)

if __name__=='__main__':
    attempts=[]
    with tempfile.TemporaryDirectory(prefix='independent-flow050-') as temporary,patch.dict(os.environ,{'RESEARCH_DB':str(Path(temporary)/'isolated.sqlite')}),deny_external_network(attempts),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('No subprocess')):
        from research_service import app as a,mcp_server as m
        assert Path(a.store.path).parent==Path(temporary)
        try: rows,held=asyncio.run(verify(a,m))
        finally: a.store.db.close()
    names=('native_drafts.py','native_chat.py','native_projects.py','mcp_server.py','app.py')
    result=dict(results=rows,network_attempts=attempts,synthetic_held_launches=held,source_sha256={n:hashlib.sha256((ROOT/'research_service'/n).read_bytes()).hexdigest() for n in names},scope='actual ASGI + SQLite + MCP wrapper route capture; synthetic planner/held worker, not real MCP stdio or model')
    Path(__file__).with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2)); sys.exit(int(any(not row['passed'] for row in rows) or bool(attempts)))

