import asyncio, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
BASE=Path(__file__).resolve().parent
PREFIX=BASE/'youtube-public-diagnostic-001'
LOG=Path(str(PREFIX)+'-stages.jsonl')
def log(stage,**values):
    with LOG.open('a',encoding='utf-8') as f:
        f.write(json.dumps({'stage':stage,'time':time.time(),**values},ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
async def child():
    import httpx
    log('child_imported',httpx_version=httpx.__version__)
    try:
        async with asyncio.timeout(10):
            async with httpx.AsyncClient(proxy='http://127.0.0.1:4780',trust_env=False,follow_redirects=False,timeout=8) as client:
                log('request_start',url='https://www.youtube.com/results',params={'search_query':'industrial visual inspection'},headers=dict(client.headers))
                async with client.stream('GET','https://www.youtube.com/results',params={'search_query':'industrial visual inspection'}) as response:
                    log('response_headers',status=response.status_code,content_type=response.headers.get('content-type'),location=response.headers.get('location'))
                    body=bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        if len(body)+len(chunk)>2_000_000:
                            log('size_limit',bytes_retained=len(body));return
                        body.extend(chunk)
                Path(str(PREFIX)+'-response.txt').write_bytes(body)
                text=body.decode('utf-8',errors='replace')
                title=re.search(r'<title[^>]*>(.*?)</title>',text,re.S|re.I)
                findings={'status':response.status_code,'content_type':response.headers.get('content-type'),
                    'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),'title':title[1][:500] if title else None,
                    'adapter_initial_marker':bool(re.search(r'(?:var\s+)?ytInitialData\s*=\s*',text)),
                    'ytInitialData_occurrences':text.count('ytInitialData'),'videoRenderer_occurrences':text.count('videoRenderer'),
                    'window_bracket_marker':bool(re.search(r'window\[["\']ytInitialData["\']\]\s*=',text)),
                    'consent_domain_present':'consent.youtube.com' in text,'captcha_markers':bool(re.search(r'id=["\']captcha|class=["\']g-recaptcha|/sorry/',text,re.I)),
                    'consent_form':bool(re.search(r'<form[^>]+consent',text,re.I))}
                offsets=[m.start() for m in re.finditer('ytInitialData',text)][:4]
                findings['initial_marker_contexts']=[text[max(0,i-60):i+120] for i in offsets]
                Path(str(PREFIX)+'-response-evidence.json').write_text(json.dumps(findings,ensure_ascii=False,indent=2),encoding='utf-8')
                log('body_saved',**{k:v for k,v in findings.items() if k not in ('initial_marker_contexts',)})
    except Exception as e:log('exception',error_type=type(e).__name__)
def main():
    with LOG.open('x',encoding='utf-8'):pass
    log('parent_start',hard_deadline_seconds=9)
    script='import sys,runpy;sys.path.insert(0,'+repr(str(Path(sys.prefix)/'Lib/site-packages'))+');sys.argv=['+repr(str(Path(__file__).resolve()))+",'child'];runpy.run_path(sys.argv[0],run_name='__main__')"
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP')}
    start=time.monotonic()
    p=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-I','-c',script],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:p.wait(timeout=max(.01,9-(time.monotonic()-start)));status='completed'
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=.8);status='hard_timeout'
    log('parent_finished',status=status,elapsed_seconds=round(time.monotonic()-start,3),child_reaped=p.poll() is not None)
    sys.stdout.reconfigure(encoding='utf-8');print(LOG.read_text(encoding='utf-8'))
if __name__=='__main__':asyncio.run(child()) if len(sys.argv)>1 else main()
