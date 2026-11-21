import asyncio,json,os,socket,sys,threading,traceback
from pathlib import Path
import httpx
def record(name,item):
    with (Path(os.environ['TEST_DIR'])/name).open('a',encoding='utf-8') as f:f.write(json.dumps(item,ensure_ascii=False)+'\n')
connect_original=socket.socket.connect
def deny(*a,**kw):record('forbidden.jsonl',{'attempt':True});raise RuntimeError('offline blocked')
def connect(sock,address):
    if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1') and any(f.name=='_fallback_socketpair' for f in traceback.extract_stack()):return connect_original(sock,address)
    return deny()
socket.socket.connect=connect;socket.socket.connect_ex=deny;socket.getaddrinfo=deny
def profile(frame,event,arg):
    file=frame.f_code.co_filename.replace('\\','/');name=frame.f_code.co_name
    if event=='call' and ('/skills/deep_research.py' in file or file.endswith('/gpt_researcher/agent.py') and name in ('__init__','_handle_deep_research') or name=='generate_deep_research_prompt'):
        record('trace.jsonl',{'function':name,'file':file,'depth':frame.f_locals.get('depth'),'breadth':frame.f_locals.get('breadth')})
sys.setprofile(profile);threading.setprofile(profile)
from gpt_researcher.memory.embeddings import Memory
Memory.get_embeddings=deny
async def post(self,url,**kw):
    if url!='https://model.test.invalid/v1/chat/completions':return deny()
    journal=[json.loads(x) for x in Path(os.environ['TEST_LEDGER']).read_text().splitlines()];last=journal[-1]
    assert last['status']=='unknown' and last['input_bytes_reserved']>0
    stage,node=last['stage_id'],last['node_id'];mode=os.environ['TEST_MODE'];record('calls.jsonl',{'record':last,'messages':kw['json']['messages']})
    if stage=='research_plan':value={'questions':['What limits need further investigation?']}
    elif stage=='queries':value={'queries':[{'query':'ROOT_QUERY' if node=='root' else 'LEAF_'+str(i),'researchGoal':'inspect saved evidence'} for i in range(1 if node=='root' else 2)]}
    elif stage=='planning':value=['fixture research']
    elif stage=='learnings':value={'learnings':[{'insight':'OBSERVATION_'+node,'sourceUrl':'https://example.com/offline-source'}],'followUpQuestions':['Investigate limits deeper']}
    elif stage=='final_report':value='# DEEP_TEST_FINAL\nSynthetic research only.'
    else:raise RuntimeError('unexpected stage')
    if mode=='empty' and stage=='queries' and node=='root':value={'queries':[]}
    if mode=='short' and stage=='queries' and node=='root/q1':value={'queries':[{'query':'ONE','researchGoal':'goal'}]}
    if mode=='duplicate' and stage=='queries' and node=='root/q1':value={'queries':[{'query':'DUP','researchGoal':'goal'}]*2}
    if mode=='questions' and stage=='learnings':value={'questions':['Not a learning']}
    if mode=='forged' and stage=='learnings':value={'learnings':[{'insight':'PRIVATE_FORGED_SENTINEL','sourceUrl':'https://unknown.example/forged'}],'followUpQuestions':['next']}
    if mode=='shape' and stage=='learnings':value={'learnings':[{'insight':123,'sourceUrl':'https://example.com/offline-source'}],'followUpQuestions':['next']}
    if mode=='mixed' and stage=='learnings':value['learnings'].append({'insight':'PRIVATE_FORGED_SENTINEL','sourceUrl':'https://unknown.example/forged'})
    if mode=='transport' and stage=='planning' and node=='root/q1/q1':await asyncio.sleep(0);raise httpx.ReadTimeout('PRIVATE_ERROR_SENTINEL',request=httpx.Request('POST',url))
    if mode=='timeout' and stage=='final_report':raise httpx.ReadTimeout('PRIVATE_TIMEOUT_SENTINEL',request=httpx.Request('POST',url))
    if mode=='kill' and stage=='final_report':await asyncio.Event().wait()
    content=value if isinstance(value,str) else json.dumps(value)
    return httpx.Response(200,json={'choices':[{'message':{'content':content}}],'usage':{'prompt_tokens':10,'completion_tokens':5}},request=httpx.Request('POST',url))
httpx.AsyncClient.post=post
from gpt_researcher import GPTResearcher
original_conduct=GPTResearcher.conduct_research
async def conduct(self,*a,**kw):
    if os.environ['TEST_MODE']=='ordinary' and getattr(self,'node_id',None)=='root/q1/q1':await asyncio.sleep(0);raise ValueError('PRIVATE_ORDINARY_SENTINEL')
    return await original_conduct(self,*a,**kw)
GPTResearcher.conduct_research=conduct
created=[];finished=[];cancelled=[];original_create=asyncio.BaseEventLoop.create_task
# Capture the original coroutine by argument rather than a reassigned closure.
async def track(coro,label):
    try:return await coro
    except asyncio.CancelledError:cancelled.append(label);raise
    finally:finished.append(label)
def create(loop,coro,*a,**kw):
    if getattr(getattr(coro,'cr_code',None),'co_name',None)=='process_query':
        label=coro.cr_frame.f_locals['serp_query']['query'];created.append(label);coro=track(coro,label)
    return original_create(loop,coro,*a,**kw)
asyncio.BaseEventLoop.create_task=create
import research_service.gptr_worker as worker
original_run=worker.run
async def run(payload):
    result=await original_run(payload)
    record('tasks.jsonl',{'created':created,'finished':finished,'cancelled':cancelled,'pending':len(created)-len(finished)})
    return result
worker.run=run
