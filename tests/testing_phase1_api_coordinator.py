"""Isolated SQLite launch contract, credential transport and legacy idempotency."""
import asyncio,hashlib,html,json,sys,tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
from research_service.storage import Store
from research_service.native_research import NativeResearch,NativePlan,NativeStart,NativeConflict,plan_hash
SECRET='fixture-sensitive-credential-51832'
CONFIG={'base_url':'https://fixture.invalid/v1','model':'fixture-model','max_output_tokens':512}
checks=[];network=[]
class Process:
    def __init__(self):self.stdin=self;self.stdout=self;self.written=b'';self.returncode=None;self.rows=iter([{'event':'report','markdown':'# Fixture report'}])
    def write(self,data):self.written+=data
    async def drain(self):pass
    def close(self):pass
    async def readline(self):
        try:return (json.dumps(next(self.rows))+'\n').encode()
        except StopIteration:return b''
    async def wait(self):self.returncode=0;return 0
async def case(mode):
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)/'isolated.sqlite';store=Store(str(path));calls=[];child=Process();config=dict(CONFIG)
        async def spawn(*args,**kwargs):calls.append((args,kwargs));return child
        service=NativeResearch(store,spawn=spawn)
        plan=service.create_plan(NativePlan(query='fixture',outline=['Overview'],sources=['web']))
        request=NativeStart(expected_hash=plan['plan_hash'],idempotency_key='c'*32,model='fixture-model',provider='api',confirmed=True)
        try:
            with patch('research_service.native_api.api_configuration',side_effect=lambda:(dict(config),SECRET)):
                if mode=='legacy_replay':
                    request.provider='codex'
                    legacy={'task_id':'d'*32,'plan_id':plan['plan_id'],'plan_hash':plan['plan_hash'],'model':'fixture-model','engine':'gpt_researcher_native_codex','status':'completed','report':'legacy preserved','launch_fingerprint':plan_hash({'plan_id':plan['plan_id'],'hash':plan['plan_hash'],'model':'fixture-model'})}
                    encoded=json.dumps(legacy)
                    store.db.execute('INSERT INTO native_tasks VALUES (?,?,?)',(legacy['task_id'],request.idempotency_key,encoded));store.db.commit()
                    assert await service.start(plan['plan_id'],request)==legacy
                    for bad in (request.model_copy(update={'provider':'api'}),request.model_copy(update={'model':'other'})):
                        try:await service.start(plan['plan_id'],bad)
                        except NativeConflict:pass
                        else:raise AssertionError('legacy conflict accepted')
                    assert store.db.execute('SELECT data FROM native_tasks').fetchone()[0]==encoded
                    assert not calls and not service.workers
                    return
                task=await service.start(plan['plan_id'],request)
                assert SECRET not in json.dumps(task)
                if mode=='configuration_changed_before_spawn':config['base_url']='https://changed.invalid/v1'
                await asyncio.gather(*list(service.workers.values()))
                result=service.get(task['task_id'])
                assert SECRET not in json.dumps(result)
                assert SECRET.encode() not in path.read_bytes()
                if mode=='configuration_changed_before_spawn':
                    assert result['status']=='failed' and not calls
                    return
                assert result['status']=='completed' and len(calls)==1
                payload=json.loads(child.written)
                assert payload['api_secret']==SECRET and payload['api_config']==CONFIG and payload['provider']=='api'
                assert SECRET not in json.dumps(calls)
                again=await service.start(plan['plan_id'],request);assert again['task_id']==task['task_id'] and len(calls)==1
                config['max_output_tokens']=256
                try:await service.start(plan['plan_id'],request)
                except NativeConflict:pass
                else:raise AssertionError('changed API configuration reused key')
        finally:
            for task in list(service.workers.values()):task.cancel()
            await asyncio.gather(*list(service.workers.values()),return_exceptions=True)
            store.db.close()
async def main():
    for mode in ('credential_stdin_only','configuration_changed_before_spawn','legacy_replay'):
        try:await case(mode);checks.append({'name':mode,'status':'pass'})
        except BaseException as e:checks.append({'name':mode,'status':'fail','error':str(e).replace(SECRET,'[redacted]')})
with deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('real process forbidden')):asyncio.run(main())
result={'scope':'actual coordinator and temporary SQLite; mock configuration credential and child; no real service/model/credential access','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'research_service/native_research.py').read_bytes()).hexdigest()}
out=ROOT/'reports/testing-phase1-api-coordinator'
out.with_suffix('.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>API launch and legacy replay</h1><pre>'+html.escape(json.dumps(result,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))
