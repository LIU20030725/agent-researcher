"""Offline transport proof for nested patent query; does not contact services."""
import asyncio,html,json,sys
from pathlib import Path
from urllib.parse import parse_qs
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import httpx
from research_service.patents_public import PublicPatents,PublicPatentConfig
from research_service.arxiv import build_query
async def main():
 seen=[]
 def handler(request):
  nested=parse_qs(request.url.params['url']);q=nested['q'][0];seen.append({'path':request.url.path,'query':q,'num':nested['num'][0]})
  pid='US10675767B2' if q=='optical tactile sensor' else 'CN115723688B'
  return httpx.Response(200,json={'results':{'cluster':[{'result':[{'id':f'patent/{pid}/en','patent':{'publication_number':pid,'title':'Synthetic '+q,'snippet':'offline fixture'}}]}]}},headers={'content-type':'application/json'})
 adapter=PublicPatents(PublicPatentConfig(enabled=True),transport=httpx.MockTransport(handler))
 a=await adapter.search('optical tactile sensor',1);b=await adapter.search('piezoresistive tactile sensor',1)
 assert [s['query'] for s in seen]==['optical tactile sensor','piezoresistive tactile sensor']
 assert a[0]['original_id']!=b[0]['original_id'] and len(seen)==2
 data={'code_freeze':'684d11c','real_external_requests':0,'real_model_calls':0,'mock_requests':seen,
  'finding':'No demonstrated local cache/query-drop/parser-layer bug: actual search encodes q/num inside url and parses results.cluster.result. Two distinct injected responses remain distinct.',
  'limit':'Mock only validates request construction/response parsing; cannot prove remote query interpretation, proxy cache correctness or relevance. Live search response body was replaced by fetched document; matching titles alone cannot diagnose remote caching.',
  'arxiv':{'expanded_query':build_query('optical tactile sensor'),'network_configuration':'httpx AsyncClient currently uses default trust_env; existing HTTP_PROXY/HTTPS_PROXY/ALL_PROXY can apply. start-free-research.ps1 PublicProxy only sets YouTube and patent proxy variables; it does not configure arxiv. No new proxy or live probe performed.',
   'observed_root_run':'First arxiv operation429, supplemental network_error. These do not establish query as cause of network errors.'},
  'fix':'Codex plan and review query validation caps arxiv/patents at4 terms; prompts recommend2–4 and a single comparison route per query. Historical source adapter supports existing syntax unchanged.',
  'recommendation':'Use corrected short single-route plan for separately identified authorized retry; retain failed run. If arxiv remains unreachable, disclose unavailable; existing proxy must be explicitly selected before separate verification.'}
 for ext,body in [('json',json.dumps(data,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>专利与 arXiv 查询排查</h1><p>无新增真实来源或模型请求。没有证据支持本地缓存或解析层错误；已修复过长全AND规划。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>')]:
  (ROOT/f'reports/codex-source-diagnostic-025.{ext}').write_text(body,encoding='utf8')
 print(json.dumps({'passed':True,'mock_requests':len(seen),'external_requests':0}))
asyncio.run(main())
