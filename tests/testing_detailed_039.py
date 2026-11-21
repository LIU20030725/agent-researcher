import hashlib,html,json,uuid
from pathlib import Path
import testing_detailed_037 as base
ROOT=base.ROOT
paths=list((ROOT/'research_service').glob('*.py'));before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
folder=ROOT/'tests'/('detailed-039-'+uuid.uuid4().hex[:8]);folder.mkdir()
details=[base.case(folder,'success'),base.case(folder,'invalid','invalid')]
trace=base.readlines(folder/'success/trace.jsonl');parser=[x for x in trace if x['function'] in ('parse_result','_parse_obj')]
err=(folder/'invalid/stderr-synthetic-only.txt').read_text(encoding='utf-8',errors='replace')
after={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
data=dict(role='testing',iteration=39,records=base.records,source_stable=before==after,hashes_before=before,hashes_after=after,parser_execution=parser,privacy_failure=dict(severity='P1',status='open',marker='PRIVATE_MODEL_RESPONSE_SENTINEL',occurrences=err.count('PRIVATE_MODEL_RESPONSE_SENTINEL'),log=str(folder/'invalid/stderr-synthetic-only.txt')),report='reports/testing-039.html',release_verdict='not_ready',limits=['037 parser instrumentation only saw get_format_instructions due threadpool;039 adds threading profiler and explicitly checks parse_result/_parse_obj','Original037 failures and real killed-worker fixture retained; no application changes','Synthetic model text only in saved failure log, no actual credentials or source data'])
(ROOT/'reports/testing-039-evidence.json').write_text(json.dumps(dict(result=data,details=details),ensure_ascii=False,indent=2),encoding='utf-8')
(ROOT/'reports/testing-039.html').write_text('<!doctype html><meta charset="utf-8"><h1>Detailed解析器线程观测与日志P1</h1><p>复现：.venv/Scripts/python.exe tests/testing_detailed_039.py。原037保留；加强线程池parser观测，不重跑无关边界。无效子主题应失败且不得记录响应文本；实际stderr含合成模型哨兵，P1 open。完整成功调用链与7次共享账本另列。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
(ROOT/'coordination/testing-status.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'records':base.records,'parser_events':len(parser),'privacy_marker_count':err.count('PRIVATE_MODEL_RESPONSE_SENTINEL'),'stable':before==after},ensure_ascii=False,indent=2))
