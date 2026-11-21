import json, os, subprocess, sys, time
from pathlib import Path
BASE=Path(__file__).resolve().parent
def log(path,stage,**fields):
    with path.open('a',encoding='utf-8') as f:
        f.write(json.dumps({'stage':stage,'time':time.time(),**fields},ensure_ascii=False)+'\n'); f.flush(); os.fsync(f.fileno())
def child(kind):
    path=BASE/f'youtube-keyless-audit-{kind}.jsonl'
    log(path,'child_started')
    import httpx
    url='https://www.youtube.com/results' if kind=='search' else 'https://www.youtube.com/oembed'
    params={'search_query':'GPT Researcher'} if kind=='search' else {'url':'https://www.youtube.com/watch?v=BaW_jenozKc','format':'json'}
    try:
        with httpx.Client(timeout=5,follow_redirects=False,trust_env=False) as client:
            log(path,'request_start',url=url,params=params)
            with client.stream('GET',url,params=params) as r:
                log(path,'response_headers',http_status=r.status_code,content_type=r.headers.get('content-type'))
                body=bytearray()
                for chunk in r.iter_bytes(chunk_size=65536):
                    if len(body)+len(chunk)>2_000_000: raise ValueError('size_limit')
                    body.extend(chunk)
            log(path,'body_complete',bytes=len(body))
            if r.status_code!=200: return
            if kind=='oembed':
                data=json.loads(body)
                log(path,'metadata',fields={k:data.get(k) for k in ('title','author_name','author_url','thumbnail_url','type','provider_name')},read_depth='basic_metadata_only')
            else:
                import re
                html=body.decode('utf-8',errors='replace')
                match=re.search(r'(?:var\s+)?ytInitialData\s*=\s*',html)
                if not match:
                    log(path,'no_initial_data',read_depth='none'); return
                data,_=json.JSONDecoder().raw_decode(html[match.end():])
                videos=[]
                def walk(node):
                    if isinstance(node,dict):
                        if isinstance(node.get('videoRenderer'),dict): videos.append(node['videoRenderer']); return
                        for v in node.values(): walk(v)
                    elif isinstance(node,list):
                        for v in node: walk(v)
                walk(data)
                log(path,'site_video_results',count=len(videos),sample=[{k:v.get(k) for k in ('videoId','title','ownerText','lengthText','publishedTimeText')} for v in videos[:3]],read_depth='search_metadata' if videos else 'none')
    except Exception as exc: log(path,'exception',error_type=type(exc).__name__,read_depth='none')
def main():
    sys.stdout.reconfigure(encoding='utf-8')
    for kind in ('search','oembed'):
        path=BASE/f'youtube-keyless-audit-{kind}.jsonl'
        with path.open('x',encoding='utf-8') as f: f.write('')
        log(path,'parent_started',hard_deadline_seconds=9)
        script="import sys,runpy;sys.path.insert(0,"+repr(str(Path(sys.prefix)/'Lib/site-packages'))+");sys.argv=["+repr(str(Path(__file__).resolve()))+",'child',"+repr(kind)+"];runpy.run_path(sys.argv[0],run_name='__main__')"
        env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP')}
        start=time.monotonic()
        p=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-I','-c',script],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try: p.wait(timeout=max(.01,9-(time.monotonic()-start))); status='completed'
        except subprocess.TimeoutExpired: p.kill(); p.wait(timeout=.8); status='hard_timeout'
        log(path,'parent_finished',status=status,elapsed_seconds=round(time.monotonic()-start,3),child_reaped=p.poll() is not None)
        print(path.read_text(encoding='utf-8'))
if __name__=='__main__': child(sys.argv[2]) if len(sys.argv)>1 else main()
