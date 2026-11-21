"""Synthetic offline author checks; no service/main DB/real file sources."""
import json,sqlite3,tempfile,threading,socket
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from research_service.clarification import ClarificationStore,Conflict,InvalidDraft
from pydantic import ValidationError

checks=[]
def ok(name, fn):
    fn();checks.append(name)
def rejected(fn, cls):
    try:fn()
    except cls:return
    raise AssertionError('Expected rejection')

class S:pass
with tempfile.TemporaryDirectory() as temp:
    s=S();s.db=sqlite3.connect(str(Path(temp)/'synthetic.sqlite'),check_same_thread=False);s.lock=threading.RLock()
    cs=ClarificationStore(s)
    old_connect=socket.socket.connect
    def deny(*a,**kw):raise AssertionError('Unexpected network')
    socket.socket.connect=deny
    try:
        raw='比较工具，必须离线，只要开源'
        req={'raw_request':raw,'origin':'codex_host','brief':{'query':'比较工具','hard_conditions':['必须离线','只要开源'],'sources':[]},'questions':[{'id':'q1','text':'用途？','reason':'决定调研范围'}],'assumptions':[{'id':'a1','text':'比较部署方案'}]}
        d=cs.create(req)
        assert d['status']=='needs_input'
        ambiguous=cs.create({'raw_request':'比较工具','origin':'codex_host','brief':{'query':'比较工具','sources':['bilibili']},'questions':[{'id':'q','text':'部署范围？','reason':'影响搜索'}]})
        answered=cs.update(ambiguous['draft_id'],{'expected_version':1,'answers':[{'id':'q','evidence':{'channel':'host_attested','reference':'ambiguous-user-turn','user_text':'不确定，请你给我比较'}}]})
        assert answered['status']=='needs_input' and answered['questions'][0]['answer']['resolution']=='needs_followup'
        checks.append('nonempty answer remains unresolved by default')
        ev={'channel':'host_attested','reference':'user-turn-2','user_text':'用于工业质检，接受部署方案比较'}
        start=lambda d,key:{'expected_version':d['version'],'brief_hash':d['brief_hash'],'idempotency_key':key,'basis':'explicit_current_card','evidence':ev}
        ok('unresolved blocked',lambda:rejected(lambda:cs.consume(d['draft_id'],start(d,'blocked')),InvalidDraft))
        brief=dict(d['brief']);brief['sources']=['bilibili'];brief['outline']=['技术路线','部署条件']
        d2=cs.update(d['draft_id'],{'expected_version':1,'brief':brief,'answers':[{'id':'q1','evidence':ev,'resolution':'resolved'}],'accept_assumptions':[{'id':'a1','evidence':ev,'resolution':'resolved'}]})
        assert d2['status']=='ready' and d2['brief']['hard_conditions']==['必须离线','只要开源'];checks.append('normal multiround ready, conditions preserved')
        ok('stale update 409',lambda:rejected(lambda:cs.update(d['draft_id'],{'expected_version':1}),Conflict))
        ok('stale confirmation 409',lambda:rejected(lambda:cs.consume(d['draft_id'],start(d,'old')),Conflict))
        weak=dict(d2['brief']);weak['hard_conditions']=['优先离线']
        ok('silent weakening rejected',lambda:rejected(lambda:cs.update(d['draft_id'],{'expected_version':2,'brief':weak}),InvalidDraft))
        d3=cs.update(d['draft_id'],{'expected_version':2,'condition_patches':[{'operation':'replace','condition_id':d2['conditions'][0]['id'],'text':'优先离线','evidence':ev}]})
        assert d3['conditions'][0]['original_text']=='必须离线' and cs.read(d['draft_id'],1)['brief']['hard_conditions'][0]=='必须离线';checks.append('explicit patch with immutable original/history')
        ok('boolean authorization rejected',lambda:rejected(lambda:cs.consume(d['draft_id'],dict(start(d3,'bad'),confirmed=True)),ValidationError))
        ok('unknown brief field rejected',lambda:rejected(lambda:cs.create(dict(req,brief=dict(req['brief'],paid=True))),ValidationError))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:cs.consume(d['draft_id'],start(d3,'same')),range(2)))
        assert results[0]['task_id']==results[1]['task_id'] and sum(x['newly_prepared'] for x in results)==1;checks.append('concurrent same-key start prepares once')
        ok('second start different key rejected',lambda:rejected(lambda:cs.consume(d['draft_id'],start(d3,'other')),Conflict))
        assert len(cs.pending_launches())==1 and results[0]['dispatch_allowed'] is False;checks.append('outbox only no dispatch')
        ok('ack outside transaction rejected',lambda:rejected(lambda:cs.mark_materialized_in_transaction(results[0]['launch_id']),Conflict))
        with s.lock:
            s.db.execute('BEGIN IMMEDIATE');cs.mark_materialized_in_transaction(results[0]['launch_id']);s.db.rollback()
        assert len(cs.pending_launches())==1;checks.append('outbox acknowledgement rollback atomic')
        clear=cs.create({'raw_request':'查离线工具','origin':'manual','brief':{'query':'查离线工具','sources':['bilibili']}})
        ce={'channel':'direct_ui','reference':'click-1','user_text':'查离线工具'}
        launched=cs.consume(clear['draft_id'],dict(start(clear,'clear'),basis='clear_original_request',evidence=ce))
        assert launched['authorization']['channel']=='direct_ui';checks.append('clear original request without ritual confirmation')
        assert 'service' not in __import__('sys').modules;checks.append('no service dispatch or network, synthetic DB only')
    finally:socket.socket.connect=old_connect;s.db.close()
print(json.dumps({'passed':checks,'count':len(checks),'live_model_calls':0,'live_source_calls':0},ensure_ascii=False,indent=2))
