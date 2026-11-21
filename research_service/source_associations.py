"""Conservative observed-source associations, never independent-support proof.

Groups are per explicit criterion (not transitive connected components). No
network, title similarity, keyword/fuzzy match, origin guess or document removal.
"""
import copy
import hashlib
import re
from urllib.parse import urlsplit

MIN_READ_TEXT_CHARS = 512
TEXT_DEPTHS = {'page_text','text_excerpt','full_text','partial_text','pdf_text_layer','transcript','subtitles'}
POLICY = 'Association is not proof of common origin or independent support. Do not count grouped copies as multiple independent confirmations. Ungrouped sources are also independence-unverified.'


def canonical_original_url(value):
    """Only scheme/host case, IDNA and default port; preserve path/query/fragment.

    No HTTP->HTTPS, www stripping, redirects, query sorting/tracker removal,
    percent-decoding, trailing slash removal or fragment removal.
    """
    if not isinstance(value,str) or not value or len(value)>4096 or re.search(r'[\x00-\x20\x7f\\]',value):return None
    try:
        parts=urlsplit(value)
        if parts.scheme.lower() not in ('http','https') or not parts.hostname or parts.username is not None or parts.password is not None:return None
        host=parts.hostname.encode('idna').decode('ascii').lower()
        if '%' in host:return None
        port=parts.port
        authority='['+host+']' if ':' in host else host
        if port is not None and port != (443 if parts.scheme.lower()=='https' else 80):authority+=':'+str(port)
        # Keep the exact suffix, including empty query/fragment delimiters.
        match=re.match(r'^[A-Za-z][A-Za-z0-9+.-]*://[^/?#]+(.*)$',value)
        if not match:return None
        suffix=match.group(1)
        if not suffix or suffix[0] in '?#':suffix='/'+suffix
        return parts.scheme.lower()+'://'+authority+suffix
    except (ValueError,UnicodeError):return None


def read_text_basis(doc):
    if doc.get('read_depth') not in TEXT_DEPTHS:return None
    for field in ('content','description'):
        value=doc.get(field)
        if isinstance(value,str) and sum(not c.isspace() for c in value)>=MIN_READ_TEXT_CHARS:
            return value,field
    return None


def patent_family_basis(doc):
    # The current pinned adapter preserves the observed provider field in raw.
    # Unknown provider namespaces are intentionally not cross-matched.
    if doc.get('platform')!='patents' or doc.get('provider')!='serpapi' or doc.get('backend_version')!='serpapi-google-patents-v1':return None
    raw=doc.get('raw');value=raw.get('family_id') if isinstance(raw,dict) else None
    family=doc.get('family_id')
    if not isinstance(value,str) or not isinstance(family,str) or value.strip()!=family or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',family):return None
    return family


def build_associations(documents):
    buckets={};family_status={}
    def add(kind,key,reason,doc,locator):
        identifier='sg_'+hashlib.sha256((kind+'\0'+key).encode('utf-8')).hexdigest()[:24]
        group=buckets.setdefault(identifier,{'group_id':identifier,'basis':kind,'reason':reason,'independence':'unverified','members':[]})
        group['members'].append({'document_id':doc['document_id'],'evidence_ids':list(doc.get('evidence_ids',[])),
                                 'basis_locator':locator,'read_depth':doc.get('read_depth')})
    for doc in documents:
        url=canonical_original_url(doc.get('url'))
        if url:add('same_original_url',url,{'normalized_url':url,'normalization':'scheme/host case, IDNA, default port, empty path only; exact query/fragment retained'},doc,{'field':'url'})
        body=read_text_basis(doc)
        if body:
            text,field=body;digest=hashlib.sha256(text.encode('utf-8')).hexdigest()
            add('exact_read_text',digest,{'sha256':digest,'characters':len(text),'min_non_whitespace_characters':MIN_READ_TEXT_CHARS,
                                        'scope':'exact collected body/excerpt only; no whitespace or case normalization'},doc,{'field':field,'start':0,'end':len(text)})
        family=patent_family_basis(doc)
        if doc.get('platform')=='patents':family_status[doc['document_id']]='provider_field_observed_not_verified' if family else 'unknown'
        if family:add('reported_patent_family','serpapi-google-patents:'+family,{'provider_namespace':'serpapi-google-patents','family_id':family,'scope':'explicit matching raw.family_id; family and independence not independently verified'},doc,{'field':'raw.family_id'})
    groups=[]
    for group in buckets.values():
        members={m['document_id']:m for m in group['members']}
        if len(members)<2:continue
        group['members']=[members[k] for k in sorted(members)]
        groups.append(group)
    return {'groups':sorted(groups,key=lambda g:g['group_id']),'independence':'unverified','policy':POLICY,'patent_family_status':family_status}


def archive_associations(task):
    previous=task.get('source_groups_revision_id')
    if previous is None or previous==task['revision_id'] or not task.get('source_groups'):return
    history=task.setdefault('source_group_history',[])
    if any(item['revision_id']==previous for item in history):return
    refs={eid for g in task['source_groups'] for m in g['members'] for eid in m['evidence_ids']}
    history.append({'revision_id':previous,'groups':copy.deepcopy(task['source_groups']),
                    'evidence':copy.deepcopy([e for e in task.get('evidence',[]) if e['evidence_id'] in refs]),'independence':'unverified'})


def apply_associations(task):
    result=build_associations(task['documents'])
    task['source_groups']=result['groups'];task['source_groups_revision_id']=task['revision_id']
    task['source_independence']={'status':'unverified','policy':POLICY}
    for doc in task['documents']:
        doc['source_group_ids']=[g['group_id'] for g in result['groups'] if any(m['document_id']==doc['document_id'] for m in g['members'])]
        doc['source_independence']='unverified'
        if doc.get('platform')=='patents':doc['patent_family_status']=result['patent_family_status'][doc['document_id']]
    return result
