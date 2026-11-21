import asyncio,json,os,socket,sys,traceback,threading,logging
from pathlib import Path
import httpx
def record(name,value):
    with (Path(os.environ['TEST_DIR'])/name).open('a',encoding='utf-8') as out:out.write(json.dumps(value,ensure_ascii=False)+'\n')
original=socket.socket.connect
old_stream_logger=logging.getLogger('independent_privacy_probe')
old_stream_logger.addHandler(logging.StreamHandler(sys.stderr));old_stream_logger.setLevel(logging.DEBUG)
def deny(*a,**kw):record('forbidden.jsonl',{'network':True});raise RuntimeError('offline guard')
def connect(sock,address):
    if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1') and any(f.name=='_fallback_socketpair' for f in traceback.extract_stack()):return original(sock,address)
    return deny()
socket.socket.connect=connect;socket.socket.connect_ex=deny;socket.getaddrinfo=deny
def profile(frame,event,arg):
    name=frame.f_code.co_name;file=frame.f_code.co_filename.replace('\\','/')
    if event=='call' and ('/backend/report_type/detailed_report/detailed_report.py' in file or '/langchain_core/output_parsers/pydantic.py' in file):
        record('trace.jsonl',{'function':name,'file':file})
    if event=='return' and name=='conduct_research' and file.endswith('/gpt_researcher/agent.py'):
        record('trace.jsonl',{'function':name,'event':'return','context_type':type(getattr(frame.f_locals.get('self'),'context',None)).__name__})
sys.setprofile(profile)
threading.setprofile(profile)
from gpt_researcher.memory.embeddings import Memory
def embedding(*a,**kw):record('forbidden.jsonl',{'embedding':True});raise RuntimeError('embedding blocked')
Memory.get_embeddings=embedding
async def post(self,url,**kw):
    if url!='https://model.test.invalid/v1/chat/completions':return deny()
    entries=[json.loads(x) for x in Path(os.environ['TEST_LEDGER']).read_text().splitlines()];last=entries[-1]
    if last['status']!='unknown' or last['input_bytes_reserved']<=0:raise RuntimeError('missing durable reservation')
    stage=last.get('stage_id');mode=os.environ['TEST_MODE'];messages=kw['json']['messages']
    record('calls.jsonl',{'stage':stage,'ledger_record':last,'messages':messages})
    if mode=='kill' and stage=='chapter':await asyncio.Event().wait()
    if mode=='error' and stage=='section_headers':raise httpx.ReadTimeout('PRIVATE_MODEL_ERROR_SENTINEL',request=httpx.Request('POST',url))
    if stage=='subtopics':
        def noisy_thread():
            print('THREAD_STDOUT_PRIVATE_SENTINEL')
            sys.stderr.write('THREAD_STDERR_PRIVATE_SENTINEL\n')
            try:raise ValueError('THREAD_EXCEPTION_PRIVATE_SENTINEL')
            except ValueError:old_stream_logger.exception('THREAD_LOG_PRIVATE_SENTINEL')
            record('trace.jsonl',{'function':'independent_thread_privacy_probe','executed':True})
        thread=threading.Thread(target=noisy_thread);thread.start();thread.join()
        content={'invalid':'PRIVATE_MODEL_RESPONSE_SENTINEL not json','empty':'{"subtopics":[]}','extra':'{"subtopics":[{"task":"one"},{"task":"two"}]}','unknown':'{"wrong_field":[]}'}.get(mode,'{"subtopics":[{"task":"fixture focused analysis"}]}')
    elif stage=='planning':content='["fixture research"]'
    elif stage=='introduction':content='# INTRO_TEST\nSaved evidence introduction.'
    elif stage=='section_headers':content='## Bounded chapter'
    elif stage=='chapter':content='## CHAPTER_TEST\nEvidence remains uncertain.'
    elif stage=='conclusion':content='## CONCLUSION_TEST\nUnknown limitations.'
    else:raise RuntimeError('unexpected stage')
    return httpx.Response(200,json={'choices':[{'message':{'content':content}}],'usage':{'prompt_tokens':10,'completion_tokens':5}},request=httpx.Request('POST',url))
httpx.AsyncClient.post=post
