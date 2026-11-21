import asyncio,json,os,socket,traceback
from pathlib import Path
import httpx
connect_original=socket.socket.connect
def deny(*a,**kw):raise RuntimeError('TEST external networking blocked')
def connect(sock,address):
    if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1') and any(frame.name=='_fallback_socketpair' for frame in traceback.extract_stack()):return connect_original(sock,address)
    return deny()
socket.socket.connect=connect;socket.socket.connect_ex=deny;socket.getaddrinfo=deny
async def fake_post(self,url,**kw):
    if url!='https://model.test.invalid/v1/chat/completions':raise RuntimeError('Unexpected test URL')
    request=kw['json'];messages=request['messages'];text=json.dumps(messages,ensure_ascii=False)
    assessment=any(m.get('role')=='system' and 'You assess research hard conditions' in m.get('content','') for m in messages)
    journal=Path(os.environ['TEST_LEDGER']);entries=[json.loads(line) for line in journal.read_text().splitlines()]
    last=entries[-1]
    durable=last['status']=='unknown' and last['input_bytes_reserved']>0 and last['output_tokens_reserved']>0
    if not durable:raise RuntimeError('Dispatch before durable reservation')
    path=Path(os.environ['TEST_AUDIT']);prior=path.read_text().splitlines() if path.exists() else []
    with path.open('a',encoding='utf-8') as out:out.write(json.dumps({'assessment':assessment,'claim_present':'CLAIM_SENTINEL' in text,'private_path_present':'PRIVATE_PATH_SENTINEL' in text,'secret_present':'SECRET_SENTINEL' in text,'raw_present':'RAW_SENTINEL' in text,'durable_unknown_before_dispatch':durable,'input_bytes':last['input_bytes_reserved']})+'\n')
    if assessment:
        mode=os.environ['TEST_MODE']
        if mode=='kill_assessment':await asyncio.Event().wait()
        if mode=='invalid':content='{invalid'
        else:
            data=json.loads(messages[1]['content'])
            content=json.dumps({'schema_version':1,'assessments':[{'document_id':d['document_id'],'conditions':[{'condition_id':c['condition_id'],'status':'unknown','reason':'Fixture does not prove semantic condition','evidence_ids':[]} for c in data['conditions']]} for d in data['documents']]})
    elif not prior:content='["fixture research"]'
    else:content='# CHECKPOINT_REPORT_SENTINEL\nClaim text is present in source context. The conclusion remains unknown.'
    return httpx.Response(200,json={'choices':[{'message':{'content':content}}],'usage':{'prompt_tokens':10,'completion_tokens':5,'total_tokens':15}},request=httpx.Request('POST',url))
httpx.AsyncClient.post=fake_post
