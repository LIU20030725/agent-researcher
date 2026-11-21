import copy,hashlib,html,json,os,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.evidence import materialize
from research_service.gptr import safe_source_payload,report_authorization
from research_service.source_associations import build_associations
from research_service.models import ResearchBrief,Revision
from research_service.storage import Store
from research_service.service import ResearchService
from testing_worker_020 import CONFIG
from offline_transport_guard import deny_external_network
records=[]
def check(name,ok,actual=None):records.append(dict(name=name,status='pass' if ok else 'fail',actual=actual))
def make():
    docs=[]
    for ident,title,text,date in [('game1','游戏 game','EXCLUDED_GAME_BODY '*45,'2025-01-01'),('game2','游戏 game','EXCLUDED_GAME_BODY '*45,'2025-01-01'),('old','Old article','EXCLUDED_DATE_BODY','2010-01-01'),('keep','Unknown date','KEPT_UNKNOWN_DATE_BODY fixture research',None)]:
        docs.append(dict(document_id=ident,platform='web',url='https://example.com/'+ident,title=title,description=text,published_at=date,read_depth='page_text'))
    t=dict(task_id='a'*32,revision_id=1,brief=ResearchBrief(query='fixture research',hard_conditions=['local deployment'],exclusions=['游戏'],date_from='2020-01-01').model_dump(),documents=docs,gaps=[]);materialize(t)
    t['assessments']=[{'document_id':d['document_id'],'disposition':'excluded_literal_match' if d['document_id']=='keep' else 'unassessed','revision_id':0} for d in docs]
    return t
def execute(d,payload,assessment=False):
    d.mkdir();ledger=d/('a'*32+'-2.jsonl');capture=d/'capture.jsonl';audit=d/'audit.jsonl';payload=copy.deepcopy(payload);payload.update(model={**CONFIG,'max_model_calls':1 if assessment else 4},ledger_path=str(ledger))
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP')};env.update(PYTHONPATH=str(ROOT/'tests/prompt_worker_harness'),PYTHONIOENCODING='utf-8',RESEARCH_WORKER_KEY='TEST_ONLY',TEST_LEDGER=str(ledger),TEST_AUDIT=str(audit),TEST_MODE='success',TEST_CAPTURE=str(capture))
    oldreport='# OLD REPORT\r\nReferences game1 old quote unchanged.\n'
    if assessment:
        envelope=dict(schema_version=1,report=oldreport,origin='persisted_successful_report',task_id='a'*32,source_revision=1,revision_id=2);secret='a'*64;env['RESEARCH_REPORT_AUTH']=secret;payload.update(mode='assessment_only',trusted_report=envelope,report_authorization=report_authorization(envelope,ledger,secret))
    p=subprocess.run([sys.executable,'-m','research_service.gptr_worker'],cwd=ROOT,input=json.dumps(payload).encode(),capture_output=True,env=env,timeout=60)
    result=json.loads(p.stdout);calls=[json.loads(x) for x in capture.read_text(encoding='utf-8').splitlines()] if capture.exists() else []
    return dict(result=result,calls=calls,oldreport=oldreport)
