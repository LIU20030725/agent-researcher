import copy,hashlib,html,io,json,subprocess,sys,zipfile,traceback
from pathlib import Path
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1]; SNAP=ROOT/'tests/clarification-054-snapshot';SNAP.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','48185c8','research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
sys.path.insert(0,str(SNAP))
from research_service.evidence import materialize
from research_service import assessment as a
from research_service.evidence_windows import windows,select_model_evidence
from research_service.gptr import safe_source_payload
from research_service.storage import Store
checks=[];obs={};attempts=[]
B=dict(query='Install Python 3.12 or later.',hard_conditions=['Install Python 3.12 or later.'],exclusions=[],outline=[],query_domains=[])
def task(docs):return dict(task_id='d'*32,revision_id=1,brief=copy.deepcopy(B),documents=copy.deepcopy(docs),evidence=[],revisions=[],source_runs=[],source_selection={})
def doc(id='s',text='',platform='web',**kw):return dict(document_id=id,title='Sample',description=text,url='https://example.com/'+id,platform=platform,read_depth='full_text',**kw)
def check(name,fn):
 try:fn();checks.append(dict(name=name,status='pass'))
 except Exception as e:checks.append(dict(name=name,status='fail',severity='P2',error=str(e),traceback=traceback.format_exc()))
def output(d,eid):return json.dumps(dict(schema_version=1,assessments=[dict(document_id=d['document_id'],conditions=[dict(condition_id='c000',status='supported',reason='Fixture quotation only',evidence_ids=[eid])])]))
def exact(t):
 for e in t['evidence']:
  d=next(d for d in t['documents'] if d['document_id']==e['document_id']);assert a._quote_matches(d,e),e['locator']
  l=e['locator'];assert a._field_value(d,l['field'])[l['start']:l['end']]==e['quote']
