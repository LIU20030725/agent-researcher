"""Max two explicit public proxy GETs. No retries, auth, redirects or imports of app."""
import json,os,subprocess,sys,time,hashlib,re
from pathlib import Path
BASE=Path(__file__).resolve().parent
PROXY='http://127.0.0.1:4780'
def log(path,stage,**data):
 with path.open('a',encoding='utf-8') as out:
  out.write(json.dumps(dict(stage=stage,time=time.time(),**data),ensure_ascii=False)+'\n');out.flush();os.fsync(out.fileno())
def child(mode,path,url):
 log(path,'child_started')
 if mode=='hang':time.sleep(20);return
 import httpx
 log(path,'imports_complete')
 body=bytearray();mock=mode=='fixture'
 transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'results':{'cluster':[]}})) if mock else None
 try:
  with httpx.Client(proxy=None if mock else PROXY,transport=transport,timeout=7.5,follow_redirects=False,trust_env=False) as client:
   log(path,'request_start',url=url,proxy=None if mock else PROXY,authentication=False,mock=mock)
   with client.stream('GET',url,params={'url':'q=machine+learning&num=5'} if mode in ('search','fixture') else None,headers={'Accept':'application/json' if mode in ('search','fixture') else 'text/html','Accept-Encoding':'identity'}) as response:
    log(path,'headers',http_status=response.status_code,content_type=response.headers.get('content-type'),location=response.headers.get('location'))
    for chunk in response.iter_bytes(chunk_size=65536):
     if len(body)+len(chunk)>2_000_000:log(path,'response_limit',limit=2_000_000);return
     body.extend(chunk)
   log(path,'body_complete',bytes=len(body),sha256=hashlib.sha256(body).hexdigest())
   output=BASE/f'patent-public-audit-003-{mode}-body.txt';output.write_bytes(body)
   if response.status_code!=200:log(path,'stopped_non_200',read_depth='none');return
   if mode in ('search','fixture'):
    data=json.loads(body);results=[r for c in data.get('results',{}).get('cluster',[]) for r in c.get('result',[])]
    log(path,'parsed',results=results[:5],count=len(results),read_depth='search_metadata' if results else 'empty_search')
   else:log(path,'detail_received',read_depth='html_unparsed')
 except Exception as exc:log(path,'error',exception_type=type(exc).__name__,read_depth='none')
def run(mode,url,deadline=9):
 path=BASE/f'patent-public-audit-003-{mode}.jsonl'
 with path.open('x',encoding='utf-8') as f:f.write(json.dumps({'stage':'parent_start','deadline_seconds':deadline,'max_bytes':2_000_000})+'\n')
 env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP','PATH')}
 env.update(PYTHONPATH=str(Path(sys.prefix)/'Lib/site-packages'),PYTHONNOUSERSITE='1',PYTHONIOENCODING='utf-8')
 start=time.monotonic();proc=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),str(Path(__file__).resolve()),'child',mode,str(path),url],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:proc.wait(timeout=max(.01,deadline-(time.monotonic()-start)));status='completed'
 except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=1);status='hard_timeout'
 log(path,'parent_complete',status=status,elapsed_seconds=time.monotonic()-start,child_reaped=proc.poll() is not None)
 print(path)
if __name__=='__main__':
 if sys.argv[1]=='child':child(sys.argv[2],Path(sys.argv[3]),sys.argv[4])
 elif sys.argv[1]=='offline':
  run('fixture','https://patents.google.com/xhr/query');run('hang','unused',1)
 elif sys.argv[1]=='search':run('search','https://patents.google.com/xhr/query')
 elif sys.argv[1]=='detail':
  rows=[json.loads(line) for line in (BASE/'patent-public-audit-003-search.jsonl').read_text(encoding='utf-8').splitlines()]
  results=next(r['results'] for r in rows if r['stage']=='parsed')
  found=[]
  for r in results:
   for value in [r.get('id'),r.get('patent',{}).get('id'),r.get('patent',{}).get('url')]:
    if isinstance(value,str) and re.fullmatch(r'(?:https://patents.google.com/)?patent/[A-Za-z0-9-]+(?:/[a-z]{2})?',value):found.append(value if value.startswith('https://') else 'https://patents.google.com/'+value)
  if not found:raise SystemExit('No verified returned patent URL/id; no detail request.')
  run('detail',found[0])
