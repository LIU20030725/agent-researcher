"""Saved 008 snapshot only: isolated import/version API and actual DOM section anchors."""
import asyncio, copy, hashlib, json, os, subprocess, sys, tempfile, uuid
from pathlib import Path
from unittest.mock import patch
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1]
ARCHIVE=ROOT/'reports/leader-native-phase1-mcp-deep-008.json'
async def check(a, task):
    original=copy.deepcopy(task)
    newer=copy.deepcopy(task);newer.update(task_id=uuid.uuid4().hex,status='running',report='')
    for t in (task,newer):
        a.store.db.execute('INSERT INTO native_tasks VALUES (?,?,?)',(t['task_id'],uuid.uuid4().hex,json.dumps(t,ensure_ascii=False)))
    a.store.db.commit()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=a.app),base_url='http://testserver') as c:
        async def post(path,body,status=200):
            r=await c.post('/api/native'+path,json=body);assert r.status_code==status,(r.status_code,r.text);return r.json()
        root=await post('/nodes',{'title':'008 navigation fixture'},201);nid=root['node']['node_id']
        for t in (task,newer,task):detail=await post('/nodes/'+nid+'/import',{'task_id':t['task_id']})
        assert len(detail['versions'])==2
        assert detail['node']['latest_readable']['task_id']==task['task_id']
        assert detail['node']['inflight'][0]['task_id']==newer['task_id']
        other=await post('/nodes',{'title':'008 navigation fixture'},201)
        await post('/nodes/'+other['node']['node_id']+'/import',{'task_id':task['task_id']},409)
        response=await c.get('/api/native/tasks/'+task['task_id']);assert response.status_code==200
        received=response.json()
        assert received['report']==original['report'] and received['sources']==original['sources'] and received['events']==original['events']
        assert a.native.get(task['task_id'])==original
        return received

def main():
    before=hashlib.sha256(ARCHIVE.read_bytes()).hexdigest();task=json.loads(ARCHIVE.read_text(encoding='utf8'))['task'];attempts=[]
    with tempfile.TemporaryDirectory(prefix='native-008-nav-') as tmp,patch.dict(os.environ,{'RESEARCH_DB':str(Path(tmp)/'isolated.sqlite')}),deny_external_network(attempts),patch('asyncio.create_subprocess_exec',side_effect=AssertionError('No research subprocess')):
        from research_service import app as a
        assert Path(a.store.path).parent==Path(tmp)
        try: result=asyncio.run(check(a,task))
        finally:a.store.db.close()
        snapshot=Path(tmp)/'task.json';snapshot.write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')
        loader=(ROOT/'tests/testing_native_report.cjs').read_text(encoding='utf8').split('(async () => {')[0]
        code=loader+r"""
(async()=>{
 const task=JSON.parse(fs.readFileSync(process.argv[1],'utf8'));
 const {renderNativeReport}=load('lib/research/nativeReport.ts');
 const real=await renderNativeReport(task.report,task.sources,task.task_id);
 assert(real.headings.length>0);
 const document=new DOMParser().parseFromString(real.html,'text/html');
 assert.equal(new Set(real.headings.map(h=>h.id)).size,real.headings.length);
 for(const h of real.headings){assert.equal(document.getElementById(h.id).textContent,h.text);assert(h.id.startsWith('native-'+task.task_id+'-section-'));if(h.parent)assert(document.getElementById(h.parent));}
 const duplicates=await renderNativeReport('# Same\n## Same\n## Same',[],task.task_id);
 assert.equal(new Set(duplicates.headings.map(h=>h.id)).size,3);
 assert.equal(duplicates.headings[2].parent,duplicates.headings[0].id);
 const another=await renderNativeReport(task.report,task.sources,'e'.repeat(32));
 assert(!another.headings.some(h=>real.headings.some(old=>old.id===h.id)));
 console.log('008 saved snapshot: ASGI import/version/task + '+real.headings.length+' actual DOM anchors; duplicate titles/task scopes passed');
})().catch(e=>{console.error(e);process.exit(1)});
"""
        # node -e __dirname resolves cwd; keep existing test loader relative root stable.
        subprocess.run(['node','-e',code,str(snapshot)],cwd=ROOT/'tests',check=True)
    assert attempts==[] and hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()==before
if __name__=='__main__':main()
