"""Deterministic current-brief exclusions; never trust cached assessments."""
import copy
from .evidence import date_disposition
from .domains import matches_domains


def exclusion_record(doc, brief):
    text = (str(doc.get('title', '')) + '\n' + str(doc.get('description', ''))).casefold()
    terms = [term for term in brief.get('exclusions', []) if term.strip() and term.casefold() in text]
    reasons = []
    if terms:
        reasons.append({'kind': 'excluded_literal_match', 'terms': terms, 'fields': ['title', 'description']})
    if date_disposition(doc, brief) == 'outside_range':
        reasons.append({'kind': 'excluded_date', 'published_at': doc.get('published_at'), 'date_from': brief.get('date_from'), 'date_to': brief.get('date_to')})
    if doc.get('platform') == 'web' and not matches_domains(doc.get('url'), brief.get('query_domains', [])):
        reasons.append({'kind': 'excluded_domain_scope'})
    return {'document_id': doc['document_id'], 'reasons': reasons} if reasons else None


def filter_payload(payload):
    result = copy.deepcopy(payload)
    excluded = {r['document_id']: r for r in result.get('source_selection', {}).get('excluded', [])}
    documents = []
    for doc in result['documents']:
        record = exclusion_record(doc, result['brief'])
        if record:
            excluded[doc['document_id']] = record
        else:
            documents.append(doc)
            excluded.pop(doc['document_id'], None)
    allowed = {d['document_id'] for d in documents}
    result['documents'] = documents
    result['evidence'] = [e for e in result.get('evidence', []) if e.get('document_id') in allowed]
    refs = {e['evidence_id'] for e in result['evidence']}
    groups = []
    for group in result.get('source_associations', {}).get('groups', []):
        members = [m for m in group['members'] if m['document_id'] in allowed]
        if not members:
            continue
        group['omitted_member_count'] = group.get('omitted_member_count', 0) + len(group['members']) - len(members)
        for member in members:
            member['evidence_ids'] = [i for i in member.get('evidence_ids', []) if i in refs]
        group['members'] = members
        groups.append(group)
    if 'source_associations' in result:
        result['source_associations']['groups'] = groups
    for doc in documents:
        doc['evidence_ids'] = [i for i in doc.get('evidence_ids', []) if i in refs]
        doc['source_group_ids'] = [g['group_id'] for g in groups if any(m['document_id'] == doc['document_id'] for m in g['members'])]
    relation = result.get('source_selection', {}).get('historical_report_relationship')
    result['source_selection'] = {'policy': 'current brief literal title/description + publication date + web domain; unknown dates remain eligible; cached assessments ignored',
        'eligible_document_ids': [d['document_id'] for d in documents], 'excluded': list(excluded.values()),
        'excluded_document_ids': list(excluded), 'exclusion_is_not_retriever_omission': True}
    if relation:
        result['source_selection']['historical_report_relationship'] = relation
    return result
