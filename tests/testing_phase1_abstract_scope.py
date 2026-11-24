"""Original 007b abstract completeness and metadata boundaries, external fixtures."""
import asyncio,hashlib,html,json,sys,traceback
import httpx
from unittest.mock import patch
import testing_phase1_worker as f
from offline_transport_guard import deny_external_network
ROOT=f.ROOT;ctx=f.ctx;checks=[];network=[];captured={}
ABSTRACT='Currently available commercial vision-based tactile sensors provide rich contact information but remain vulnerable to abrasion and repeated concentrated loading, limiting their use in demanding robotic applications. This work presents a durable tactile fingertip comprising a soft silicone gel with a nonpigmented, textured, thin thermoplastic-polyurethane protective film and a replaceable sensing cartridge. Durability was evaluated using two accelerated laboratory procedures: a rotating-drum sanding test and a repetitive probe test applying 39.2 N (4.0 kgf) at 45 cycles per minute. Under the defined sanding conditions, the developed sensor reached the protective-film rupture endpoint after approximately 2-3 hours. During repetitive probe testing, all nine developed sensors remained functionally usable when testing was discontinued: seven after 5 days, one after 6 days, and one after 8 days. Commercial GelSight Mini and DIGIT specimens exhibited initial surface-film rupture after approximately 24-30 seconds of sanding and 25-35 minutes of repetitive loading. Damage to the developed sensor progressed gradually and produced little interference with tactile imaging at the test endpoints. These observations establish durability improvements of more than two orders of magnitude under the defined accelerated conditions. Combining increased durability, gradual degradation, and rapid cartridge replacement offers a practical approach to maintainable vision-based tactile sensing for demanding robotic applications.'
URL='https://arxiv.org/abs/2608.24242';LONG='https://example.org/long-document'
LONG_CONTENT='Maintainable tactile durability reliability replacement cartridge. '*180+' Unrelated archival appendices. '*400+'LONG_DOCUMENT_END_SENTINEL'
def profile(frame,event,arg):
    if event=='call' and frame.f_code.co_name=='pretty_print_docs' and frame.f_code.co_filename.endswith('native_worker.py'):
        for doc in frame.f_locals.get('docs',[]):
            if doc.metadata.get('source')==URL and captured.get('abstract') not in doc.page_content:
                captured['partial_selected_before_restoration']=True
class Client(f.Client):
    async def complete(self,model,prompt,search=False):
        if search:
            ctx['searches'].append(prompt)
            return {'sources':[{'url':u,'title':'Maintainable tactile sensor durability','snippet':'fixture'} for u in (URL,LONG)]}
        if 'construct a detailed report on the subtopic:' in prompt:
            captured.setdefault('write_prompts',[]).append(prompt)
            return '## 结果\n耐久摘要具有明确试验边界。[Source]('+URL+')'
        if 'Write the conclusion:' in prompt:
            captured['conclusion']=prompt
            return '## Conclusion\n试验条件应保留。[Source]('+URL+')'
        return await super().complete(model,prompt,search)
class Web:
    async def fetch(self,url,query):
        ctx['read_urls'].append(url);ctx['successful_urls'].append(url)
        value={'url':url,'title':'A Durable Vision-Based Tactile Fingertip for Robotic Manipulation' if url==URL else 'Maintainable tactile sensor durability','platform':'web','read_depth':'abstract' if url==URL else 'page_text','content':captured['abstract'] if url==URL else LONG_CONTENT,'content_truncated':False,'original_id':'2608.24242v1' if url==URL else None}
        if url==URL and captured['authors']:value['author']=['Fixture Author One','Fixture Author Two']
        return value
