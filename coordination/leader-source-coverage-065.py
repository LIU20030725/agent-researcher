"""Five-domain public-source samples; isolated, bounded, no model or retries."""
import argparse, asyncio, io, json, os, socket, subprocess, sys, tarfile, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
COMMIT=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','f4dbcbb'],text=True).strip()
p=argparse.ArgumentParser();p.add_argument('--live',action='store_true');p.add_argument('--proxy');args=p.parse_args()
if args.live and args.proxy!='http://127.0.0.1:4780': p.error('Only the already configured explicit local proxy is allowed')
mode='live' if args.live else 'preflight';out=ROOT/'reports'/f'leader-source-coverage-065-{mode}.json'
record=dict(commit=COMMIT,mode=mode,finished=False,max_total_source_calls=20 if args.live else 0,model_calls=0,results=[],skipped=[],scope='five topic search/detail sample; not model research, full pagination/time filtering, or relevance quality acceptance')
with out.open('x',encoding='utf-8') as f:json.dump(record,f,ensure_ascii=False,indent=2)
work=ROOT/'work'/('leader-coverage-'+uuid.uuid4().hex[:10]);snapshot=work/'snapshot';snapshot.mkdir(parents=True)
raw=subprocess.check_output(['git','-C',str(ROOT),'archive',COMMIT,'research_service'])
with tarfile.open(fileobj=io.BytesIO(raw)) as archive:archive.extractall(snapshot,filter='data')
for key in list(os.environ):
    if key.upper() not in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','PYTHONIOENCODING'):del os.environ[key]
os.environ['PATENTS_PUBLIC_ENABLED']='1'
if args.live:
    os.environ['YOUTUBE_PUBLIC_PROXY']=args.proxy;os.environ['PATENTS_PUBLIC_PROXY']=args.proxy
sys.path.insert(0,str(snapshot))
from research_service.models import ResearchBrief
from research_service.service import ResearchService
from research_service.storage import Store
original_connect=socket.socket.connect;attempts=[]
def guarded(sock,address):
    if isinstance(address,tuple) and not(address[0] in ('127.0.0.1','::1','localhost') and (not args.live or address[1]==4780)):
        attempts.append('unexpected network destination blocked');raise RuntimeError('Unexpected network destination')
    return original_connect(sock,address)
def save():out.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
async def main():
    socket.socket.connect=guarded
    db=work/'isolated.sqlite3';record['database']=str(db);st=Store(str(db));svc=ResearchService(st)
    topics=[('robotics','robot grasping'),('energy_storage','solid state battery'),('industrial_energy','industrial heat pump'),('semiconductor','semiconductor wafer inspection'),('medical_imaging','ultrasound image reconstruction')]
    stopped={};total=0
    for domain,query in topics:
        for source in ('youtube','patents'):
            if source in stopped:
                record['skipped'].append(dict(source=source,domain=domain,query=query,reason='Stopped after earlier platform failure: '+stopped[source]));save();continue
            brief=ResearchBrief(query=query,sources=[source],max_results=1,max_source_calls=2 if args.live else 0,generate_report=False,**{source+'_backend':'public'})
            task=svc.create(brief);entry=dict(source=source,domain=domain,query=query,task_id=task['task_id'],finished=False);record['results'].append(entry);save()
            try:
                await asyncio.wait_for(svc.workers[task['task_id']],timeout=35)
                final=st.get(task['task_id']);entry.update(final=final,finished=True)
                total+=final['calls_reserved'];assert total<=record['max_total_source_calls']
                entry['checks']=dict(within_task_ceiling=final['calls_reserved']<=brief.max_source_calls,no_model=not final.get('model_run'),terminal=final['status'] not in ('queued','running'),correct_backend=final['brief'][source+'_backend']=='public')
                assert all(entry['checks'].values()),entry['checks']
                if args.live and (final['status']!='completed' or not final['documents']):stopped[source]=final['status']+'; no automatic retry or further topic on this platform'
            except Exception as exc:
                entry['harness_error_type']=type(exc).__name__;stopped[source]='harness interruption; no automatic retry'
                entry['final']=st.get(task['task_id']);total=sum(x.get('final',{}).get('calls_reserved',0) for x in record['results'])
            record.update(total_source_calls=total,stopped_platforms=stopped,network_guard_attempts=attempts);save()
            print(json.dumps(dict(source=source,domain=domain,status=entry.get('final',{}).get('status'),calls=entry.get('final',{}).get('calls_reserved'),docs=len(entry.get('final',{}).get('documents',[]))),ensure_ascii=False),flush=True)
    st.db.close();reopened=Store(str(db))
    record['reopened_tasks_equal']=all(reopened.get(x['task_id'])==x.get('final') for x in record['results']);reopened.db.close()
    record.update(finished=True,network_guard_attempts=attempts,total_source_calls=total);save()
try:asyncio.run(main())
finally:socket.socket.connect=original_connect
