"""User-selected patent HTML import and immutable draft contexts; offline only."""
import asyncio
import base64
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
from research_service.native_patent_import import NativePatentImports,AddPatentImport,RemovePatentImport
from research_service.native_drafts import CreateNativeDraft,DraftPlan,UpdateNativeDraft,StartNativeDraft
from research_service.native_research import NativeConflict
from research_service.native_patent_routes import PatentPageError


async def verify(a):
    imports=NativePatentImports(a.native_drafts)
    dispatch=[]
    async def held(task_id):dispatch.append(task_id);await asyncio.Event().wait()
    a.native.run=held
    def create():return a.native_drafts.create(CreateNativeDraft(plan=DraftPlan(query='Patent material fixture',outline=['Claims'],sources=['wipo','espacenet'])))
    html='<html><title>Patent fixture</title><meta name="docId" content="WO123456"><meta name="citation_patent_number" content="WO2020123456A1"><meta name="citation_title" content="Synthetic patent"><section id="abstract">Saved abstract only.</section><section id="claims">1. Saved claim.</section><script>RAW_SECRET_NOT_STORED</script><img src="http://127.0.0.1/track"></html>'
    def req(draft,**changes):return AddPatentImport(**{'expected_version':draft['version'],'expected_hash':draft['plan_hash'],'idempotency_key':uuid.uuid4().hex,'platform':'wipo','official_url':'https://patentscope.wipo.int/search/en/detail.jsf?docId=WO123456','expected_publication':'WO2020123456A1','html_base64':base64.b64encode(html.encode()).decode(),'provided_by_user':True,**changes})
    draft=create();before=copy.deepcopy(draft);request=req(draft)
    attached=imports.add(draft['draft_id'],request)
    assert attached['version']==2 and attached['plan_hash']!=draft['plan_hash'] and len(attached['provided_materials'])==1
    assert 'provided_sources' not in attached and 'Saved claim' not in json.dumps(attached)
    material=attached['provided_materials'][0]
    assert material['read_depth']=='claims' and material['usable_body'] and not material['online_verified']
    assert imports.add(draft['draft_id'],request)['version']==2
    other=create()
    try:imports.add(other['draft_id'],request)
    except NativeConflict:pass
    else:raise AssertionError('cross-draft idempotency accepted')
    try:imports.add(draft['draft_id'],req(draft))
    except NativeConflict:pass
    else:raise AssertionError('stale version accepted')
    updated=a.native_drafts.update(draft['draft_id'],UpdateNativeDraft(expected_version=2,actor='agent',patch={'purpose':'Explain saved material'}))
    assert updated['provided_materials']==attached['provided_materials']
    try:a.native_drafts.update(draft['draft_id'],UpdateNativeDraft(expected_version=3,actor='user',patch={'sources':['arxiv']}))
    except NativeConflict:pass
    else:raise AssertionError('attached platform silently deselected')
    launch=StartNativeDraft(expected_version=updated['version'],expected_hash=updated['plan_hash'],idempotency_key=uuid.uuid4().hex,model='fixture',confirmed=True)
    task=await a.native_drafts.start(draft['draft_id'],launch)
    frozen=copy.deepcopy(task['research_context'])
    source=frozen['inputs'][0]['sources'][0]
    assert source['provenance']=='user_provided_publication_not_live_verified' and source['read_depth']=='claims'
    assert source['html_sha256']==material['html_sha256'] and source['extracted_sha256']==material['extracted_sha256']
    assert task['plan_hash']==updated['plan_hash']
    removed=imports.remove(draft['draft_id'],material['import_id'],RemovePatentImport(expected_version=updated['version'],expected_hash=updated['plan_hash']))
    assert removed['version']==4 and removed['provided_materials']==[]
    assert a.native.get(task['task_id'])['research_context']==frozen
    assert a.native_drafts.get(draft['draft_id'],2)['provided_materials']==attached['provided_materials']
    # Existing project summary context is preserved alongside imported material.
    context={'kind':'summary','inputs':[{'node_id':None,'node_version':None,'task_id':'1'*32,'plan_id':'2'*32,'status':'completed','report':'ORIGINAL_PRIOR_REPORT','sources':[{'url':'https://example.org/saved','read_depth':'abstract','content':'Original evidence'}]}]}
    from research_service.native_projects import NodeInput
    project=a.native_projects.create(NodeInput(title='Saved context fixture',plan={'query':'Existing context','outline':['Overview'],'sources':['wipo','espacenet']}))
    summary_draft=project['draft'];link=a.native_projects.draft_link(summary_draft['draft_id']);link['context']=copy.deepcopy(context)
    with a.store.db:a.store.db.execute('UPDATE native_node_drafts SET data=? WHERE draft_id=?',(json.dumps(link),summary_draft['draft_id']))
    summary_draft=a.native_drafts.get(summary_draft['draft_id'])
    merged=imports.add(summary_draft['draft_id'],req(summary_draft))
    merged_context=a.native_drafts.context_for(merged['draft_id'],merged['version'])
    assert merged_context['kind']=='summary' and merged_context['inputs'][0]==context['inputs'][0] and len(merged_context['inputs'])==2
    assert a.native_projects.draft_link(merged['draft_id'])==link
    # No DOM identity, changed publication, arbitrary URL, binary and unsupported encoding all reject.
    for changes in ({'html_base64':base64.b64encode(b'<h1>Free text without identity</h1>').decode()},{'expected_publication':'WO2020999999A1'},{'official_url':'https://evil.example/record'},{'html_base64':base64.b64encode(b'%PDF-123').decode()},{'html_base64':base64.b64encode(b'\xff\xfe').decode()}):
        try:imports.add(other['draft_id'],req(other,**changes))
        except PatentPageError:pass
        else:raise AssertionError('invalid import accepted')
    # Explicit publication may not override a different publication in an Espacenet URL.
    espacenet_html=html.replace('WO2020123456A1','EP1234567A1')
    try:imports.add(other['draft_id'],req(other,platform='espacenet',official_url='https://worldwide.espacenet.com/patent/search/family/123/publication/EP9999999A1',expected_publication='EP1234567A1',html_base64=base64.b64encode(espacenet_html.encode()).decode()))
    except PatentPageError as error:assert error.code=='publication_identity_mismatch'
    else:raise AssertionError('explicit number overrode URL identity')
    from research_service.native_patent_import import parse_import
    large_html=html.replace('Saved abstract only.','A'*10000).replace('1. Saved claim.','C'*100000)
    bounded=parse_import(req(other,html_base64=base64.b64encode(large_html.encode()).decode()))
    assert len(bounded['abstract'])<=6000 and len(bounded['claims'])<=24000 and len(bounded['content'])<=32000
    assert bounded['content_truncated'] and bounded['extracted_characters']>bounded['retained_characters']
    assert bounded['extracted_sha256']!=bounded['retained_sha256'] and 'extracted_text' not in bounded
    metadata_html=html.replace('<section id="abstract">Saved abstract only.</section>','').replace('<section id="claims">1. Saved claim.</section>','')
    meta=imports.add(other['draft_id'],req(other,html_base64=base64.b64encode(metadata_html.encode()).decode()))
    assert not meta['provided_materials'][0]['usable_body'] and a.native_drafts.material_sources(other['draft_id'],meta['version'])[0]['content']==''
    db_text='\n'.join(row[0] for row in a.store.db.execute('SELECT data FROM native_draft_versions'))
    assert '<script>' not in db_text and 'RAW_SECRET_NOT_STORED' not in db_text and 'html_base64' not in db_text
    a.native_patent_imports=imports
    api_draft=create();api_request=req(api_draft).model_dump()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://testserver') as client:
        endpoint='/api/native/drafts/'+api_draft['draft_id']+'/patent-imports'
        invalid=await client.post(endpoint,json={**api_request,'provided_by_user':False})
        assert invalid.status_code==422 and invalid.json()=={'error':'invalid_patent_import_request'}
        assert api_request['html_base64'] not in invalid.text
        response=await client.post(endpoint,json=api_request)
        assert response.status_code==201,response.text
        api_added=response.json();assert len(api_added['provided_materials'])==1 and 'RAW_SECRET_NOT_STORED' not in response.text
        assert (await client.post(endpoint,json=api_request)).json()['version']==api_added['version']
        response=await client.post(endpoint+'/'+api_added['provided_materials'][0]['import_id']+'/remove',json={'expected_version':api_added['version'],'expected_hash':api_added['plan_hash']})
        assert response.status_code==200 and response.json()['provided_materials']==[],response.text
        assert (await client.post(endpoint,json={**api_request,'idempotency_key':uuid.uuid4().hex,'html_base64':'not base64'})).status_code==422
        async def oversized():
            yield b' '*1_600_000
            yield b' '*1_600_000
        assert (await client.post(endpoint,content=oversized(),headers={'content-type':'application/json'})).status_code==413
        assert a.native_drafts.get(api_draft['draft_id'])['version']==api_added['version']+1
    await asyncio.sleep(0)
    await a.native.cancel(task['task_id'])
    return {'cas_and_exact_idempotency':True,'frozen_version_immutable':True,'existing_context_preserved':True,'raw_html_not_stored':True,'metadata_not_evidence':True}


def main():
    attempts=[]
    with tempfile.TemporaryDirectory(prefix='native-patent-import-') as tmp,patch.dict(os.environ,{'RESEARCH_DB':str(Path(tmp)/'isolated.sqlite')}),deny_external_network(attempts),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('no subprocess')):
        from research_service import app as a
        assert Path(a.store.path).parent==Path(tmp)
        try:
            result=asyncio.run(verify(a));assert not attempts
            print(json.dumps({'scope':'isolated draft protocol, synthetic saved HTML; no platform validation',**result,'network_attempts':attempts},indent=2))
        finally:a.store.db.close()
if __name__=='__main__':main()
