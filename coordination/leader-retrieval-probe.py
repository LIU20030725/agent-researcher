"""Offline source-order coverage probe; no model or network."""
import hashlib
import html
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from research_service import gptr_worker as worker
source=ROOT/'research_service/gptr_worker.py'
before=hashlib.sha256(source.read_bytes()).hexdigest()
worker._documents=[dict(document_id=f'fixture:{i}',platform='web' if i<5 else 'patents',url=f'https://example.org/{i}',title=f'generic {i}' if i<5 else 'specific patent claims',description='generic' if i<5 else 'unique patent evidence',read_depth='page_text' if i<5 else 'claims') for i in range(6)]
queries=['generic','specific patent claims','unique patent evidence']
observations={q:[r['url'] for r in worker.SavedEvidenceRetriever(q).search(5)] for q in queries}
result=dict(source_before=before,source_after=hashlib.sha256(source.read_bytes()).hexdigest(),observations=observations,omitted_patent_in_every_query=all('https://example.org/5' not in urls for urls in observations.values()),network_calls=0,model_calls=0)
path=ROOT/'reports/leader-retrieval-021.json'
if not path.exists():
    path.write_text(json.dumps(result,indent=2),encoding='utf-8')
    (ROOT/'reports/leader-retrieval-021.html').write_text('<!doctype html><meta charset="utf-8"><title>报告来源覆盖复核</title><style>body{font:16px/1.7 system-ui;max-width:1000px;margin:40px auto}pre{white-space:pre-wrap}</style><h1>固定前五条使后续来源静默遗漏</h1><p>P1 open。真实SavedEvidenceRetriever对三个不同查询始终返回保存顺序的前五条；第六条是唯一专利证据，即使查询专门针对专利仍未返回。worker同时将MAX_SEARCH_RESULTS_PER_QUERY设为最多5。此探针只证明候选检索截断，未运行真实模型，不声称已观测错误报告。</p><p>预期：查询相关性与跨来源覆盖有明确策略；未进入报告上下文的资料可见且不能被当作已综合。修复应避免固定顺序让某来源永久不可见，保留输入预算硬上限并报告实际纳入/遗漏ID。不可通过无限增大上下文或预算绕过问题。</p><p>复现：.venv/Scripts/python.exe coordination/leader-retrieval-probe.py。纯合成6条资料，无网络/模型。</p><pre>'+html.escape(json.dumps(result,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result))
