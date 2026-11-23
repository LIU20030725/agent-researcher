"""Independent offline checks. Never launches Codex or reads account credentials."""
import asyncio, hashlib, html, json, os, sys, traceback
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from research_service import codex_bridge as b
from offline_transport_guard import deny_external_network
checks=[]; network=[]; calls=[]

class Client:
 def __init__(self,account=None,models=None,error=None):
  self.account=account;self.models=models if models is not None else {'data':[{'id':'mock-model','displayName':'模拟模型'}]};self.error=error;self.calls=[];self.closed=False
 async def __aenter__(self):return self
 async def __aexit__(self,*args):self.closed=True
 async def rpc(self,method,params):
  self.calls.append((method,params));calls.append(method)
  if self.error:raise self.error
  return {'account':self.account} if method=='account/read' else self.models

class Input:
 def __init__(self):self.items=[]
 def write(self,data):self.items.append(json.loads(data))
 async def drain(self):pass
class Output:
 def __init__(self,lines):self.lines=list(lines)
 async def readline(self):
  if self.lines:
   value=self.lines.pop(0)
   if isinstance(value,bytes):return value
   return (json.dumps(value)+'\n').encode()
  return b''
class Process:
 def __init__(self,lines):self.stdin=Input();self.stdout=Output(lines);self.returncode=None;self.terminated=False
 def terminate(self):self.terminated=True;self.returncode=0
 def kill(self):self.returncode=-9
 async def wait(self):return self.returncode

async def check(name,fn):
 try:detail=await fn();checks.append({'name':name,'status':'pass','detail':detail})
 except BaseException as e:checks.append({'name':name,'status':'fail','error':repr(e),'traceback':traceback.format_exc()})

async def status_case(kind):
 account={'type':kind,'email':'private@example.invalid','accessToken':'SECRET_SENTINEL'} if kind else None
 c=Client(account);r=await b.connection_status(lambda:c)
 assert c.closed and 'SECRET_SENTINEL' not in json.dumps(r) and 'private@' not in json.dumps(r)
 if kind=='chatgpt':assert r['authenticated'] and r['status']=='connected' and r['models'][0]['id']=='mock-model'
 else:assert not r['authenticated'] and r['models']==[] and [x[0] for x in c.calls]==['account/read']
 assert r['report_enabled'] is (kind=='chatgpt' and b.ISOLATED_THREAD_CONFIG is not None)
 return {'status':r['status'],'methods':[x[0] for x in c.calls],'report_enabled':r['report_enabled']}

async def error_case():
 c=Client(error=b.CodexError('codex_protocol_error'));r=await b.connection_status(lambda:c)
 assert c.closed and r['error']=='codex_protocol_error' and not r['report_enabled'];return r['error']

async def malformed_models():
 for value in [{'data':[None]}, {'data':None}, {'data':['not-a-model']}]:
  c=Client({'type':'chatgpt'},value);r=await b.connection_status(lambda:c)
  assert r['models']==[]
  if value['data'] is None:assert r['status']!='connected'
 return 'invalid model entries ignored; malformed data container structured failure; no dispatch enabled'

async def transport():
 cfg={'model_provider':'openai','forced_login_method':'chatgpt','web_search':'disabled','features':{k:False for k in b.DISABLED_FEATURES}}
 p=Process([{'id':1,'result':{'userAgent':'fixture'}},{'id':2,'result':{'config':cfg}}]);launch=[]
 async def spawn(*args,**kw):launch.append((args,kw));return p
 with patch.object(b,'executable',return_value='TEST_ONLY_CODEX'),patch.object(b,'verify_version',return_value=None),patch.object(b.asyncio,'create_subprocess_exec',side_effect=spawn),patch.dict(os.environ,{'OPENAI_API_KEY':'SECRET_SENTINEL','CODEX_API_KEY':'SECRET_SENTINEL','TEST_ACCESS_TOKEN':'SECRET_SENTINEL'}):
  async with b.AppServer() as c:
   directory=c.directory.name;assert Path(directory).exists()
 assert p.terminated and not Path(directory).exists()
 args,kw=launch[0];assert args[:3]==('TEST_ONLY_CODEX','app-server','--stdio')
 assert 'forced_login_method="chatgpt"' in args and 'model_provider="openai"' in args
 assert not any('SECRET_SENTINEL'==v for v in kw['env'].values())
 assert [x['method'] for x in p.stdin.items]==['initialize','initialized','config/read']
 return 'fake process only; ChatGPT forced; API tokens excluded; isolated cwd removed'

