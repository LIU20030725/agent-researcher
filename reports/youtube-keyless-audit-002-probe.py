import json, os, subprocess, sys, time, re
from pathlib import Path
BASE=Path(__file__).resolve().parent
def log(path,stage,**fields):
    with path.open('a',encoding='utf-8') as f:
        f.write(json.dumps({'stage':stage,'time':time.time(),**fields},ensure_ascii=False)+'\n'); f.flush(); os.fsync(f.fileno())
def child(kind,video_id):
    path=BASE/f'youtube-keyless-audit-002-{kind}.jsonl'
    log(path,'child_started')
    import httpx
    url='https://www.youtube.com/results' if kind=='search' else 'https://www.youtube.com/oembed'
    params={'search_query':'GPT Researcher'} if kind=='search' else {'url':'https://www.youtube.com/watch?v='+video_id,'format':'json'}
    try:
        with httpx.Client(timeout=6,proxy='http://127.0.0.1:4780',follow_redirects=False,trust_env=False) as client:
            log(path,'request_start',url=url,params=params,proxy='http://127.0.0.1:4780')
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
                log(path,'metadata',video_id=video_id,fields={k:data.get(k) for k in ('title','author_name','author_url','thumbnail_url','type','provider_name')},read_depth='basic_metadata_only')
            else:
                html=body.decode('utf-8',errors='replace')
                match=re.search(r'(?:var\s+)?ytInitialData\s*=\s*',html)
                if not match: log(path,'no_initial_data',read_depth='none'); return
                data,_=json.JSONDecoder().raw_decode(html[match.end():])
                videos=[]
                def walk(node):
                    if isinstance(node,dict):
                        if isinstance(node.get('videoRenderer'),dict): videos.append(node['videoRenderer']); return
                        for v in node.values(): walk(v)
                    elif isinstance(node,list):
                        for v in node: walk(v)
                walk(data)
                videos=[v for v in videos if isinstance(v.get('videoId'),str) and re.fullmatch(r'[A-Za-z0-9_-]{11}',v['videoId'])]
                log(path,'site_video_results',count=len(videos),sample=[{k:v.get(k) for k in ('videoId','title','ownerText','lengthText','publishedTimeText')} for v in videos[:3]],read_depth='search_metadata' if videos else 'none')
    except Exception as exc: log(path,'exception',error_type=type(exc).__name__,read_depth='none')
def run(kind,video_id=''):
    path=BASE/f'youtube-keyless-audit-002-{kind}.jsonl'
    with path.open('x',encoding='utf-8') as f: f.write('')
    log(path,'parent_started',hard_deadline_seconds=9)
    script="import sys,runpy;sys.path.insert(0,"+repr(str(Path(sys.prefix)/'Lib/site-packages'))+");sys.argv=["+repr(str(Path(__file__).resolve()))+",'child',"+repr(kind)+","+repr(video_id)+"];runpy.run_path(sys.argv[0],run_name='__main__')"
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP')}
    start=time.monotonic()
    p=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-I','-c',script],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try: p.wait(timeout=max(.01,9-(time.monotonic()-start))); status='completed'
    except subprocess.TimeoutExpired: p.kill(); p.wait(timeout=.8); status='hard_timeout'
    log(path,'parent_finished',status=status,elapsed_seconds=round(time.monotonic()-start,3),child_reaped=p.poll() is not None)
    rows=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    print(json.dumps(rows,ensure_ascii=False))
    return rows
if __name__=='__main__':
    if len(sys.argv)>1: child(sys.argv[2],sys.argv[3])
    else:
        sys.stdout.reconfigure(encoding='utf-8')
        rows=run('search')
        results=next((r for r in rows if r['stage']=='site_video_results'),{})
        if results.get('count',0): run('oembed',results['sample'][0]['videoId'])
        else: print('No real video ID obtained; second request skipped.')
