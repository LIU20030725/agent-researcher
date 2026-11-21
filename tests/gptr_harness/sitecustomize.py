"""Loaded only by explicit test-child PYTHONPATH. Deny every real socket/DNS."""
import asyncio
import json
import os
import socket
import traceback
from pathlib import Path
import httpx

def deny(*args, **kwargs):
    raise RuntimeError('TEST: all real network disabled')

_connect=socket.socket.connect
def guarded_connect(sock,address):
    # Windows asyncio builds its private self-pipe with socket._fallback_socketpair.
    if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1') and any(frame.name=='_fallback_socketpair' for frame in traceback.extract_stack()):
        return _connect(sock,address)
    return deny()
socket.socket.connect=guarded_connect
socket.socket.connect_ex=deny
socket.getaddrinfo=deny

async def fake_post(self,url,**kwargs):
    if url != 'https://model.test.invalid/v1/chat/completions':
        raise RuntimeError('TEST: unexpected endpoint')
    path=Path(os.environ['TEST_GPTR_AUDIT'])
    existing=path.read_text(encoding='utf-8').splitlines() if path.exists() else []
    request=kwargs['json']
    text=json.dumps(request['messages'],ensure_ascii=False)
    with path.open('a',encoding='utf-8') as out:
        out.write(json.dumps({'kind':'fake_model_dispatch','index':len(existing)+1,'has_saved_document':'SAVED_EVIDENCE_SENTINEL' in text,'message_bytes':len(text.encode()),'max_tokens':request['max_tokens']})+'\n')
    if os.environ.get('TEST_GPTR_MODE')=='hang':
        await asyncio.Event().wait()
    content='["fixture industrial inspection"]' if not existing else '# Fixture report\nSAVED_EVIDENCE_SENTINEL is only an abstract. Deployment, licensing and claims remain unknown. [Source](https://example.invalid/evidence)'
    return httpx.Response(200,json={'choices':[{'message':{'content':content}}],'usage':{'prompt_tokens':17,'completion_tokens':9,'total_tokens':26}},request=httpx.Request('POST',url))

httpx.AsyncClient.post=fake_post