async def case(authors,variant='durability'):
    ctx.clear();ctx.update(mode='detailed',prompts=[],searches=[],read_urls=[],successful_urls=[],arxiv=[],unhandled=[],events=[])
    captured.clear();captured['authors']=authors;captured['abstract']=ABSTRACT
    if variant=='svelte':captured['abstract']=next(x['content'] for x in json.loads((ROOT/'tests/fixtures/phase1-007b-abstracts.json').read_text(encoding='utf8')) if 'Svelte' in x['title'])
    if variant in ('8000','8001'):
        prefix='Maintainable tactile durability reliability replacement cartridge. '*30
        captured['abstract']=(prefix+'q'*9000)[:int(variant)-len('ABSTRACT_END_SENTINEL')]+'ABSTRACT_END_SENTINEL'
    plan={'query':'Maintainable tactile durability reliability replacement cartridge','outline':['耐久性试验与边界'],'sources':['web'],'report_type':'detailed_report','language':'chinese','max_results':2}
    def event(name,**fields):ctx['events'].append({'event':name,**fields})
    result=await f.execute({'plan':plan,'model':'fixture-model'},event,client_factory=Client,web_factory=Web)
    relevant=captured['write_prompts']+[captured['conclusion']]
    for prompt in relevant:
        if variant=='8001':assert captured['abstract'] not in prompt,{'full_abstract_present':captured['abstract'] in prompt,'end_fragment_present':'ABSTRACT_END_SENTINEL' in prompt}
        else:assert captured['abstract'] in prompt,'selected short abstract not restored in full'
        assert LONG_CONTENT not in prompt and 'LONG_DOCUMENT_END_SENTINEL' not in prompt,'whole long web document appended'
        normalized=prompt.replace('\\"','"')
        assert '"source_content_truncated": false' in normalized and '"context_selection": "selected_excerpts"' in normalized
        assert ('"context_selection": "complete_saved_abstract"' in normalized)==(variant!='8001')
        if variant=='durability':
            assert '39.2 N' in prompt and '45 cycles per minute' in prompt and 'all nine' in prompt
            assert '5 days' in prompt and '6 days' in prompt and '8 days' in prompt
        if not authors:assert '"author": null' in normalized
    source=next(s for s in result['sources'] if s['url']==URL)
    assert source['content_truncated'] is False and source['content']==captured['abstract']
    assert source['original_id']=='2608.24242v1'
    if authors:
        assert 'Fixture Author One' in json.dumps(source) and all('Fixture Author One' in p and 'Fixture Author Two' in p for p in relevant)
    else:assert 'Fixture Author' not in json.dumps(result) and not any('Fixture Author' in p for p in relevant)
    assert not ctx['unhandled']
    assert captured.get('partial_selected_before_restoration'),'fixture never exercised source chunk restoration'
    return {'name':variant+('_with_source_authors' if authors else '_missing_authors'),'status':'pass','abstract_characters':len(captured['abstract']),'long_document_characters':len(LONG_CONTENT),'write_prompts':len(relevant),'source_not_truncated':True,'partial_selected_before_restoration':True}
async def main():
    try:
        from research_service.arxiv import Arxiv
        real_client=httpx.AsyncClient
        atom='<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2608.24242v1</id><title>Fixture article</title><author><name>Fixture Author One</name></author><summary>Exact supplied summary.</summary></entry></feed>'
        with patch('research_service.arxiv.httpx.AsyncClient',side_effect=lambda **kw:real_client(**kw,transport=httpx.MockTransport(lambda req:httpx.Response(200,text=atom)))):
            row=(await Arxiv().request({'search_query':'fixture'},_slot_held=True))[0]
        assert row['author']==['Fixture Author One'] and row['original_id']=='2608.24242v1'
        assert row['content_truncated'] is False and row['extracted_characters']==len(row['description']) and row['retained_characters']==len(row['description'])
        checks.append({'name':'actual_atom_parser_metadata','status':'pass'})
    except BaseException as e:checks.append({'name':'actual_atom_parser_metadata','status':'fail','error':str(e)})
    for authors,variant in ((True,'durability'),(False,'durability'),(False,'svelte'),(False,'8000'),(False,'8001')):
        try:checks.append(await asyncio.wait_for(case(authors,variant),20))
        except BaseException as e:checks.append({'name':variant+str(authors),'status':'fail','error':str(e),'traceback':traceback.format_exc()[-4000:]})
if __name__=='__main__':
    with deny_external_network(network),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('process forbidden')):
        sys.setprofile(profile)
        try:asyncio.run(main())
        finally:sys.setprofile(None)
    result={'scope':'Actual native detailed report and keyword selection; original 007b abstract, synthetic author metadata; not real model semantic validation','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'research_service/native_worker.py').read_bytes()).hexdigest()}
    out=ROOT/'reports/testing-phase1-abstract-scope'
    out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Complete selected abstracts and source metadata</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
    print(json.dumps(result));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))
