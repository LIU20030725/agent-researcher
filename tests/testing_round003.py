import asyncio
import hashlib
import html
import io
import json
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
from unittest.mock import AsyncMock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from testing_behavior_002 import Behavior, ResearchBrief, Store, Bilibili
from research_service.storage import StaleTaskError
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import pydantic


class UpdatedBehavior(Behavior):
    def run_cli(self,payload,returncode=0):
        # New version probe is tested separately. Payload tests reach the parser.
        with patch.object(Bilibili,'verify_version',new=AsyncMock()):
            return super().run_cli(payload,returncode)

    def test_shell_characters_remain_single_argument(self):
        with patch.object(Bilibili,'verify_version',new=AsyncMock()):
            super().test_shell_characters_remain_single_argument()

    def test_detached_snapshot_does_not_erase_cancel_and_conditions(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(str(Path(tmp)/'test.sqlite'))
            try:
                t=s.create(ResearchBrief(query='q').model_dump())
                worker,handler=s.get(t['task_id']),s.get(t['task_id'])
                handler['status']='cancelled'; handler['brief']['hard_conditions']=['本地部署']; s.save(handler)
                with self.assertRaises(StaleTaskError): s.save(worker)
                got=s.get(t['task_id'])
                self.assertEqual((got['status'],got['brief']['hard_conditions']),('cancelled',['本地部署']))
            finally: s.db.close()

    def test_wrong_runtime_version_blocks_network_command(self):
        proc=AsyncMock();proc.returncode=0;proc.communicate.return_value=(b'bili, version 9.9.9',b'')
        mock=AsyncMock(return_value=proc)
        from research_service.bilibili import SourceError
        with patch('research_service.bilibili.shutil.which',return_value='bili'),patch('research_service.bilibili.asyncio.create_subprocess_exec',new=mock):
            with self.assertRaises(SourceError) as caught: asyncio.run(Bilibili().call('search','q'))
        self.assertEqual(caught.exception.status,'unconfigured')
        self.assertEqual(mock.call_count,1)
        self.assertEqual(mock.call_args.args,('bili','--version'))


records=[]
def request(path,data=None):
    req=Request('http://127.0.0.1:8765'+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
    try:
        with build_opener(ProxyHandler({})).open(req,timeout=10) as r:
            raw=r.read().decode(); return r.status,json.loads(raw) if 'application/json' in r.headers.get('Content-Type','') else raw
    except HTTPError as e: return e.code,e.read().decode()

def check(name,expected,actual,passed):
    records.append(dict(name=name,expected=expected,actual=actual,status='pass' if passed else 'fail'))

def terminal(task_id):
    for _ in range(30):
        code,task=request('/api/research/'+task_id)
        if task['status'] not in ('queued','running'): return task
        time.sleep(.1)
    raise TimeoutError('task did not settle')

async def mcp_check(task):
    params=StdioServerParameters(command=str(ROOT/'.venv/Scripts/python.exe'),args=['-m','research_service.mcp_server'],cwd=str(ROOT))
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            listed=await session.list_tools()
            result=await session.call_tool('get_research',{'task_id':task['task_id']})
            content=[c.text for c in result.content if c.type=='text']
            got=json.loads(content[0])
            check('MCP stdio same task state','same task/revision/status/source_runs/documents as HTTP',{'task_id':got.get('task_id'),'status':got.get('status'),'tools':[t.name for t in listed.tools]},not result.isError and all(got.get(k)==task.get(k) for k in ('task_id','revision_id','status','source_runs','documents','calls_reserved')))


if __name__=='__main__':
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(UpdatedBehavior))
    code,health=request('/health');check('HTTP health','200',{'code':code,'body':health},code==200)
    code,created=request('/api/research',{'query':'testing-003 zero budget','sources':['bilibili'],'max_source_calls':0})
    check('HTTP create','202 queued with persistent ID',{'code':code,'task_id':created.get('task_id')},code==202 and bool(created.get('task_id')))
    task=terminal(created['task_id'])
    check('HTTP zero quota','partial/quota_exhausted, zero reserved calls',task,task['status']=='partial' and task['calls_reserved']==0 and task['source_runs'][0]['status']=='quota_exhausted')
    code,unknown=request('/api/research',{'query':'testing-003 invalid source','sources':['paid_backend']})
    check('HTTP invalid source','422',{'code':code,'body':unknown},code==422)
    code,unconfigured=request('/api/research',{'query':'testing-003 unavailable source','sources':['x'],'max_source_calls':0})
    x=terminal(unconfigured['task_id'])
    check('HTTP unconfigured source','partial/unconfigured, not empty',x,x['status']=='partial' and x['source_runs'][0]['status']=='unconfigured' and x['calls_reserved']==0)
    for suffix,body in [('',None),('/export',None),('/cancel',{}),('/revise',{'hard_conditions':[]})]:
        code,response=request('/api/research/testing-003-nonexistent'+suffix,body)
        check('HTTP missing '+suffix,'404',{'code':code,'body':response},code==404)
    for fmt in ('json','markdown','invalid'):
        code,export=request('/api/research/'+task['task_id']+'/export?format='+fmt)
        passed=(code==422) if fmt=='invalid' else code==200 and export==(task if fmt=='json' else task['report'])
        check('HTTP export '+fmt,'exact task/report or invalid=422',{'code':code,'matches':passed},passed)
    try: asyncio.run(mcp_check(task))
    except Exception as exc: check('MCP stdio','same task state',type(exc).__name__+': '+str(exc),False)
    evidence=stream.getvalue()
    hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service').glob('*.py')}
    status=dict(role='testing',iteration=3,updated_at=datetime.now(timezone.utc).isoformat(),state='executed',release_verdict='not_ready',offline_run=result.testsRun,offline_failures=len(result.failures)+len(result.errors),http_mcp_checks=len(records),http_mcp_failures=sum(r['status']=='fail' for r in records),remote_source_calls=0,pydantic=pydantic.__version__,source_hashes=hashes,report='reports/testing-003.html',previous_findings='six failing cases now retested with stale-write rejection and CLI version-probe aware fixtures',limits=['HTTP server running source hash cannot be attested through current API','No live Bilibili task repeated; quota-zero tasks only','original GPTR/model/paid-source lifecycle not tested'])
    (ROOT/'reports/testing-003-evidence.json').write_text(json.dumps({'status':status,'checks':records,'unittest':evidence},ensure_ascii=False,indent=2),encoding='utf-8')
    doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 003</title><style>body{font:15px/1.6 system-ui;margin:32px}pre{white-space:pre-wrap}td,th{border:1px solid #bbb;padding:8px}table{border-collapse:collapse}</style><h1>第三轮：固定环境、HTTP及MCP</h1><p>复现：.venv/Scripts/python.exe tests/testing_round003.py。实际使用Pydantic 2.11.5；离线模块测试与实际HTTP/MCP结果分别记录，远端来源请求0次，测试任务持久保存在服务数据库。</p><h2>修复前后</h2><p>第二轮18项中6项未通过。当前源码已增加空值/响应结构保护、时间字段、版本验证及乐观并发控制。首先原样复跑18项（testing-003-before-adaptation.txt）；旧mock不包含版本探测、旧存储测试不接受合法StaleTaskError，故需更新测试夹具。适配后保留全部原检查意图，并新增错误版本不得派发网络命令检查。未更改应用源码。</p><pre>'+html.escape(json.dumps(status,ensure_ascii=False,indent=2))+'</pre><h2>离线完整证据</h2><pre>'+html.escape(evidence)+'</pre><h2>HTTP/MCP完整证据（含预期、实际、任务ID）</h2><pre>'+html.escape(json.dumps(records,ensure_ascii=False,indent=2))+'</pre><p>失败项严重度P1、状态open；通过项仅限本表验证范围。服务端当前API不暴露加载源码hash，磁盘hash不能证明常驻进程已加载同版本。未重复其他线程正在进行的B站真实查询；不以零额度调用证明真实搜索通过。</p></html>'
    (ROOT/'reports/testing-003.html').write_text(doc,encoding='utf-8')
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(status,ensure_ascii=False,indent=2))
