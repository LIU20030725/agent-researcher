"""Actual report renderer probe; synthetic DB and loopback-only marker URLs."""
import asyncio, json, os, socket, hashlib, uuid, argparse, re, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
work=ROOT/'work'/('leader-content-'+uuid.uuid4().hex[:10]);work.mkdir(parents=True)
os.environ['RESEARCH_DB']=str(work/'isolated.sqlite3')
os.environ.pop('RESEARCH_MODEL_CONFIG',None)
parser=argparse.ArgumentParser()
parser.add_argument('--ui-revision')
args=parser.parse_args()
if args.ui_revision and not re.fullmatch(r'[0-9a-f]{7,40}',args.ui_revision):raise SystemExit('Expected explicit git commit hex')
def static_bytes(name):
    if args.ui_revision:
        return subprocess.check_output(['git','show',args.ui_revision+':research_service/static/'+name],cwd=ROOT)
    return (ROOT/'research_service/static'/name).read_bytes()
js=static_bytes('research.js');css=static_bytes('research.css')
from research_service.app import app,store,BUILD_HASH
from research_service.models import ResearchBrief
from fastapi.responses import JSONResponse,Response
task=store.create(ResearchBrief(query='离线模拟：报告 CSS / SVG 被动资源边界',sources=['arxiv'],max_source_calls=0,generate_report=False).model_dump())
task.update(status='completed',report='''# Offline content boundary fixture
<div style="background-image:url(http://127.0.0.1:8766/content-probe/inline.svg);min-height:24px">INLINE_STYLE_MARKER</div>
<div><style>@import url(http://127.0.0.1:8766/content-probe/import.css);</style>STYLE_TAG_MARKER</div>
<svg width="80" height="30"><image width="80" height="30" href="http://127.0.0.1:8766/content-probe/svg.svg" /></svg>
No source or model execution. All marker resources are loopback-only.''')
store.save(task)
hits=[]
@app.middleware('http')
async def isolate(request,call_next):
    if request.method not in ('GET','HEAD'):return JSONResponse({'error':'read-only'},status_code=405)
    if request.url.path=='/extension/research.js':return Response(js,media_type='application/javascript')
    if request.url.path=='/extension/research.css':return Response(css,media_type='text/css')
    return await call_next(request)
@app.get('/content-probe/{name}')
async def probe(name:str):
    if name not in ('inline.svg','import.css','svg.svg'):return Response(status_code=404)
    hits.append(name)
    if name.endswith('.css'):return Response('/* loopback probe only */',media_type='text/css',headers={'Cache-Control':'no-store'})
    return Response('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="30"><text y="20">probe</text></svg>',media_type='image/svg+xml',headers={'Cache-Control':'no-store'})
@app.get('/content-probe-status')
async def probe_status():
    return dict(task_id=task['task_id'],hits=hits,build_hash=BUILD_HASH,ui_hash=hashlib.sha256(js).hexdigest(),css_hash=hashlib.sha256(css).hexdigest(),ui_revision=args.ui_revision,database=str(work/'isolated.sqlite3'),source_calls=0,model_calls=0)
original_connect=socket.socket.connect
def loopback_only(sock,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','localhost','::1'):raise RuntimeError('Offline server network denied')
    return original_connect(sock,address)
socket.socket.connect=loopback_only
import uvicorn
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8766,log_level='warning'))
async def main():
    async def stop():
        await asyncio.sleep(180);server.should_exit=True
    print(json.dumps({'url':'http://127.0.0.1:8766/?task_id='+task['task_id']+'#reportContainer','task_id':task['task_id'],'database':str(work/'isolated.sqlite3'),'ui_hash':hashlib.sha256(js).hexdigest()}),flush=True)
    timer=asyncio.create_task(stop())
    try:await server.serve()
    finally:timer.cancel()
asyncio.run(main())
