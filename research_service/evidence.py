"""Deterministic traceability, not semantic claims from metadata."""
import hashlib
import json
from datetime import datetime, timezone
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
    seen = set()
    for doc in task['documents']:
        content = doc.get('raw')
        if content is None:
            content = {k: doc.get(k) for k in ('document_id', 'title', 'description', 'segments', 'claims', 'published_at', 'read_depth', 'sha256')}
        doc['content_hash'] = hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
        fields = [('title', doc.get('title'), {})]
        if doc.get('platform') == 'local' and doc.get('segments'):
            for index, segment in enumerate(doc['segments']):
                fields.append((f'segments[{index}].text', segment.get('text'), {k: segment[k] for k in ('page', 'line_start', 'line_end') if k in segment}))
        else:
            fields.append(('description', doc.get('description'), {}))
        fields += [(f'claims[{index}]', claim, {'claim_index': index + 1}) for index, claim in enumerate(doc.get('claims', []))]
        doc_evidence = []
        for field, content, location in fields:
            if not isinstance(content, str) or not content.strip():
                continue
            quote = content[:1200]
            if 'line_start' in location:
                location = {**location, 'line_end': location['line_start'] + max(0, len(quote.splitlines()) - 1)}
            identifier = hashlib.sha256((doc['document_id'] + '\0' + field + '\0' + quote).encode('utf-8')).hexdigest()[:24]
            if identifier in seen:
                continue
            seen.add(identifier)
            evidence.append(dict(evidence_id=identifier, document_id=doc['document_id'], quote=quote,
                                 locator={'field': field, 'start': 0, 'end': len(quote), **location},
                                 read_depth=doc['read_depth'], supports='observed_source_text_only',
                                 unknowns=['No semantic condition judgment has been verified.']))
            doc_evidence.append(identifier)
        doc['evidence_ids'] = doc_evidence
        text = (str(doc.get('title', '')) + '\n' + str(doc.get('description', ''))).casefold()
        excluded = [term for term in task['brief']['exclusions'] if term.strip() and term.casefold() in text]
        date_match = date_disposition(doc, task['brief'])
        assessments.append(dict(document_id=doc['document_id'], disposition='excluded_literal_match' if excluded else 'excluded_date' if date_match == 'outside_range' else 'unassessed', date_status=date_match,
                                literal_exclusions=excluded, revision_id=task['revision_id'],
                                conditions=[dict(condition=c, status='unknown', evidence_ids=[], reason='Not semantically verified from the available reading depth.') for c in task['brief']['hard_conditions']]))
    task['evidence'], task['assessments'] = evidence, assessments
    apply_associations(task)
    return task
