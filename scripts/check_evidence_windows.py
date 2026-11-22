import sys,json,copy,hashlib,tempfile,asyncio,subprocess,types
from pathlib import Path
ROOT=Path.cwd();sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from offline_transport_guard import deny_external_network
from research_service.evidence import materialize
from research_service.evidence_windows import WINDOW,PER_DOCUMENT,PER_TASK
from research_service.assessment import _quote_matches,build_assessment_messages,MAX_PROMPT_BYTES,validate_assessment_output
from research_service.gptr import safe_source_payload
from research_service.gptr_worker import assess_saved_sources,_source_content
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.models import Revision
checks=[];attempts=[];observations={}
def sample(doc):return dict(task_id='a'*32,revision_id=1,brief=dict(query='body markers',hard_conditions=['technical body requirement'],exclusions=[],outline=[]),documents=[doc],revisions=[])
def doc(id,text,platform='web',**extra):return dict(document_id=id,title='Title',platform=platform,read_depth='page_text',description=text,url='https://example.test/'+id,**extra)
def valid(task):
 for d in task['documents']:
  refs=[r for r in task['evidence'] if r['document_id']==d['document_id']];assert len(refs)<=PER_DOCUMENT
  for r in refs:assert len(r['quote'])<=WINDOW and _quote_matches(d,r),(r['locator'],r['quote'][:10])
 assert len(task['evidence'])<=PER_TASK
