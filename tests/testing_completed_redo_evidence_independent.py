"""Three focused offline checks for completed-report evidence-only revision."""
import asyncio
import copy
import json
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from offline_transport_guard import deny_external_network
from research_service.native_research import NativeResearch,NativeConflict,plan_hash
from research_service.native_drafts import NativeDrafts,StartNativeDraft,UpdateNativeDraft
from research_service.native_projects import NativeProjects,NodeInput,RedoInput
from research_service.native_recovery import pack_saved_evidence
from research_service.storage import Store


def packing():
    sources=[{'url':'https://example.org/known','title':'已存页面','read_depth':'page_text',
              'content':'中文关节😊'*3000,'content_truncated':True},
             {'url':'https://example.org/unknown','title':'未知范围','content':'UTF8日本語🙂'*3000}]
    full=pack_saved_evidence(sources)
    assert full['context_bytes']==len(full['text'].encode('utf-8'))<=200000
    assert full['context_truncated'] is False
    assert all(source['content'] in full['text'] for source in sources)
    first,second=full['inventory']
    assert first['has_content'] is True and first['source_content_truncated'] is True
    assert first['context_excerpt_truncated'] is False
    assert second['source_content_truncated']=='unknown' and second['read_depth']=='unknown'
    clipped=pack_saved_evidence(sources,max_bytes=5000)
    assert clipped['context_bytes']==len(clipped['text'].encode('utf-8'))<=5000
    assert clipped['context_truncated'] is True and '\ufffd' not in clipped['text']
    assert clipped['text'].encode('utf-8').decode('utf-8')==clipped['text']
    assert all(item['has_content'] and item['context_retained_characters']>0 and item['context_excerpt_truncated'] for item in clipped['inventory'])
    assert clipped['inventory'][0]['source_content_truncated'] is True
    assert clipped['inventory'][1]['source_content_truncated']=='unknown'
    assert all(item['context_retained_bytes']<=item['saved_bytes'] for item in clipped['inventory'])
    return 'UTF8 budget and full-body packing: original truncation/unknown preserved independently from context clipping'


async def completed_redo():
    with tempfile.TemporaryDirectory(prefix='completed-redo-independent-') as directory:
        store=Store(str(Path(directory)/'isolated.sqlite'))
        native=NativeResearch(store);drafts=NativeDrafts(native);projects=NativeProjects(drafts)
        dispatches=[]
        async def held(task_id):dispatches.append(task_id);await asyncio.Event().wait()
        native.run=held
        try:
            root=projects.create(NodeInput(title='证据校核版',plan={'query':'机器人关节电机','outline_tree':[{'title':'行业概览','children':[{'title':'商用比较'}]}],
                'sources':['web'],'report_type':'deep','date_from':'2021-11-29','date_to':'2026-11-29'}))
            draft=drafts.update(root['draft']['draft_id'],UpdateNativeDraft(expected_version=1,actor='user',patch={
                'sources':['web'],'report_type':'deep','date_from':'2021-11-29','date_to':'2026-11-29'}))
            task=await drafts.start(draft['draft_id'],StartNativeDraft(expected_version=draft['version'],expected_hash=draft['plan_hash'],
                idempotency_key=uuid.uuid4().hex,model='fixture',confirmed=True))
            await asyncio.sleep(0);await native.cancel(task['task_id'])
            original=native.get(task['task_id']);original.update(status='completed',report='# 旧报告\nOLD_REPORT_MUST_REMAIN',sources=[
                {'url':'https://example.org/vendor','title':'正式产品正文','platform':'web','read_depth':'page_text',
                 'content':'BEGIN_SOURCE\n'+'其他产品内容 '*180+'\nHEBI_SPRING_EVIDENCE_AT_TAIL: smart series-elastic actuator.','content_truncated':False},
                {'url':'https://example.org/hardware','title':'硬件文档','platform':'web','read_depth':'text_excerpt',
                 'content':'DOCUMENT_BODY_END: thermal and torque specifications.','content_truncated':True}])
            native.save(original);frozen=copy.deepcopy(native.get(task['task_id']))
            options={'mode':'reuse_first','source_urls':[s['url'] for s in original['sources']],'supplemental_queries':[]}
            before=len(dispatches)
            result=projects.redo(root['node']['node_id'],RedoInput(base_task_id=original['task_id'],retrieval=options))
            revised=result['draft'];context=drafts.context_for(revised['draft_id'],revised['version'])
            assert revised['launch'] is None and len(dispatches)==before
            assert native.get(original['task_id'])==frozen
            assert revised['plan']==draft['plan'] and revised['manual_fields']==draft['manual_fields']
            assert context['inputs'][0]['report']=='' and context['inputs'][0]['sources']==original['sources']
            assert context['retrieval']==options
            assert revised['plan_hash']==plan_hash({'plan':revised['plan'],'context_hash':plan_hash(context)})
            versions=projects.get(root['node']['node_id'])['versions'];assert len(versions)==1
            try:
                await drafts.start(revised['draft_id'],StartNativeDraft(expected_version=revised['version'],expected_hash='0'*64,
                    idempotency_key=uuid.uuid4().hex,model='fixture',confirmed=True))
            except NativeConflict:pass
            else:raise AssertionError('Wrong-hash redo dispatched')
            new=await drafts.start(revised['draft_id'],StartNativeDraft(expected_version=revised['version'],expected_hash=revised['plan_hash'],
                idempotency_key=uuid.uuid4().hex,model='fixture',confirmed=True))
            assert new['task_id']!=original['task_id'] and new['research_context']==context
            assert new['model_calls']==new['source_calls']==0 and new['report']==''
            assert native.get(original['task_id'])==frozen
            assert len(projects.get(root['node']['node_id'])['versions'])==2
            return context
        finally:
            for task_id in list(native.workers):await native.cancel(task_id)
            store.db.close()


