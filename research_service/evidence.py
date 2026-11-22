"""Deterministic traceability, not semantic claims from metadata."""
import hashlib
import json
from datetime import datetime, timezone
from .evidence_windows import windows, rank_refs, coverage, PER_DOCUMENT, PER_TASK
from .source_associations import archive_associations, apply_associations


def date_disposition(doc, brief):
    lower, upper = brief.get('date_from'), brief.get('date_to')
    if not lower and not upper:
        return 'not_requested'
    value = doc.get('published_at')
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            day = datetime.fromtimestamp(value, timezone.utc).date().isoformat()
        elif isinstance(value, str):
            day = datetime.fromisoformat(value.replace('Z', '+00:00')).date().isoformat()
        else:
            return 'unknown'
    except (ValueError, OverflowError, OSError):
        return 'unknown'
    return 'outside_range' if (lower and day < lower) or (upper and day > upper) else 'within_range'


def materialize(task):
    archive_associations(task)
    # Preserve original order while replacing a repeated ID with the newest read.
    task['documents'] = list({d['document_id']: d for d in task['documents']}.values())
    evidence, assessments = [], []
    candidates, field_sets = {}, {}
    for doc in task['documents']:
        fields = [('title', doc.get('title'), {})]
        if doc.get('platform') == 'local' and doc.get('segments'):
            for index, segment in enumerate(doc['segments']):
                fields.append((f'segments[{index}].text', segment.get('text'), {k: segment[k] for k in ('page', 'line_start', 'line_end') if k in segment}))
        else:
            fields.append(('description', doc.get('description'), {}))
            if isinstance(doc.get('content'),str) and doc['content'] != doc.get('description'):
                fields.append(('content',doc['content'],{}))
        fields += [(f'claims[{index}]', claim, {'claim_index': index + 1}) for index, claim in enumerate(doc.get('claims', []))]
        fields = [(field,text,location) for field,text,location in fields if isinstance(text,str) and text.strip()]
        field_sets[doc['document_id']] = fields
        doc['content_hash'] = hashlib.sha256(json.dumps({'raw':doc.get('raw'),'citation_fields':[(f,t) for f,t,_ in fields]},sort_keys=True,ensure_ascii=False).encode('utf-8')).hexdigest()
        refs = [ref for field,text,location in fields for ref in windows(doc,field,text,location)]
        candidates[doc['document_id']] = rank_refs(refs,task['brief'])[:PER_DOCUMENT]
        text = (str(doc.get('title', '')) + '\n' + str(doc.get('description', ''))).casefold()
        excluded = [term for term in task['brief']['exclusions'] if term.strip() and term.casefold() in text]
        date_match = date_disposition(doc, task['brief'])
        assessments.append(dict(document_id=doc['document_id'], disposition='excluded_literal_match' if excluded else 'excluded_date' if date_match == 'outside_range' else 'unassessed', date_status=date_match,
                                literal_exclusions=excluded, revision_id=task['revision_id'],
                                conditions=[dict(condition=c, status='unknown', evidence_ids=[], reason='Not semantically verified from the available reading depth.') for c in task['brief']['hard_conditions']]))
    chosen=[]
    for index in range(PER_DOCUMENT):
        for doc in task['documents']:
            queue=candidates[doc['document_id']]
            if index<len(queue) and len(chosen)<PER_TASK:chosen.append(queue[index])
    for doc in task['documents']:
        fields=field_sets[doc['document_id']];order={field:index for index,(field,_,_) in enumerate(fields)}
        refs=sorted((r for r in chosen if r['document_id']==doc['document_id']),key=lambda r:(order[r['locator']['field']],r['locator']['start']))
        doc['evidence_ids']=[r['evidence_id'] for r in refs]
        doc['evidence_coverage']=coverage(fields,refs)
        if not doc['evidence_coverage']['complete']:doc['evidence_coverage']['gap_reason']='window_caps_or_blank_text; unquoted text is not assessed'
        evidence.extend(refs)
    task['evidence_schema_version']=2
    task['evidence_coverage']={'schema_version':2,'stored_windows':len(evidence),'task_limit':PER_TASK,'complete':all(d['evidence_coverage']['complete'] for d in task['documents']),'fact_verified':False}
    task['evidence'], task['assessments'] = evidence, assessments
    apply_associations(task)
    return task
