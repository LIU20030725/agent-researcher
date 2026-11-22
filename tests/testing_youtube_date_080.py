from pathlib import Path
import sys,os,io,zipfile,subprocess,json,asyncio,html,traceback,hashlib
ROOT=Path(__file__).resolve().parents[1]; SNAP=ROOT/'tests/clarification-080-snapshot';SNAP.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','ed73681','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
sys.path.insert(0,str(SNAP))
from offline_transport_guard import deny_external_network
import httpx
from research_service.service import ResearchService
from research_service.storage import Store
from research_service.models import ResearchBrief
from research_service.youtube import YouTube
from pydantic import ValidationError
from datetime import datetime
from zoneinfo import ZoneInfo
checks=[];attempts=[]
async def case(name,dates,expected,cap=1,mode='empty',exhaust=False):
 store=Store(str(SNAP/(name+'.sqlite')));svc=ResearchService.__new__(ResearchService);svc.store=store
 task=store.create(ResearchBrief(query='offline080',sources=['youtube'],max_source_calls=cap,max_results=1,generate_report=False,**dates).model_dump());seen=[]
 if exhaust:store.db.execute('INSERT OR REPLACE INTO quota VALUES (?,?,?)',('youtube:search_queries',datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat(),100));store.db.commit()
 def handler(req):
  saved=store.get(task['task_id']);assert saved['calls_reserved']==len(seen)+1
  op=req.url.path.rsplit('/',1)[-1];assert saved['source_runs'][-1]['status']=='running';assert saved['source_runs'][-1]['quota_reservation']['bucket']==('youtube:search_queries' if op=='search' else 'youtube:general')
  assert any(q['reserved']>=1 for q in store.quota_status())
  seen.append({'operation':op,'params':dict(req.url.params),'reserved_before_dispatch':saved['calls_reserved']})
  if mode=='timeout':raise httpx.ReadTimeout('synthetic')
  if mode in ('429','403'):return httpx.Response(int(mode),json={'error':{'errors':[{'reason':'quotaExceeded'}]}})
  items=[] if mode=='empty' else [{'id':{'videoId':'abcdefghijk'} if op=='search' else 'abcdefghijk','snippet':{'title':'synthetic','publishedAt':'2024-02-29T12:00:00Z'},'contentDetails':{'duration':'PT1M'}}]
  return httpx.Response(200,json={'items':items})
 svc.youtube=YouTube('synthetic-only',free_only=True,transport=httpx.MockTransport(handler));error=None
 try:await svc.specialized(task,'youtube')
 except Exception as e:error=type(e).__name__+':'+getattr(e,'status','')
 count=0 if cap==0 or exhaust else (2 if mode=='items' and cap==2 else 1)
 assert len(seen)==count,(len(seen),count,error)
 if seen:
  assert {k:v for k,v in seen[0]['params'].items() if k.startswith('published')}==expected
  assert seen[0]['params']['q']=='offline080' and seen[0]['params']['maxResults']=='1'
  if len(seen)>1:assert not any(k.startswith('published') for k in seen[1]['params'])
 saved=store.get(task['task_id']);assert saved['calls_reserved']==count;assert all(x['retries']==0 for x in saved['source_runs'])
 if mode in ('429','403','timeout') or cap==0 or exhaust:assert error
 store.db.close();return {'requests':seen,'error':error,'reserved':count}
async def run(name,fn):
 try:checks.append({'name':name,'status':'pass','evidence':await fn()})
 except Exception:checks.append({'name':name,'status':'fail','error':traceback.format_exc()})
async def invalid():
 for dates in [{'date_from':'2024-02-30'},{'date_to':'2024-2-01'},{'date_from':'2024-02-02','date_to':'2024-02-01'},{'date_from':'2024-01-01T00:00:00Z'}]:
  try:ResearchBrief(query='offline080',**dates);raise AssertionError('accepted invalid brief')
  except ValidationError:pass
 calls=[]
 def send(req):calls.append(1);raise AssertionError('invalid dispatched')
 a=YouTube('synthetic',free_only=True,transport=httpx.MockTransport(send))
 for kw in [{'published_after':'bad'},{'published_after':'2024-03-01T00:00:00Z','published_before':'2024-02-01T00:00:00Z'}]:
  try:await a.search('offline080',**kw);raise AssertionError('accepted invalid adapter dates')
  except ValueError:pass
 assert not calls;return '4 ResearchBrief rejections and 2 adapter zero-dispatch rejections; no ASGI endpoint claim'
async def main():
 cases=[('same_leap',{'date_from':'2024-02-29','date_to':'2024-02-29'},{'publishedAfter':'2024-02-29T00:00:00Z','publishedBefore':'2024-02-29T23:59:59.999999Z'}),('no_dates',{},{}),('start_only',{'date_from':'2023-12-31'},{'publishedAfter':'2023-12-31T00:00:00Z'}),('end_only',{'date_to':'2024-04-30'},{'publishedBefore':'2024-04-30T23:59:59.999999Z'}),('extremes',{'date_from':'0001-01-01','date_to':'9999-12-31'},{'publishedAfter':'0001-01-01T00:00:00Z','publishedBefore':'9999-12-31T23:59:59.999999Z'})]
 for n,d,e in cases:await run(n,lambda n=n,d=d,e=e:case(n,d,e))
 for n,cap,mode,ex in [('zero',0,'items',False),('one_no_detail',1,'items',False),('two_detail',2,'items',False),('rate',2,'429',False),('quota_remote',2,'403',False),('timeout',2,'timeout',False),('quota_local',2,'empty',True)]:await run(n,lambda n=n,cap=cap,mode=mode,ex=ex:case(n,{'date_to':'2024-02-29'},{'publishedBefore':'2024-02-29T23:59:59.999999Z'},cap,mode,ex))
 await run('invalid_before_dispatch',invalid)
with deny_external_network(attempts):asyncio.run(main())
out={'freeze':'ed73681','checks':checks,'external_attempts':attempts,'scope':'Real frozen ResearchBrief/service.specialized/invoke/YouTube HTTP construction and temporary SQLite; MockTransport only. No ASGI/server/browser/model/live source; API endpoint error mapping not tested. Inclusive bounds asserted as implemented; not live provider recall proof.','hashes':{n:hashlib.sha256((SNAP/'research_service'/n).read_bytes()).hexdigest() for n in ['service.py','youtube.py','models.py']}}
s=json.dumps(out,ensure_ascii=False,indent=2);(ROOT/'reports/testing-youtube-date-080.json').write_text(s,encoding='utf8');(ROOT/'reports/testing-youtube-date-080.html').write_text('<!doctype html><meta charset="utf-8"><h1>080 官方YouTube日期独立定向回归</h1><p>复现：.venv/Scripts/python.exe tests/testing_youtube_date_080.py（临时库保留，重复运行需独立新目录）。预期：日期精确传递、预算先保留、失败不重试。实际见逐案结果。不是live来源验证。</p><pre>'+html.escape(s)+'</pre>',encoding='utf8');print(json.dumps({'pass':sum(x['status']=='pass' for x in checks),'fail':[x for x in checks if x['status']=='fail'],'external_attempts':attempts}));sys.exit(any(x['status']=='fail' for x in checks))
