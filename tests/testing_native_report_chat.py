"""Report questions: isolated SQLite and mocked model boundary, no source requests."""
import asyncio
import copy
import json
from pathlib import Path
import sys
import tempfile
import uuid
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from offline_transport_guard import deny_external_network
from research_service.storage import Store
from research_service.native_research import NativeResearch, NativeConflict
from research_service import native_report_chat as module
from research_service.native_report_chat import NativeReportChat, ReportChatRequest, report_hash
from pydantic import ValidationError


async def main():
    calls=[];replies=[];gates=[]
    class FakeAPI:
        def __init__(self, config, secret, event): self.event=event
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def complete(self,model,prompt,search=False):
            assert search is False
            calls.append(prompt)
            self.event('model_started',model=model,provider='api')
            response=replies.pop(0)
            if gates:
                try: await gates.pop(0).wait()
                except asyncio.CancelledError: pass  # late response may not overwrite cancellation
            return response
    def good():
        return json.dumps({'answer':'Saved report explanation','evidence':['Saved finding'],'inferences':['This interpretation remains uncertain'],'references':['s1']})
    async def finish(chat,turn):
        worker=chat.workers.get(turn['turn_id'])
        if worker: await worker
        return chat.get(turn['turn_id'])
    def conflict(fn):
        try: fn()
        except NativeConflict: return
        raise AssertionError('Expected conflict')
    with tempfile.TemporaryDirectory() as tmp:
        store=Store(Path(tmp)/'isolated.sqlite3');native=NativeResearch(store)
        base={'task_id':'a'*32,'provider':'api','status':'completed','report':'Saved report content','sources':[{'url':'https://example.org/paper','title':'Original paper','content':'Only the saved abstract','read_depth':'abstract'}],'events':[{'event':'original'}],'counts':{'models':1}}
        def insert(task):
            with store.db: store.db.execute('INSERT INTO native_tasks VALUES (?,?,?)',(task['task_id'],uuid.uuid4().hex,json.dumps(task)))
        insert(base)
        codex={**base,'task_id':'b'*32};codex.pop('provider');insert(codex)
        other={**base,'task_id':'c'*32};insert(other)
        chat=NativeReportChat(native,FakeAPI)
        original=native.get(base['task_id'])
        def request(**changes):
            return ReportChatRequest(**{'expected_report_hash':report_hash(base['report']),'idempotency_key':uuid.uuid4().hex,'message':'Explain the conclusion',**changes})
        assert not chat.list(codex['task_id'])['available']
        conflict(lambda:chat.create(codex['task_id'],request()))
        conflict(lambda:chat.create(base['task_id'],request(expected_report_hash='0'*64)))
        assert calls==[]
        with patch.object(module,'api_configuration',return_value=({'model':'fixture','max_output_tokens':512},'unused-secret')):
            replies.append(good());req=request();turn=chat.create(base['task_id'],req)
            duplicate=chat.create(base['task_id'],req)
            assert duplicate['turn_id']==turn['turn_id']
            conflict(lambda:chat.create(other['task_id'],req))
            done=await finish(chat,turn)
            assert done['status']=='completed',done
            assert len(calls)==1 and done['answer']['references']==[{'source_id':'s1','title':'Original paper','url':'https://example.org/paper','read_depth':'abstract'}]
            assert 'Only the saved abstract' in calls[0] and 'inferences' in calls[0]
            assert native.get(base['task_id'])==original
            # Malformed/extra-action/foreign reference/unsafe text cannot become output or actions.
            bads=['{invalid',json.dumps({'answer':'x','action':'start_research'}),json.dumps({'answer':'x','references':['s99']}),json.dumps({'answer':'See https://evil.example/credential'}),json.dumps({'answer':'<script>alert(1)</script>'})]
            for bad in bads:
                replies.append(bad)
                result=await finish(chat,chat.create(base['task_id'],request()))
                assert result['status']=='failed' and result['error']=='invalid_model_response' and result['answer'] is None,result
            assert native.get(base['task_id'])==original
            # Freeze task/report/source content at acceptance, even if the saved task later changes.
            replies.append(good());gate=asyncio.Event();gates.append(gate)
            turn=chat.create(base['task_id'],request())
            await asyncio.sleep(0)
            changed=copy.deepcopy(original);changed['report']='Later report';changed['sources'][0]['content']='Later source'
            native.save(changed)
            gate.set();done=await finish(chat,turn)
            assert done['snapshot']['report']==base['report'] and done['snapshot']['sources'][0]['content']=='Only the saved abstract'
            assert native.get(base['task_id'])['report']=='Later report'
            native.save(copy.deepcopy(original))
            # Cancellation wins a deliberately late successful model reply.
            replies.append(good());gates.append(asyncio.Event());turn=chat.create(base['task_id'],request())
            await asyncio.sleep(0)
            cancelled=await chat.cancel(turn['turn_id'])
            done=await finish(chat,turn)
            assert cancelled['status']==done['status']=='cancelled' and done['answer'] is None and done['outcome_unknown']
            # Restart marks old queued/running work unknown without consuming a model request.
            before=len(calls)
            pending=copy.deepcopy(done);pending.update(turn_id=uuid.uuid4().hex,status='running',answer=None)
            with store.db:store.db.execute('INSERT INTO native_report_chat_turns VALUES (?,?,?,?)',(pending['turn_id'],uuid.uuid4().hex,base['task_id'],json.dumps(pending)))
            reopened=NativeReportChat(native,FakeAPI);reopened.recover()
            assert reopened.get(pending['turn_id'])['status']=='interrupted' and len(calls)==before
            assert reopened.list(base['task_id'])['report_hash']==report_hash(base['report'])
            # Context budgets expose truncation and never promote metadata to full text.
            large={**base,'task_id':'d'*32,'status':'failed','report':'R'*80001,'sources':[{'url':'https://example.org/a','title':'Metadata','read_depth':'metadata','content':'C'*5000}]};insert(large)
            replies.append(good());row=await finish(chat,chat.create(large['task_id'],request(expected_report_hash=report_hash(large['report']))))
            assert row['context']['report_truncated'] and row['context']['sources_truncated'] and row['context']['report_partial']
            assert row['answer']['references'][0]['read_depth']=='metadata'
        store.db.close()
    print('PASS: API-only, immutable snapshots, idempotency, strict output/reference schema, cancellation, restart no replay, truthful bounded context; zero real model/source requests.')

if __name__=='__main__':
    attempts=[]
    with deny_external_network(attempts): asyncio.run(main())
    assert attempts==[],attempts
