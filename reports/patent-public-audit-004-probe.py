"""One authorized public detail GET; bounded decoded body and hard process deadline."""
import hashlib,json,os,subprocess,sys,time
from pathlib import Path
BASE=Path(__file__).resolve().parent
URL='https://patents.google.com/patent/US12438891B1/en'
CAP=8*1024*1024;CHUNK=65536
LOG=BASE/'patent-public-audit-004-live.jsonl'
def log(stage,**data):
 with LOG.open('a',encoding='utf-8') as stream:
  stream.write(json.dumps(dict(stage=stage,time=time.time(),**data))+'\n');stream.flush();os.fsync(stream.fileno())
def collect(chunks,cap=CAP):
 body=bytearray();count=0
 while len(body)<cap:
  try:chunk=next(chunks)
  except StopIteration:return body,True,count
  count+=1
  # Production chunk size divides cap; offline contract also handles an oversize
  # supplied chunk without retaining beyond cap. Never request the next chunk at cap.
  body.extend(chunk[:cap-len(body)])
  if len(body)==cap:return body,False,count
 return body,False,count

def child():
 import httpx
 log('imports_complete',httpx_version=httpx.__version__)
 try:
  with httpx.Client(proxy='http://127.0.0.1:4780',trust_env=False,timeout=8,follow_redirects=False) as client:
   log('request_start',url=URL,proxy='http://127.0.0.1:4780',auth=False,retries=0)
   with client.stream('GET',URL,headers={'Accept':'text/html','Accept-Encoding':'identity'}) as response:
    log('headers',http_status=response.status_code,content_length=response.headers.get('content-length'),content_encoding=response.headers.get('content-encoding'),content_type=response.headers.get('content-type'),location=response.headers.get('location'))
    if response.status_code!=200:log('stopped_non_200');return
    body,complete,count=collect(iter(response.iter_bytes(chunk_size=CHUNK)))
    log('body_read',decoded_bytes=len(body),decoded_chunks=count,chunk_size=CHUNK,decoded_cap_bytes=CAP,complete=complete,wire_bytes_consumed=response.num_bytes_downloaded,sha256=hashlib.sha256(body).hexdigest())
   if not complete:log('stopped_at_cap',read_depth='none_not_parsed');return
   (BASE/'patent-public-audit-004-detail.html.txt').write_bytes(body)
   log('complete_html_saved',read_depth='html_unparsed')
 except Exception as exc:log('error',exception_type=type(exc).__name__)

def parent():
 with LOG.open('x',encoding='utf-8') as f:f.write(json.dumps({'stage':'parent_start','deadline_seconds':9.5,'decoded_cap_bytes':CAP})+'\n')
 env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP')};env.update(PYTHONPATH=str(Path(sys.prefix)/'Lib/site-packages'),PYTHONNOUSERSITE='1',PYTHONIOENCODING='utf-8')
 start=time.monotonic();proc=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),str(Path(__file__).resolve()),'child'],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 try:proc.wait(timeout=max(.01,9.5-(time.monotonic()-start)));status='completed'
 except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=.5);status='hard_timeout'
 log('parent_complete',status=status,elapsed_seconds=time.monotonic()-start,child_reaped=proc.poll() is not None)
 print(LOG)
if __name__=='__main__':
 if sys.argv[1]=='child':child()
 elif sys.argv[1]=='offline':
  assert collect(iter([b'ab',b'cd']),8)==(bytearray(b'abcd'),True,2)
  counter=[]
  def chunks():
   counter.append(1);yield b'abcdefgh';counter.append(2);yield b'NEVER_READ'
  assert collect(iter(chunks()),8)==(bytearray(b'abcdefgh'),False,1) and counter==[1]
  assert collect(iter([b'abcdefghij']),8)==(bytearray(b'abcdefgh'),False,1)
  (BASE/'patent-public-audit-004-offline.json').write_text(json.dumps({'passed':True,'tests':3,'real_requests':0,'policy':'cap reached stops without asking iterator for another chunk'}))
  print('3 offline bounded-buffer checks passed')
 elif sys.argv[1]=='live':
  assert json.loads((BASE/'patent-public-audit-004-offline.json').read_text())['passed'];parent()