async def writer(context):
    from research_service.native_worker import execute
    from testing_phase1_worker import Client,ctx
    ctx.clear();ctx.update(mode='web_dynamic',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
    calls=[]
    class EvidenceWriter(Client):
        async def complete(self,model,prompt,search=False):
            assert search is False,'Completed redo performed a search'
            assert 'Write a research report in ' in prompt,'Completed redo added a planning turn'
            calls.append(prompt)
            normalized=prompt.replace('\\"','"')
            assert 'HEBI_SPRING_EVIDENCE_AT_TAIL' in prompt and 'DOCUMENT_BODY_END' in prompt
            assert 'OLD_REPORT_MUST_REMAIN' not in prompt,'Prior report became evidence'
            assert '"has_content":true' in normalized and '"source_content_truncated":true' in normalized
            assert '"source_content_truncated":false' in normalized and '"context_excerpt_truncated":false' in normalized
            return '# 行业概览\n## 商用比较\n[产品](https://example.org/vendor)与[硬件](https://example.org/hardware)。'
    class NoSource:
        async def fetch(self,*_):raise AssertionError('Unexpected source fetch')
        async def request(self,*_):raise AssertionError('Unexpected source query')
    def event(name,**fields):ctx['events'].append({'event':name,**fields})
    result=await execute({'model':'fixture','plan':{'query':'机器人关节电机','sources':['web'],'outline':['行业概览'],
        'outline_tree':[{'title':'行业概览','children':[{'title':'商用比较'}]}],'report_type':'deep'},
        'research_context':context,'context_hash':plan_hash(context)},event,client_factory=EvidenceWriter,web_factory=NoSource,arxiv_factory=NoSource)
    assert len(calls)==1 and result['report'] and len(result['sources'])==2
    selections=[e for e in ctx['events'] if e['event']=='shared_evidence_selected']
    assert selections and all(e['selection_mode']=='explicit_saved_evidence' and e['selected_sources']==2 for e in selections)
    assert all(e['context_truncated'] is False and e['context_bytes']<=e['context_byte_limit'] for e in selections)
    assert not any(e['event']=='source_started' for e in ctx['events'])
    return 'actual GPTR writer receives every selected body including tail evidence, one write call and zero source/search/planning calls'


async def main():
    checks=[packing()]
    context=await completed_redo()
    checks.append('completed redo creates a hash-bound unlaunched draft; explicit start makes a separate version while old report/manual scope remain unchanged')
    checks.append(await writer(context))
    return checks


if __name__=='__main__':
    attempts=[]
    with deny_external_network(attempts),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('process prohibited')):
        checks=asyncio.run(asyncio.wait_for(main(),30))
    assert not attempts
    print(json.dumps({'scope':'three focused independent offline boundaries, actual SQLite/GPTR with external model mocked; not live quality or UI acceptance',
        'passed':checks,'network_attempts':attempts},ensure_ascii=False,indent=2))