async def receive_case(kind):
 values={'eof':[], 'server_request':[{'id':55,'method':'item/commandExecution/requestApproval','params':{}}], 'invalid_json':[b'{invalid\n'], 'scalar_json':[42], 'null_json':[None]}
 c=b.AppServer();p=Process(values[kind]);c.process=p
 try:await c.receive()
 except (b.CodexError,ValueError):pass
 else:raise AssertionError('bad input accepted')
 if kind=='server_request':assert p.stdin.items[0]['id']==55 and 'error' in p.stdin.items[0]
 return 'no action dispatch'

async def startup_cleanup():
 p=Process([])
 async def spawn(*a,**kw):return p
 with patch.object(b,'executable',return_value='TEST_ONLY_CODEX'),patch.object(b,'verify_version',return_value=None),patch.object(b.asyncio,'create_subprocess_exec',side_effect=spawn):
  c=b.AppServer()
  try:await c.__aenter__()
  except b.CodexError:pass
  else:raise AssertionError('EOF accepted')
  assert p.terminated and not Path(c.directory.name).exists()
 return 'initialization failure terminates fake child and removes temp directory'

async def cancelled_rpc():
 c=b.AppServer();p=Process([]);c.process=p
 started=asyncio.Event()
 async def block(*args,**kwargs):started.set();await asyncio.Event().wait()
 c.receive=block
 t=asyncio.create_task(c.rpc('account/read',{}));await asyncio.wait_for(started.wait(),1);t.cancel()
 try:await t
 except asyncio.CancelledError:pass
 await c.__aexit__(None,None,None);assert p.terminated
 return 'cancelled metadata RPC cleanup; not an inference cancellation test'

async def buffered_events():
 c=b.AppServer();c.process=Process([{'method':'item/completed','params':{'item':{'type':'agentMessage','text':'早到事件'}}},{'id':1,'result':{'ok':True}}])
 result=await c.rpc('turn/start',{});assert result=={'ok':True}
 event=await c.receive();assert event['params']['item']['text']=='早到事件'
 return 'notification arriving before RPC response is preserved for consumer'

async def version_check():
 class V(Process):
  def __init__(self,version):super().__init__([]);self.version=version;self.returncode=0
  async def communicate(self):return self.version.encode(),None
 for version in ['codex-cli 0.153.4','codex-cli 0.171.0-alpha.13','codex-cli 0.153.40','arbitrary']:
  async def spawn(*a,**kw):assert a==('TEST_ONLY_CODEX','--version');return V(version)
  with patch.object(b.asyncio,'create_subprocess_exec',side_effect=spawn):
   try:await b.verify_version('TEST_ONLY_CODEX')
   except b.CodexError:assert version!='codex-cli 0.153.4'
   else:assert version=='codex-cli 0.153.4'
 return 'exact pinned binary version accepted; Desktop/near-match/unknown rejected'

async def main():
 for kind in ['chatgpt','apiKey',None,'unknown']:
  await check('Account '+str(kind),lambda kind=kind:status_case(kind))
 await check('Structured protocol failure',error_case)
 await check('Malformed model list response',malformed_models)
 await check('Spawn contract and credential redaction',transport)
 for kind in ['eof','server_request','invalid_json','scalar_json','null_json']:
  await check('Transport '+kind,lambda kind=kind:receive_case(kind))
 await check('Failed startup cleanup',startup_cleanup)
 await check('Metadata RPC cancellation cleanup',cancelled_rpc)
 await check('Early event buffering across RPC',buffered_events)
 await check('Pinned runtime version verification',version_check)

with deny_external_network(network):asyncio.run(main())
assert not network
result={'scope':'Offline metadata bridge and fake-process transport only; no actual turn dispatch', 'checks':checks,'passed':sum(c['status']=='pass' for c in checks),'failed':sum(c['status']=='fail' for c in checks),'network_attempts':network,'real_model_calls':0,'real_codex_processes':0,'source_hash':hashlib.sha256((ROOT/'research_service/codex_bridge.py').read_bytes()).hexdigest(),'limits':['No live auth/model availability proof','No turn/report/citation/budget/history integration acceptance','No browser acceptance','Fake process cleanup is not OS process-tree proof']}
(ROOT/'reports/testing-codex-001.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
(ROOT/'reports/testing-codex-001.html').write_text('<!doctype html><meta charset="utf-8"><title>Codex bridge independent checks</title><h1>Codex metadata bridge: offline scoped checks</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf8')
print(json.dumps({'passed':result['passed'],'failed':result['failed'],'failures':[c['name'] for c in checks if c['status']=='fail']}))
sys.exit(bool(result['failed']))
