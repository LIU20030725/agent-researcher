"""Offline audit only: saved public README export and synthetic source records."""
import copy
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research_service.evidence import materialize
from research_service.assessment import build_assessment_messages, _quote_matches

paths = ['research_service/evidence.py', 'research_service/assessment.py', 'research_service/gptr_worker.py', 'research_service/gptr.py', 'research_service/local.py', 'research_service/web.py', 'research_service/patents.py', 'research_service/service.py']
def hashes():
    return {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}

before = hashes()
task = json.loads((ROOT/'reports/local-representative-export.json').read_text(encoding='utf-8'))
doc = task['documents'][0]
text = doc['segments'][0]['text']
needle = 'Install Python 3.12 or later.'
offset = text.index(needle)
messages = build_assessment_messages(task['brief'], task['documents'], task['evidence'])
line = 1 + text[:offset].count('\n')
candidate = dict(evidence_id='offline-candidate-not-persisted', document_id=doc['document_id'], quote=needle,
                 locator=dict(field='segments[0].text',start=offset,end=offset+len(needle),line_start=line,line_end=line),read_depth=doc['read_depth'])

def synthetic(platform, **extra):
    return {'revision_id': 1, 'brief': {'hard_conditions': ['technical body requirement'], 'exclusions': []},
            'documents':[dict(document_id='synthetic:'+platform,platform=platform,title='Synthetic title',read_depth='page_text' if platform=='web' else 'claims',**extra)]}

marker='TECHNICAL_BODY_ONLY'
web = materialize(synthetic('web',description='A'*1300+marker,content='A'*1300+marker))
patent = materialize(synthetic('patents',description='Abstract',claims=['A'*1300+marker]))
shift = synthetic('web',description='unchanged first evidence'+ 'A'*1300)
old = materialize(copy.deepcopy(shift))
shift['documents'][0]['description'] += 'changed tail'
new = materialize(copy.deepcopy(shift))
result = {
    'mode':'offline pure functions; saved public README export + synthetic dictionaries; no app import, DB, network or model',
    'hashes_before':before,
    'sample':{'text_chars':len(text),'lines':len(text.splitlines()),'evidence_count':len(task['evidence']),
              'body_evidence':[{'id':e['evidence_id'],'locator':e['locator']} for e in task['evidence'] if e['locator']['field']!='title'],
              'probe_text':needle,'probe_offset':offset,'probe_line':line,
              'probe_in_assessment_prompt':needle in messages[1]['content'],
              'nonzero_offset_candidate_validates':_quote_matches(doc,candidate),
              'candidate_exists_in_saved_evidence':any(e['quote']==needle for e in task['evidence']),
              'assessment_prompt_bytes':len(json.dumps(messages,ensure_ascii=False).encode())},
    'synthetic':{'web_tail_in_evidence':any(marker in e['quote'] for e in web['evidence']),
                 'claim_tail_in_evidence':any(marker in e['quote'] for e in patent['evidence']),
                 'same_prefix_changed_tail_reuses_evidence_id':old['documents'][0]['evidence_ids']==new['documents'][0]['evidence_ids'],
                 'changed_tail_changes_content_hash':old['documents'][0]['content_hash']!=new['documents'][0]['content_hash']},
    'hashes_after':hashes(),'network_calls':0,'model_calls':0,'source_calls':0,
}
assert result['sample']['probe_in_assessment_prompt'] is False
assert result['sample']['nonzero_offset_candidate_validates'] is True
assert before == result['hashes_after']
(ROOT/'reports/architecture-evidence-coverage-001.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if not k.startswith('hashes')},ensure_ascii=False,indent=2))