localbytes=(ROOT/'reports/local-representative-work/allowed/GPTResearcher-README.md').read_bytes();localtext=localbytes.decode('utf-8')
webrecord=json.loads((ROOT/'reports/leader-public-document-056.json').read_text(encoding='utf-8'));web=webrecord['final']['documents'][0]
local=doc('local-readme',localtext,'local',segments=[dict(text=localtext,line_start=1,line_end=len(localtext.splitlines()))])
def representatives():
 global rep
 assert hashlib.sha256(localbytes).hexdigest()=='56d6ed0327b47e8e0986ff08af8db3e1b46ab2edbb83ad2427c67888e8ef9fac'
 rep=materialize(task([local,web]));exact(rep)
 phrase=B['query'];probes=[]
 for d in rep['documents']:
  field='segments[0].text' if d['platform']=='local' else 'description';text=a._field_value(d,field)
  for needle in [phrase,text[len(text)*3//4:len(text)*3//4+55]]:
   refs=[r for r in rep['evidence'] if r['document_id']==d['document_id'] and needle in r['quote']];assert refs,(d['document_id'],needle)
   p=a.build_assessment_messages(B,[d],refs);assert any(needle in e['quote'] for row in json.loads(p[1]['content'])['documents'] for e in row['evidence'])
   v=a.validate_assessment_output(output(d,refs[0]['evidence_id']),B,[d],refs);assert v['validation_status']=='valid' and not v['fact_verified']
   probes.append(dict(document_id=d['document_id'],needle=needle,offset=text.index(needle),line=text[:text.index(needle)].count('\n')+1,locator=refs[0]['locator']))
 obs['representative_probes']=probes;obs['fixture_hashes']=dict(local=hashlib.sha256(localbytes).hexdigest(),root056=hashlib.sha256((ROOT/'reports/leader-public-document-056.json').read_bytes()).hexdigest())
def boundary():
 for n in [1199,1200,1201,2280,2281,35000,50000]:
  text=('中文😀\r\nABCD'*6000)[:n];d=doc(text=text);t=materialize(task([d]));exact(t)
  assert len(t['evidence'])<=32 and all(len(r['quote'])<=1200 for r in t['evidence'])
  cv=t['documents'][0]['evidence_coverage'];assert cv['read_chars']==n+6
  if n==50000:assert not cv['complete'] and cv['gap_reason'] and any(f['omitted_ranges'] for f in cv['fields'])
 d=doc(text='',platform='local',segments=[dict(text='A'*2500+'PAGE1TAIL',page=1,line_start=1),dict(text='B'*2500+'PAGE2TAIL',page=2,line_start=30)])
 t=materialize(task([d]));exact(t);assert all(any(marker in r['quote'] for r in t['evidence']) for marker in ['PAGE1TAIL','PAGE2TAIL'])
 for r in t['evidence']:
  if r['locator']['field'].startswith('segments'):assert r['locator']['page']==int(r['locator']['field'][9])+1
 d=doc(text='',platform='patents',claims=['A'*7000+'CLAIMONEEND','B'*7000+'CLAIMTWOEND']);d['read_depth']='claims';t=materialize(task([d]));exact(t)
 for i,marker in enumerate(['CLAIMONEEND','CLAIMTWOEND']):
  r=next(r for r in t['evidence'] if marker in r['quote']);assert r['locator']['claim_index']==i+1
  assert a.validate_assessment_output(output(d,r['evidence_id']),B,[d],t['evidence'])['validation_status']=='valid'
 refs=windows(doc(),'description','x'*4000,{});assert refs[0]['quote']==refs[1]['quote'] and refs[0]['evidence_id']!=refs[1]['evidence_id']
 bad=copy.deepcopy(t['evidence'][-1]);bad['locator']['claim_index']=999;assert not a._quote_matches(d,bad)
def universe():
 global capped
 capped=materialize(task([doc(str(i),'正文😀 '+('longbody '*7000)) for i in range(10)]));exact(capped);assert len(capped['evidence'])==240
 p=safe_source_payload(capped);selected,sel=select_model_evidence(p['brief'],p['documents'],p['evidence']);assert selected==p['evidence']
 messages=a.build_assessment_messages(p['brief'],p['documents'],p['evidence']);data=json.loads(messages[1]['content']);ids=[e['evidence_id'] for d in data['documents'] for e in d['evidence']]
 assert set(ids)==set(e['evidence_id'] for e in p['evidence']);v=a.validate_assessment_output('{}',p['brief'],p['documents'],p['evidence']);assert set(v['input_evidence_selection']['selected_ids'])==set(ids)
 assert len(json.dumps(p['evidence'],ensure_ascii=False,separators=(',',':')).encode())<=96000
 assert len(json.dumps(messages,ensure_ascii=False).encode())<=180000
 omitted=p['evidence_selection']['omitted_ids'];assert omitted
 r=next(r for r in capped['evidence'] if r['evidence_id']==omitted[0]);d=next(d for d in p['documents'] if d['document_id']==r['document_id'])
 v=a.validate_assessment_output(output(d,r['evidence_id']),B,p['documents'],p['evidence']);assert any(x['code']=='illegal_or_cross_document_evidence' for x in v['issues']);assert v['assessments'][int(d['document_id'])]['conditions'][0]['status']=='unknown'
 obs['model_selection']=dict(stored=len(capped['evidence']),selected=len(p['evidence']),omitted=len(omitted),second_selection_identical=True,prompt_bytes=len(json.dumps(messages,ensure_ascii=False).encode()),model_evidence_bytes=len(json.dumps(p['evidence'],ensure_ascii=False,separators=(',',':')).encode()))
 assert 'longbody '*10 in p['documents'][0]['description']
def history():
 old=copy.deepcopy(webrecord['final']);oldbytes=json.dumps(old,sort_keys=True,ensure_ascii=False)
 db=SNAP/'history.sqlite3'
 if db.exists():db.unlink()
 s=Store(str(db));saved=s.create(old['brief']);saved.update(documents=old['documents'],evidence=old['evidence'],revisions=[old]);s.save(saved)
 loaded=s.get(saved['task_id']);t=materialize(copy.deepcopy(loaded));s.save(t);again=s.get(saved['task_id'])
 assert json.dumps(again['revisions'][0],sort_keys=True,ensure_ascii=False)==oldbytes
 for r in old['evidence']:
  assert a._quote_matches(old['documents'][0],r)
  same=next(e for e in t['evidence'] if e['evidence_id']==r['evidence_id']);assert same['quote']==r['quote'] and same['locator']['start']==0
 first=copy.deepcopy(t['evidence']);materialize(t);assert first==t['evidence']
 changed=copy.deepcopy(t);changed['documents'][0]['description']+=' tail changed';materialize(changed);assert json.dumps(again['revisions'][0],sort_keys=True,ensure_ascii=False)==oldbytes
 obs['history']='Actual isolated Store save/get retains old revision JSON exactly; old prefix quote/ID remains; no production DB accessed.'
def limits():
 assert (a.MAX_EVIDENCE,a.MAX_PROMPT_BYTES)==(300,180000)
 d=doc(text='x');refs=windows(d,'description','x',{})
 many=[dict(refs[0],evidence_id=str(i)) for i in range(300)];a.build_assessment_messages(B,[d],many)
 try:a.build_assessment_messages(B,[d],many+[dict(refs[0],evidence_id='overflow')]);raise AssertionError('301 accepted')
 except a.AssessmentInputError:pass
 b=dict(B,hard_conditions=['中'*2000 for _ in range(30)])
 try:a.build_assessment_messages(b,[d],refs);raise AssertionError('180KB overflow accepted')
 except a.AssessmentInputError:pass
with deny_external_network(attempts):
 check('saved local README and root056 web exact later paragraphs actual prompt validator',representatives)
 check('1200 boundaries unicode CRLF page claim tails repeated quote IDs and forged claim rejection',boundary)
 check('240 task cap 96KB selection same prompt validator universe idempotence omitted ID rejected',universe)
 check('actual isolated Store historical revision prefix compatibility deterministic materialization',history)
 check('existing300 evidence and180KB prompt guards',limits)
(SNAP/'ui-task.json').write_text(json.dumps(capped,ensure_ascii=False),encoding='utf-8')
result=dict(iteration=54,snapshot_commit='48185c8',checks=checks,observations=obs,network_attempts=attempts,model_calls=0,limits=['Offline structural provenance only; no semantic entailment or live/model acceptance.','UI display verification separately recorded.','Ordinary GPTR already had full source text before this change; test does not claim prefix-only previous model input.'])
s=json.dumps(result,ensure_ascii=False,indent=2);(ROOT/'reports/testing-054-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-054.html').write_text('<!doctype html><meta charset="utf-8"><h1>正文窗口独立测试 054</h1><p>复现 .venv/Scripts/python.exe tests/testing_evidence_windows_054.py；固定48185c8，实际保存README/root056来源与合成边界。预期：精确位置、同ID宇宙、预算与历史兼容。各项实际结果如下，失败保留。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8');print(s)
