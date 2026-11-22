"""Generate real legacy signed draft and prepared outbox using frozen pre-backend modules."""
import io,json,subprocess,sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if len(sys.argv)==1:
 for freeze in ('48185c8','5cc203d'):subprocess.run([sys.executable,str(Path(__file__).resolve()),freeze],check=True,cwd=ROOT)
 sys.exit()
FREEZE=sys.argv[1];SNAP=ROOT/('tests/clarification-056-old-'+FREEZE);SNAP.mkdir(exist_ok=True);RUN=ROOT/'tests/clarification-056-run'
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip',FREEZE,'research_service'],cwd=ROOT))) as z:z.extractall(SNAP)
sys.path.insert(0,str(SNAP))
from research_service.storage import Store
from research_service.clarification import ClarificationStore
s=Store(str(RUN/'service.sqlite'));c=ClarificationStore(s);items=[]
for prepared in (False,True):
 raw='Research synthetic public patent metadata with zero source and model budget.'
 d=c.create(dict(raw_request=raw,origin='codex_host',brief=dict(query='synthetic patent metadata',sources=['patents'],max_source_calls=0,generate_report=False,hard_conditions=[])))
 assert 'patents_backend' not in d['brief']
 assert ('youtube_backend' in d['brief'])==(FREEZE=='5cc203d')
 item=dict(freeze=FREEZE,draft=d,immutable_bytes=s.db.execute('select data from clarification_versions where id=? and version=1',(d['draft_id'],)).fetchone()[0])
 if prepared:item['launch']=c.consume(d['draft_id'],dict(expected_version=1,brief_hash=d['brief_hash'],idempotency_key='prepared-old-'+FREEZE,basis='clear_original_request',evidence=dict(channel='host_attested',reference='synthetic',user_text=raw)))
 items.append(item)
previous=json.loads((RUN/'legacy.json').read_text(encoding='utf-8')) if FREEZE=='5cc203d' else []
items=previous+items
(RUN/'legacy.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