if __name__=='__main__':
    paths=list((ROOT/'research_service').glob('*.py'));before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths};attempts=[];details=[]
    with deny_external_network(attempts),tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        d=Path(td);t=make();original=copy.deepcopy(t);safe=safe_source_payload(t)
        check('safe payload excludes literal/date docs evidence groups and ignores stale assessments',[x['document_id'] for x in safe['documents']]==['keep'] and all(e['document_id']=='keep' for e in safe['evidence']) and not safe['source_associations']['groups'] and t==original,safe['source_selection'])
        unknown=next(x for x in original['documents'] if x['document_id']=='keep');check('unknown date retained as unknown',unknown['published_at'] is None and safe['documents'][0]['published_at'] is None)
        # Bypass safe_source_payload intentionally to test worker's independent gate.
        raw=copy.deepcopy(t);raw['source_associations']=build_associations(t['documents'])
        result=execute(d/'full',raw);details.append(result);calls=result['calls'];text=json.dumps(calls,ensure_ascii=False)
        check('actual final writer and assessment exclude forbidden body/quotes',result['result'].get('ok') is True and len(calls)==3 and 'EXCLUDED_GAME_BODY' not in text and 'EXCLUDED_DATE_BODY' not in text and 'KEPT_UNKNOWN_DATE_BODY' in text,{'calls':len(calls),'ok':result['result'].get('ok')})
        gid=t['source_groups'][0]['group_id'];check('excluded-only group absent from model request',gid not in text)
        coverage=result['result'].get('retrieval_coverage',{});check('exclusion distinct from retriever omission',set(coverage.get('excluded_document_ids',[]))=={'game1','game2','old'} and coverage.get('eligible_document_ids')==['keep'] and all(not run['omitted_ids'] for run in coverage.get('runs',[])),coverage)
        allout=copy.deepcopy(raw);allout['brief']['exclusions']=['游戏','Unknown'];zero=execute(d/'zero',allout);details.append(zero);check('all excluded zero actual model dispatch',zero['calls']==[] and zero['result'].get('model_ledger')==[] and zero['result'].get('source_selection',{}).get('eligible_document_ids')==[],zero['result'])
        resumed=execute(d/'assessment',raw,True);details.append(resumed);relation=resumed['result'].get('assessment_run',{}).get('historical_report_relationship',{})
        check('assessment-only report bytes unchanged and current exclusion relationship explicit',resumed['result'].get('report','').encode()==resumed['oldreport'].encode() and len(resumed['calls'])==1 and set(relation.get('current_excluded_document_ids',[]))=={'game1','game2','old'} and relation.get('report_unchanged') is True,relation)
        store=Store(str(d/'db'));service=ResearchService(store);saved=store.create(t['brief']);saved.update(documents=copy.deepcopy(t['documents']),status='partial');materialize(saved);saved['report']='OLD report';store.save(saved);old=copy.deepcopy(saved);new=service.revise(saved['task_id'],Revision(hard_conditions=[],exclusions=['Unknown']));meta=service.report(new)
        check('metadata report states literal/date reasons in human language','命中排除词：游戏' in meta and '发布日期不在范围内' in meta and '日期未知不自动排除' in meta and '保留原始记录但本轮排除' in meta)
        check('raw documents and historical evidence preserved',len(new['documents'])==4 and new['revisions'][-1]['documents']==old['documents'] and new['revisions'][-1]['evidence']==old['evidence']);store.db.close()
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths};data=dict(role='testing',iteration=36,records=records,source_stable=before==after,hashes_before=before,hashes_after=after,unmocked_network_attempts=attempts,report='reports/testing-036.html',release_verdict='not_ready',limits=['Actual worker GPTR final model HTTP mocked; worker independently tested with unfiltered payload','Exclusion IDs/reasons intentionally remain audit metadata, excluded bodies/quotes/groups do not reach model','Only current deterministic title/description literals/date/domain policy; no semantic relevance guarantee','Assessment-only retains historical report and explicitly does not revalidate old citations','Original leader-exclusion-payload-034 failure preserved; no UI testing'])
    (ROOT/'reports/testing-036-evidence.json').write_text(json.dumps(dict(result=data,details=details),ensure_ascii=False,indent=2),encoding='utf-8');(ROOT/'reports/testing-036.html').write_text('<!doctype html><meta charset="utf-8"><h1>确定性排除穿透P1独立复验</h1><p>复现：.venv/Scripts/python.exe tests/testing_exclusion_036.py。期望当前排除正文/引文/组不进新报告；未知日期保留、缓存判断不可信、全排除零模型、旧报告仅评估不改写，历史原始数据保留。失败open。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(records,ensure_ascii=False,indent=2));print('stable',before==after,'attempts',attempts)
