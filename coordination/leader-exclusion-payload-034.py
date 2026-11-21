import json, urllib.request
from pathlib import Path
from research_service.gptr import safe_source_payload
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/leader-exclusion-payload-034.json'
if OUT.exists():raise SystemExit('Failure evidence already exists; refuse overwrite.')
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open('http://127.0.0.1:8765/api/research/26b66aa8c37b419a92b70957492f4d25',timeout=10) as response:task=json.load(response)
payload=safe_source_payload(task)
excluded=[a['document_id'] for a in task['assessments'] if a['disposition'].startswith('excluded_')]
present=[d['document_id'] for d in payload['documents']]
record={'task_id':task['task_id'],'revision_id':task['revision_id'],'kind':'read_existing_task_and_build_model_payload_only','excluded_document_ids':excluded,'model_payload_document_ids':present,'excluded_still_in_payload':[i for i in excluded if i in present],'payload_has_per_document_exclusion_status':any('disposition' in d for d in payload['documents']),'source_calls_added':0,'model_calls':0,'claim_limit':'Payload admission only; no actual model report generated.'}
OUT.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(record))
