"""Saved-report PDF HTTP protocol and owned renderer processes; no network."""
import asyncio
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid
from unittest.mock import patch
import httpx
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from offline_transport_guard import deny_external_network
from research_service.native_pdf_export import report_hash,PDFExportError
from research_service.native_pdf_runner import render_saved_pdf


async def verify(a):
    import research_service.native_pdf_runner as runner
    from research_service.source_images import cache_dir
    task_id=uuid.uuid4().hex;canonical='https://example.org/canonical';alias='https://example.org/original'
    document_id='web:'+hashlib.sha256(alias.encode()).hexdigest();image_url='https://example.org/picture.png'
    asset=hashlib.sha256((document_id+'\n'+image_url).encode()).hexdigest()
    candidate={'asset_id':asset,'document_id':document_id,'source_url':alias,'url':image_url,'alt':'合成来源图片'}
    report='# 中文结论\n\n中文正文与表格。 [已存引用]('+canonical+')\n\n|指标|值|\n|---|---|\n|测试|42|\n\n<img src="https://evil.invalid/track"><img src="file:///secret"><script>BAD_SCRIPT</script>'
    task={'task_id':task_id,'plan':{'query':'中文离线报告'},'plan_hash':'a'*64,'provider':'api','status':'completed','report':report,'events':[],
          'sources':[{'url':canonical,'aliases':[alias],'title':'已保存来源','platform':'web','document_id':document_id,'read_depth':'page_text','content':'saved','image_candidates':[candidate]}]}
    with a.store.db:a.store.db.execute('INSERT INTO native_tasks VALUES (?,?,?)',(task_id,uuid.uuid4().hex,json.dumps(task)))
    png=io.BytesIO();Image.new('RGB',(64,64),'red').save(png,format='PNG');data=png.getvalue();digest=hashlib.sha256(data).hexdigest()
    folder=cache_dir(a.store);folder.mkdir(parents=True,exist_ok=True);cache=folder/(digest+'.png');cache.write_bytes(data)
    image_id=uuid.uuid4().hex
    record={'image_request_id':image_id,'task_id':task_id,'asset_id':asset,'candidate':candidate,'status':'cached','sha256':digest,'created_at':'fixture'}
    with a.store.db:a.store.db.execute('INSERT INTO native_image_requests VALUES (?,?,?,?,?)',(image_id,uuid.uuid4().hex,task_id,asset,json.dumps(record)))
    seen=[]
    async def renderer(report,title,sources,images=(),*,visuals=(),language='chinese',report_type='research_report'):
        seen.append({'report':report,'title':title,'sources':sources,'images':images,
                     'visuals':visuals,'language':language,'report_type':report_type});return b'%PDF-fixture'
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://testserver') as client:
        endpoint='/api/native/tasks/'+task_id+'/pdf';body={'expected_report_hash':report_hash(report)}
        with patch.object(runner,'render_saved_pdf',renderer):
            result=await client.post(endpoint,json=body)
            assert result.status_code==200,result.text
            assert result.headers['content-type']=='application/pdf' and result.headers['etag']=='"'+body['expected_report_hash']+'"'
            assert result.headers['cache-control']=='no-store' and task_id in result.headers['content-disposition']
            assert seen[-1]['report']==report and seen[-1]['images'][0]['source_url']==alias
            assert seen[-1]['images'][0]['data']==data
            assert not seen[-1]['visuals'] and seen[-1]['language']=='chinese'
            assert seen[-1]['report_type']=='research_report'
            assert (await client.post(endpoint,json={**body,'report':'attacker replacement'})).status_code==422
            assert (await client.post(endpoint,json={'expected_report_hash':'0'*64})).status_code==409
            assert len(seen)==1
            cache.write_bytes(b'tampered')
            assert (await client.post(endpoint,json=body)).status_code==200
            assert seen[-1]['images']==[]
            cache.write_bytes(data)
        async def fail(*args,**kwargs):raise PDFExportError('pdf_render_timeout')
        with patch.object(runner,'render_saved_pdf',fail):
            assert (await client.post(endpoint,json=body)).status_code==422
    assert a.native.get(task_id)==task
    # Real owned short child executions, with no renderer/model/source calls.
    processes=[]
    async def sleeping_spawn(*command,**kwargs):
        assert command[-2:]==('-m','research_service.native_pdf_runner')
        process=await asyncio.create_subprocess_exec(sys.executable,'-c','import sys,time;sys.stdin.buffer.read();time.sleep(60)',**kwargs)
        processes.append(process);return process
    try:await render_saved_pdf('fixture','title',[],timeout=.1,spawn=sleeping_spawn)
    except PDFExportError as exc:assert str(exc)=='pdf_render_timeout'
    else:raise AssertionError('timeout not enforced')
    assert processes[-1].returncode is not None
    pending=asyncio.create_task(render_saved_pdf('fixture','title',[],timeout=10,spawn=sleeping_spawn))
    while len(processes)<2:await asyncio.sleep(.005)
    pending.cancel()
    try:await pending
    except asyncio.CancelledError:pass
    else:raise AssertionError('cancel swallowed')
    assert processes[-1].returncode is not None
    # Execute the actual module in one fresh process; forbid network inside that process too.
    async def guarded_spawn(*command,**kwargs):
        assert command[-2:]==('-m','research_service.native_pdf_runner')
        code="import socket,runpy; deny=lambda *a,**k:(_ for _ in ()).throw(RuntimeError('network prohibited')); socket.socket.connect=deny; socket.getaddrinfo=deny; runpy.run_module('research_service.native_pdf_runner',run_name='__main__')"
        process=await asyncio.create_subprocess_exec(sys.executable,'-c',code,**kwargs);processes.append(process);return process
    output=await render_saved_pdf(report,'中文离线报告',task['sources'],[{'data':data,'source_url':alias,'caption':'来源配图'}],spawn=guarded_spawn)
    assert output.startswith(b'%PDF-') and processes[-1].returncode==0
    import pymupdf
    with pymupdf.open(stream=output,filetype='pdf') as pdf:
        text=''.join(page.get_text() for page in pdf)
        assert all(word in text for word in ('中文离线报告','中文结论','指标','42','已保存来源'))
        assert 'BAD_SCRIPT' not in text and any(page.get_images() for page in pdf)
        assert not any('evil.invalid' in str(link) for page in pdf for link in page.get_links())
    assert a.native.get(task_id)==task
    return {'actual_chinese_pdf_bytes':len(output),'owned_timeout_and_cancel_children_reaped':True,'source_alias_image_preserved':True}


def main():
    attempts=[]
    with tempfile.TemporaryDirectory(prefix='native-pdf-api-') as tmp,patch.dict(os.environ,{'RESEARCH_DB':str(Path(tmp)/'isolated.sqlite')}),deny_external_network(attempts):
        from research_service import app as a
        assert Path(a.store.path).parent==Path(tmp)
        try:
            result=asyncio.run(verify(a));assert not attempts
            print(json.dumps({'scope':'ASGI isolated DB; actual owned child rendering, no source/model/network',**result,'network_attempts':attempts},ensure_ascii=False,indent=2))
        finally:a.store.db.close()
if __name__=='__main__':main()
