"""Real Web.fetch/parser over in-memory pages; no HTTP or model calls."""
import asyncio,hashlib,html,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from offline_transport_guard import deny_external_network
from research_service.web import Web,Page
from research_service.bilibili import SourceError
from research_service.native_worker import source_identity
checks=[];network=[]
async def one(name,body,blocked,content_type='text/html',truncated=False):
    adapter=Web()
    async def get(url,operation):return Page(url,200,content_type,body.encode(),1)
    adapter._get=get
    try:result=await adapter.fetch('https://example.org/paper','tactile sensors')
    except SourceError as e:
        assert blocked,(name,e.status,e.message)
        assert e.status in ('access_denied','rate_limited'),(name,e.status)
        return {'name':name,'status':'pass','outcome':e.status}
    assert not blocked,'challenge page accepted as '+result['read_depth']
    assert result['content'].strip() and result['read_depth']==('text_excerpt' if truncated else 'page_text')
    assert result['content_truncated'] is truncated
    if content_type=='text/plain':
        assert result['extracted_characters']==len(body)
        assert result['retained_characters']==len(result['content'])
    return {'name':name,'status':'pass','outcome':result['read_depth'],'content_length':len(result['content']),'content_truncated':result['content_truncated']}
async def main():
    cases=[
      ('observed_recaptcha','<html><title>Checking your browser - reCAPTCHA</title><body><h1>Checking your browser - reCAPTCHA</h1><p>Checking your browser before accessing pmc.ncbi.nlm.nih.gov ...</p><p>Click here if you are not automatically redirected after 5 seconds.</p></body></html>',True),
      ('short_abstract','<html><title>Tactile sensing</title><article>A short abstract comparing two tactile sensing materials.</article></html>',False),
      ('captcha_research_article','<html><title>Evaluation of reCAPTCHA detection</title><article>This research analyzes browser challenges and reCAPTCHA. The experiment compares recognition accuracy using a public dataset. Results describe limitations and reproducibility.</article></html>',False),
      ('plain_short','Short technical abstract about tactile sensors.',False,'text/plain'),
      ('exact_text_limit','a'*30000,False,'text/plain',False),
      ('over_text_limit','a'*30001,False,'text/plain',True),
    ]
    for args in cases:
        try:checks.append(await one(*args))
        except BaseException as e:checks.append({'name':args[0],'status':'fail','error':str(e)})
    try:
        for url in ('http://export.arxiv.org/abs/2601.00001v2','https://arxiv.org/pdf/2601.00001v3.pdf','https://www.arxiv.org/abs/2601.00001'):
            assert source_identity(url)=='https://arxiv.org/abs/2601.00001',url
        assert source_identity('https://arxiv.org/pdf/cs/9901001v2.pdf')=='https://arxiv.org/abs/cs/9901001'
        assert source_identity('https://other.example/abs/2601.00001v2')=='https://other.example/abs/2601.00001v2'
        assert source_identity('https://arxiv.org/abs/2601.00002')!='https://arxiv.org/abs/2601.00001'
        checks.append({'name':'paper_identity_boundaries','status':'pass'})
    except BaseException as e:checks.append({'name':'paper_identity_boundaries','status':'fail','error':str(e)})
with deny_external_network(network):asyncio.run(main())
result={'scope':'actual Web.fetch and upstream text parser; mocked _get Page; zero network/model','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'research_service/web.py').read_bytes()).hexdigest()}
base=ROOT/'reports/testing-phase1-content'
base.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
base.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Challenge content boundary regression</h1><p>Run .venv/Scripts/python tests/testing_phase1_content.py. Actual parser and Web.fetch, mocked HTTP page only. Reject observed browser challenge without imposing a minimum length or banning articles discussing CAPTCHA.</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result,ensure_ascii=False));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))
