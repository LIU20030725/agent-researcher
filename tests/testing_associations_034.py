import asyncio,copy,hashlib,html,io,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service.source_associations import build_associations,canonical_original_url
from research_service.evidence import materialize
from research_service.models import ResearchBrief,Revision
from research_service.storage import Store
from research_service.service import ResearchService
from research_service.gptr import safe_source_payload
from testing_worker_020 import CONFIG
from offline_transport_guard import deny_external_network
BODY='Synthetic public observation: device records temperature and retains an audit trail. '*12
observations={}
def doc(ident,text=BODY,url=None,**kw):return dict(document_id=ident,platform='web',url=url or 'https://example.com/'+ident,title='Same title',description=text,read_depth='page_text',**kw)
def task(docs):
    t=dict(task_id='a'*32,revision_id=1,brief=ResearchBrief(query='fixture research',hard_conditions=['local deployment']).model_dump(),documents=docs)
    materialize(t);return t
class AssociationTests(unittest.TestCase):
    def test_same_id_newest_and_long_identical_cross_url(self):
        t=task([doc('a','OLD'),doc('a'),doc('b')]);self.assertEqual(len(t['documents']),2);self.assertEqual(t['documents'][0]['description'],BODY)
        groups=t['source_groups'];self.assertEqual(len(groups),1);self.assertEqual(groups[0]['basis'],'exact_read_text')
        self.assertEqual({m['document_id'] for m in groups[0]['members']},{'a','b'});self.assertTrue(all(m['evidence_ids'] for m in groups[0]['members']))
    def test_title_short_empty_metadata_not_republication(self):
        for text,depth in [('', 'page_text'),('Short shared template','page_text'),(BODY,'snippet')]:
            a=doc('a',text);b=doc('b',text);a['read_depth']=b['read_depth']=depth
            self.assertEqual(build_associations([a,b])['groups'],[])
    def test_identity_query_not_normalized_away(self):
        urls=['https://example.com/page?id=1','https://example.com/page?id=2','https://example.com/page?id=1&x=2','https://example.com/page?x=2&id=1']
        self.assertEqual(len({canonical_original_url(u) for u in urls}),4)
        self.assertEqual(build_associations([doc(str(i),'short',u) for i,u in enumerate(urls)])['groups'],[])
    def test_explicit_patent_family_only(self):
        a=doc('p1','short');a.update(platform='patents',provider='serpapi',backend_version='serpapi-google-patents-v1',family_id='family1',raw={'family_id':'family1'})
        b=copy.deepcopy(a);b.update(document_id='p2',url='https://example.com/p2')
        self.assertEqual(build_associations([a,b])['groups'][0]['basis'],'reported_patent_family')
        for alteration in ({'raw':{}},{'provider':'unknown'},{'family_id':'different'}):
            changed={**b,**alteration};self.assertEqual(build_associations([a,changed])['groups'],[]);self.assertEqual(build_associations([changed])['patent_family_status']['p2'],'unknown')
    def test_incremental_stable_ids_without_transitive_merge(self):
        initial=task([doc('a'),doc('b')]);gid=initial['source_groups'][0]['group_id']
        expanded=task([doc('z','UNRELATED'),doc('c'),doc('b'),doc('a')]);self.assertEqual(expanded['source_groups'][0]['group_id'],gid)
        # A/B same URL; B/C same body. Criteria overlap, but never merge all 3.
        a=doc('a','different text','https://example.com/shared');b=doc('b',BODY,'https://example.com/shared');c=doc('c',BODY)
        groups=build_associations([a,b,c])['groups'];self.assertEqual(len(groups),2);self.assertTrue(all(len(g['members'])==2 for g in groups))
        partial=build_associations([doc('a',BODY+'A'),doc('b',BODY+'B'),doc('c',BODY+'C')]);self.assertEqual(partial['groups'],[])
    def test_revision_deep_history_reopen_export_and_missing_unknown(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            path=Path(td)/'db.sqlite';store=Store(str(path));service=ResearchService(store)
            for grouped in (False,True):
                t=store.create(ResearchBrief(query='history fixture',hard_conditions=['local deployment']).model_dump());t.update(status='partial',documents=[doc('same-id')]+([doc('copy')] if grouped else []),revisions=[{'revision_id':0,'report':'missing old quote'}]);materialize(t)
                old_e=next(e for e in t['evidence'] if e['locator']['field']=='description');t['report']='Reference ['+old_e['evidence_id']+']';store.save(t)
                expected=copy.deepcopy(t);new=service.revise(t['task_id'],Revision(hard_conditions=['new condition']))
                snap=new['revisions'][-1];self.assertEqual(snap['documents'],expected['documents']);self.assertEqual(snap['evidence'],expected['evidence']);self.assertEqual(snap['source_groups'],expected['source_groups'])
                self.assertEqual(snap['citation_snapshot_status'],'available');self.assertEqual(new['revisions'][0]['citation_snapshot_status'],'unknown');self.assertNotIn('documents',new['revisions'][0])
                frozen=copy.deepcopy(snap);new['documents'][0]['description']='NEW CONTENT same ID';new['documents'][0]['evidence_ids'].append('mutated');materialize(new);store.save(new)
                self.assertEqual(new['revisions'][-1],frozen);self.assertTrue(any(e['evidence_id']==old_e['evidence_id'] and e['quote']==old_e['quote'] for e in frozen['evidence']))
                reopen=Store(str(path));self.assertEqual(reopen.get(t['task_id'])['revisions'][-1],frozen)
                with patch.dict(os.environ,{'RESEARCH_DB':str(Path(td)/'import.sqlite')}):import research_service.app as appmod
                async def export():
                    with patch.object(appmod,'store',reopen):
                        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=appmod.app),base_url='http://testserver') as client:return (await client.get('/api/research/'+t['task_id']+'/export')).json()
                exported=asyncio.run(export());self.assertEqual(exported['revisions'][-1],frozen);self.assertEqual(exported,reopen.get(t['task_id']));reopen.db.close()
            store.db.close();observations['history']='Both single-doc/no-group and grouped snapshots retain old quote, evidence IDs and nested fields after same-ID refresh, SQLite reopen and full JSON export; missing legacy stays unknown without invented docs'