with deny_external_network(attempts):
 originals={name:Path(name).read_bytes() for name in ['reports/local-representative-export.json','reports/leader-public-document-056.json']}
 local=json.loads(originals['reports/local-representative-export.json']);web=json.loads(originals['reports/leader-public-document-056.json'])['final']
 for name,original in [('local_readme',local),('actual_web_readme',web)]:
  task=materialize(copy.deepcopy(original));valid(task);needle='Install Python 3.12 or later.';refs=[r for r in task['evidence'] if needle in r['quote']];assert refs
  d=task['documents'][0];field='segments[0].text' if name=='local_readme' else 'description';text=d['segments'][0]['text'] if name=='local_readme' else d['description'];offset=text.index(needle)
  assert any(r['locator']['start']<=offset<r['locator']['end'] for r in refs)
  assert d['evidence_coverage']['complete'];assert any(r['locator']['start']>=len(text)//2 for r in task['evidence'] if r['locator']['field']==field)
  payload=safe_source_payload(task);messages=build_assessment_messages(payload['brief'],payload['documents'],payload['evidence']);assert needle in messages[1]['content'];assert refs[0]['evidence_id'] in _source_content(payload['documents'][0]);assert text in payload['documents'][0].get('description','') or text==payload['documents'][0]['segments'][0]['text']
  for old in original['evidence']:assert any(r['evidence_id']==old['evidence_id'] and r['quote']==old['quote'] for r in task['evidence'])
  focused={**payload['brief'],'hard_conditions':['Python 3.12 requirement']}
  output=json.dumps({'schema_version':1,'assessments':[{'document_id':d['document_id'],'conditions':[{'condition_id':'c000','status':'supported','reason':'synthetic model suggestion based on quoted installation text','evidence_ids':[refs[0]['evidence_id']]}]}]})
  judged=validate_assessment_output(output,focused,payload['documents'],payload['evidence']);assert judged['assessments'][0]['conditions'][0]['status']=='supported' and judged['assessments'][0]['conditions'][0]['fact_verified'] is False
  observations[name]=dict(offset=offset,locator=refs[0]['locator'],body_windows=len(task['evidence']),coverage=d['evidence_coverage'],prompt_bytes=len(json.dumps(messages,ensure_ascii=False).encode()))
  checks.append(name+': real later fact and second-half text citeable, precise slices, legacy IDs, prompt/report-context refs and full input preserved')
 for name in originals:assert Path(name).read_bytes()==originals[name]
 checks.append('original public/local export files unchanged; no main DB/task mutation')
 # Compare legacy safe payload bytes/shape to frozen pre-window code for checkpoint compatibility.
 baseline=types.ModuleType('research_service._baseline_gptr');baseline.__package__='research_service';baseline.__file__=str(ROOT/'research_service/gptr.py');exec(compile(subprocess.check_output(['git','show','bb95e8d:research_service/gptr.py']),baseline.__file__,'exec'),baseline.__dict__)
 assert baseline.safe_source_payload(local)==safe_source_payload(local);checks.append('legacy non-v2 model payload unchanged (old checkpoint source hash compatibility)')
 for text in ['😀中文\r\n\r\n'+'A'*2400+'TAIL','prefix\n'+'Repeated paragraph.\n'*220,'a'*1200,'\n'.join('line '+str(i) for i in range(900))]:
  task=materialize(sample(doc('unicode',text)));valid(task);assert task['documents'][0]['evidence_coverage']['complete'];assert materialize(copy.deepcopy(task))['evidence']==task['evidence']
 checks.append('emoji/CJK/CRLF/blank lines/long paragraphs stable exact char and line windows')
 repeated=materialize(sample(doc('repeated','Z'*5000)));refs=[r for r in repeated['evidence'] if r['quote']=='Z'*1200];assert len(refs)>1 and len({r['evidence_id'] for r in refs})==len(refs) and len({r['locator']['start'] for r in refs})==len(refs);checks.append('identical repeated quotes at distinct offsets retain distinct IDs')
 old_refs=copy.deepcopy(repeated['evidence']);old_doc=copy.deepcopy(repeated['documents'][0]);altered=copy.deepcopy(repeated);altered['documents'][0]['description']+='TAIL CHANGE';materialize(altered);assert altered['documents'][0]['content_hash']!=old_doc['content_hash'];assert all(_quote_matches(old_doc,r) for r in old_refs);assert not any(_quote_matches(altered['documents'][0],r) for r in old_refs if r['locator']['field']=='description');assert old_refs[0]['evidence_id']==altered['evidence'][0]['evidence_id'];checks.append('tail changes update actual field fingerprints while prior snapshots and legacy prefix ID remain resolvable in their revision')
 claim=doc('patent','abstract',platform='patents',claims=['A'*1500+'CLAIM_BODY_MARKER','B'*1600+'SECOND_CLAIM']);claim['read_depth']='claims';pdf=doc('pdf','unused',platform='local',segments=[dict(text='head\r\n'+'body '*700+'PAGE_BODY_MARKER',page=7,line_start=31)])
 for d in [claim,pdf]:
  task=materialize(sample(d));valid(task);assert any('BODY_MARKER' in r['quote'] for r in task['evidence']);assert all(r['locator'].get('claim_index')==int(r['locator']['field'].split('[')[1][:-1])+1 for r in task['evidence'] if r['locator']['field'].startswith('claims['))
 checks.append('claim-local windows and PDF page/base-line positions; no cross-claim concatenation')
 long=materialize(dict(revision_id=1,brief=dict(query='tail',hard_conditions=['body'],exclusions=[]),documents=[doc('d'+str(i),('中文long\r\n'*8000)+'tail') for i in range(12)]));valid(long);assert len(long['evidence'])==240 and not long['evidence_coverage']['complete'];assert all(d['evidence_ids'] for d in long['documents']);assert any(f['omitted_ranges'] for d in long['documents'] for f in d['evidence_coverage']['fields'])
 bounded=safe_source_payload(long);assert bounded['evidence_selection']['omitted_ids'];messages=build_assessment_messages(bounded['brief'],bounded['documents'],bounded['evidence']);assert len(json.dumps(messages,ensure_ascii=False).encode())<MAX_PROMPT_BYTES
 from research_service.evidence_windows import select_model_evidence
 first,sel=select_model_evidence(long['brief'],long['documents'],long['evidence']);again,second=select_model_evidence(long['brief'],long['documents'],first);assert again==first and not second['omitted_ids']
 raw_messages=build_assessment_messages(long['brief'],long['documents'],long['evidence']);sent=json.loads(raw_messages[1]['content']);sent_ids={r['evidence_id'] for d in sent['documents'] for r in d['evidence']};assert sent_ids=={r['evidence_id'] for r in first}
 raw_omitted=next(r for r in long['evidence'] if r['evidence_id'] not in sent_ids)
 forged=json.dumps({'schema_version':1,'assessments':[{'document_id':d['document_id'],'conditions':[{'condition_id':'c000','status':'supported','reason':'synthetic omitted citation','evidence_ids':[raw_omitted['evidence_id']]}]} for d in long['documents']]})
 validated=validate_assessment_output(forged,long['brief'],long['documents'],long['evidence']);assert all(c['status']=='unknown' for d in validated['assessments'] for c in d['conditions']);assert set(validated['input_evidence_selection']['selected_ids'])==sent_ids
 checks.append('raw refs build/validate use exactly the same selected universe; second selection idempotent; omitted stored ID rejected')
 observations['bounded']=dict(stored=len(long['evidence']),model_selected=len(bounded['evidence']),selection=bounded['evidence_selection'],prompt_bytes=len(json.dumps(messages,ensure_ascii=False).encode()));checks.append('32/doc240/task storage caps, round-robin document coverage, explicit holes and <=96KB evidence selection / <=180KB prompt')
 # Claim IDs that were stored but omitted from assessment must not validate as sent evidence.
 omitted=bounded['evidence_selection']['omitted_ids'][0]
 class Fake:
  config={'model':'fixture'}
  def __init__(self,allowed=True):self.ledger=[];self.allowed=allowed
  def can_dispatch(self,messages):return self.allowed
  async def completion(self,messages,model):
   self.ledger.append({'index':1});data=json.loads(messages[1]['content']);return json.dumps(dict(schema_version=1,assessments=[dict(document_id=d['document_id'],conditions=[dict(condition_id='c000',status='supported',reason='synthetic unverified claim',evidence_ids=[omitted])]) for d in data['documents']]))
 fake=Fake();run=asyncio.run(assess_saved_sources(bounded,fake));assert len(fake.ledger)==1 and all(c['status']=='unknown' and c['fact_verified'] is False for d in run['result']['assessments'] for c in d['conditions']);assert run['evidence_selection']['dispatch_attempted'];skip=asyncio.run(assess_saved_sources(bounded,Fake(False)));assert skip['status']=='skipped_budget' and skip['calls_used']==0 and not skip['evidence_selection']['dispatch_attempted'];checks.append('one fake assessment call only; omitted IDs rejected; budget refusal zero calls and no fabricated fact verification')
 with tempfile.TemporaryDirectory(dir=ROOT/'work') as tmp:
  store=Store(str(Path(tmp)/'db'));service=ResearchService(store);t=store.create(local['brief']);snapshot=materialize(copy.deepcopy(local));t.update(documents=snapshot['documents'],evidence=snapshot['evidence'],evidence_coverage=snapshot['evidence_coverage'],evidence_schema_version=2,status='completed',report='UNCHANGED REPORT');store.save(t);old=copy.deepcopy(t);new=service.revise(t['task_id'],Revision(hard_conditions=['additional condition']))
  historical=new['revisions'][0];assert historical['documents']==old['documents'] and historical['evidence']==old['evidence'] and historical['evidence_coverage']==old['evidence_coverage'];valid(historical);assert historical['report']=='UNCHANGED REPORT';store.db.close()
 checks.append('actual service revision freezes evidence IDs/locators/coverage/documents and report together')
assert not attempts
Path('work/coding-evidence-windows.json').write_text(json.dumps(dict(checks=checks,count=len(checks),observations=observations,network_attempts=attempts,real_model_calls=0,real_source_calls=0),ensure_ascii=False,indent=2),encoding='utf-8');print(len(checks),'evidence window contract groups passed')

# Reproducible offline browser fixture, generated from the same saved local export.
ui=materialize(copy.deepcopy(local));old=copy.deepcopy(local);old['revision_id']=1;old['report']='Historical fixture';ui['revision_id']=2;ui['report']='Current fixture';ui['revisions']=[old]
Path('work/coding-window-ui-task.json').write_text(json.dumps(ui,ensure_ascii=False),encoding='utf-8')
