"""Candidate-only snapshot probe; actual report-prompt coverage is a separate gate."""
import hashlib,html,json,sys
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import gptr_worker as worker
docs=[{'document_id':f'web:{i}','platform':'web','url':f'https://example.invalid/{i}','title':'General industry','description':'General unrelated company news','read_depth':'page_text'} for i in range(5)]
patent={'document_id':'patents:unique','platform':'patents','url':'https://example.invalid/unique-patent','title':'Unique industrial inspection patent','description':'Specific patent claims','claims':['UNIQUE_CLAIM_SENTINEL local inspection claim'],'read_depth':'claims'}
docs.append(patent)
source=ROOT/'research_service/gptr_worker.py';before=hashlib.sha256(source.read_bytes()).hexdigest()
records=[]
for order,items in [('patent_last',docs),('patent_first',[patent]+docs[:-1])]:
    for query in ('unique industrial inspection patent claims','UNIQUE_CLAIM_SENTINEL'):
        with patch.object(worker,'_documents',items):
            got=worker.SavedEvidenceRetriever(query).search(max_results=5)
        selected=[r['url'] for r in got];included=patent['url'] in selected
        records.append({'order':order,'query':query,'selected_urls':selected,'unique_patent_selected':included,'status':'pass' if included else 'fail'})
after=hashlib.sha256(source.read_bytes()).hexdigest()
data={'role':'testing','iteration':21,'updated_at':datetime.now(timezone.utc).isoformat(),'scope':'candidate selection only','source_hash_before':before,'source_hash_after':after,'source_stable':before==after,'records':records,'report':'reports/testing-021.html','network_calls':0,'model_calls':0,'actual_model_context_coverage':'not_tested_this_round','omission_visibility':'awaiting author coverage record contract; silent five-result slice is not proof of report coverage','release_verdict':'not_ready'}
(ROOT/'reports/testing-021-evidence.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
doc='<!doctype html><html lang="zh"><meta charset="utf-8"><title>Testing 021</title><style>body{font:15px/1.7 system-ui;margin:32px}pre{white-space:pre-wrap}</style><h1>候选顺序与唯一后置证据</h1><p>复现：.venv/Scripts/python.exe tests/testing_retrieval_021.py。实际SavedEvidenceRetriever，6条合成记录、唯一专利放首/尾交换，两个相关查询，5条结果限制。无网络或模型。</p><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre><p>失败为P1候选选择问题open；不是对模型context的推测。作者释放策略/覆盖记录后需用实际worker假传输观察报告提示中的唯一证据，并验证裁剪后的遗漏清单，不能以候选入选自动宣布已进入模型。</p><p>testing-020记录15项纯函数与4模式worker检查，但期间源码改变，保留其混合快照限制；不是最新版稳定验收。</p></html>'
(ROOT/'reports/testing-021.html').write_text(doc,encoding='utf-8')
status_path=ROOT/'coordination/testing-status.json'
status=json.loads(status_path.read_text(encoding='utf-8'));status['retrieval_candidate_probe']=data;status_path.write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(data,ensure_ascii=False,indent=2))