def worker_check(directory):
    t=task([doc('a'),doc('b')]);payload=safe_source_payload(t);ledger=directory/('a'*32+'-1.jsonl');capture=directory/'capture.jsonl';audit=directory/'audit.jsonl';payload.update(model=CONFIG,ledger_path=str(ledger))
    env={k:v for k,v in os.environ.items() if k.upper() in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP')};env.update(PYTHONPATH=str(ROOT/'tests/prompt_worker_harness'),PYTHONIOENCODING='utf-8',RESEARCH_WORKER_KEY='TEST_ONLY',TEST_LEDGER=str(ledger),TEST_AUDIT=str(audit),TEST_MODE='success',TEST_CAPTURE=str(capture))
    p=subprocess.run([sys.executable,'-m','research_service.gptr_worker'],cwd=ROOT,input=json.dumps(payload).encode(),capture_output=True,env=env,timeout=60)
    result=json.loads(p.stdout);calls=[json.loads(x) for x in capture.read_text(encoding='utf-8').splitlines()];checks=[]
    for kind in ('writer','assessment'):
        selected=[c for c in calls if (any('You assess research hard conditions' in m.get('content','') for m in c['messages']))==(kind=='assessment') and (kind=='assessment' or c['native_prompts'])]
        text=json.dumps(selected,ensure_ascii=False);checks.append(dict(name=kind+' actual model request includes reason/independence/group members',passed=len(selected)==1 and all(s in text for s in ('exact_read_text','unverified',t['source_groups'][0]['group_id'],'Association is not proof','sha256')),actual={'count':len(selected)}))
    checks.append(dict(name='model payload preserves both original docs and evidence',passed=len(payload['documents'])==2 and payload['evidence']==safe_source_payload(t)['evidence'] and result.get('ok') is True and len(calls)==3,actual={'docs':len(payload['documents']),'calls':len(calls),'ok':result.get('ok')}))
    return checks,{'result':result,'calls':calls}
if __name__=='__main__':
    paths=list((ROOT/'research_service').glob('*.py'));before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths};coding=json.loads((ROOT/'coordination/coding-status.json').read_text(encoding='utf-8-sig'));attempts=[];stream=io.StringIO()
    with deny_external_network(attempts):
        r=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AssociationTests))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:checks,details=worker_check(Path(td))
    after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    data=dict(role='testing',iteration=34,run=r.testsRun,failures=len(r.failures)+len(r.errors),worker_checks=checks,source_stable=before==after,hashes_before=before,hashes_after=after,coding_status_phase_at_start=coding.get('phase'),unmocked_network_attempts=attempts,observations=observations,report='reports/testing-034.html',release_verdict='not_ready',limits=['Leader declared F09 frozen; coding status may still describe earlier U02; actual before/after source hashes govern this snapshot','Real service.revise/materialize/SQLite/ASGI export and GPTR subprocess; synthetic source text and fake final model HTTP only','No real patent family truth verified; explicit provider metadata is observed not independently confirmed','Association independence uses unverified status, not proof of republication/common origin','Historical read-only UI selector excluded; original leader failure preserved'])
    (ROOT/'reports/testing-034-evidence.json').write_text(json.dumps(dict(result=data,execution=stream.getvalue(),worker_details=details),ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/testing-034.html').write_text('<!doctype html><meta charset="utf-8"><h1>F09与历史引用P1独立复验</h1><p>复现：.venv/Scripts/python.exe tests/testing_associations_034.py。预期深快照旧证据可按revision解析，同ID刷新不污染；组为保守显式关联，不传递误并，模型上下文携带原因与独立性未验证。失败open，实际如下。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><pre>'+html.escape(stream.getvalue())+'</pre>',encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(stream.getvalue());print(json.dumps(checks));print('stable',before==after,'attempts',attempts)
