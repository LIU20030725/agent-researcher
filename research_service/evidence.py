"""Deterministic traceability, not semantic claims from metadata."""
import hashlib
import json


def materialize(task):
    evidence, assessments = [], []
    seen = set()
    for doc in task['documents']:
        content = doc.get('raw', {k: doc.get(k) for k in ('document_id', 'title', 'description', 'claims', 'published_at', 'read_depth')})
        doc['content_hash'] = hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
        fields = [('title', doc.get('title')), ('description', doc.get('description'))]
        fields += [(f'claims[{index}]', claim) for index, claim in enumerate(doc.get('claims', []))]
        doc_evidence = []
        for field, content in fields:
            if not isinstance(content, str) or not content.strip():
                continue
            quote = content[:1200]
            identifier = hashlib.sha256((doc['document_id'] + '\0' + field + '\0' + quote).encode('utf-8')).hexdigest()[:24]
            if identifier in seen:
                continue
            seen.add(identifier)
            evidence.append(dict(evidence_id=identifier, document_id=doc['document_id'], quote=quote,
                                 locator={'field': field, 'start': 0, 'end': len(quote)},
                                 read_depth=doc['read_depth'], supports='observed_source_text_only',
                                 unknowns=['No semantic condition judgment has been verified.']))
            doc_evidence.append(identifier)
        doc['evidence_ids'] = doc_evidence
        text = (str(doc.get('title', '')) + '\n' + str(doc.get('description', ''))).casefold()
        excluded = [term for term in task['brief']['exclusions'] if term.strip() and term.casefold() in text]
        assessments.append(dict(document_id=doc['document_id'], disposition='excluded_literal_match' if excluded else 'unassessed',
                                literal_exclusions=excluded, revision_id=task['revision_id'],
                                conditions=[dict(condition=c, status='unknown', evidence_ids=[], reason='Not semantically verified from the available reading depth.') for c in task['brief']['hard_conditions']]))
    task['evidence'], task['assessments'] = evidence, assessments
    return task
