"""Owned, time-bounded native PDF rendering; input is a saved server snapshot."""
import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
from .native_pdf_export import EXTENDED_MAX_PDF, MAX_PDF, PDFExportError
from .native_visual_limits import extended_visuals
ROOT=Path(__file__).resolve().parents[1]
MAX_INPUT=24*1024*1024
EXTENDED_MAX_INPUT=96*1024*1024

async def render_saved_pdf(report,title,sources,images=(),*,visuals=(),language='chinese',report_type='research_report',timeout=None,spawn=None):
    extended=extended_visuals(report_type)
    if timeout is None:
        timeout=90 if extended else 30
    payload={'report':report,'title':title,'sources':[{'url':s.get('url'),'title':s.get('title',''),'aliases':s.get('aliases',[]),'representative_url':s.get('representative_url')} for s in sources],
             'images':[{**image,'data':base64.b64encode(image['data']).decode('ascii')} for image in images],
             'visuals':[{**item,'data':base64.b64encode(item['data']).decode('ascii')} for item in visuals],
             'language':language,'report_type':report_type}
    encoded=json.dumps(payload,ensure_ascii=False).encode('utf-8')
    if len(encoded)>(EXTENDED_MAX_INPUT if extended else MAX_INPUT): raise PDFExportError('pdf_input_too_large')
    process=job=None
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP','PATH','USERPROFILE','LOCALAPPDATA','APPDATA','SYSTEMDRIVE')}
    env.update(PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
    try:
        options={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
        process=await (spawn or asyncio.create_subprocess_exec)(sys.executable,'-m','research_service.native_pdf_runner',cwd=str(ROOT),env=env,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,**options)
        if os.name=='nt':
            from .owned_job import OwnedJob
            job=OwnedJob();job.attach(process)
        async with asyncio.timeout(timeout):
            process.stdin.write(encoded);await process.stdin.drain();process.stdin.close()
            output=bytearray()
            while chunk:=await process.stdout.read(65536):
                output.extend(chunk)
                if len(output)>(EXTENDED_MAX_PDF if extended else MAX_PDF): raise PDFExportError('pdf_output_too_large')
            await process.wait()
        if process.returncode!=0 or not output.startswith(b'%PDF-'): raise PDFExportError('pdf_render_failed')
        return bytes(output)
    except asyncio.CancelledError: raise
    except TimeoutError: raise PDFExportError('pdf_render_timeout') from None
    finally:
        if job:job.close()
        if process and process.returncode is None:
            try:process.kill()
            except ProcessLookupError:pass
            await process.wait()

if __name__=='__main__':
    try:
        raw=sys.stdin.buffer.read(EXTENDED_MAX_INPUT+1)
        if len(raw)>EXTENDED_MAX_INPUT:raise PDFExportError('pdf_input_too_large')
        data=json.loads(raw)
        if len(raw)>MAX_INPUT and not extended_visuals(data.get('report_type')):
            raise PDFExportError('pdf_input_too_large')
        for image in data.get('images',[]):image['data']=base64.b64decode(image['data'],validate=True)
        for item in data.get('visuals',[]):item['data']=base64.b64decode(item['data'],validate=True)
        from .native_pdf_export import render_native_pdf
        pdf=render_native_pdf(**data)
        sys.stdout.buffer.write(pdf);sys.stdout.buffer.flush()
    except Exception:raise SystemExit(1)
