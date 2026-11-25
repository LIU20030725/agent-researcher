"""Strict OPS fulltext availability and constituent parsing, no transport."""
import re
from .bilibili import SourceError

def elements(node,name):return [item for item in node.iter() if item.tag.rsplit('}',1)[-1]==name]
def text(node):return ' '.join(''.join(node.itertext()).split())
def identity(node):
    identities=[]
    for reference in elements(node,'publication-reference'):
        for doc in elements(reference,'document-id'):
            parts=[]
            for key in ('country','doc-number','kind'):
                fields=elements(doc,key)
                parts.append(text(fields[0]) if len(fields)==1 else '')
            value=''.join(parts).upper()
            if all(parts) and re.fullmatch(r'[A-Z]{2}[A-Z0-9]{3,30}',value):identities.append(value)
    return set(identities)

def availability(root,publication):
    envelopes=elements(root,'fulltext-inquiry')
    if len(envelopes)!=1:raise SourceError('failed','OPS availability envelope is missing or ambiguous.')
    rows=elements(envelopes[0],'inquiry-result')
    matched=[row for row in rows if identity(row)=={publication}]
    if rows and not matched:raise SourceError('failed','OPS fulltext availability publication does not match the searched version.')
    if len(matched)>1:raise SourceError('failed','Ambiguous OPS availability record.')
    available={}
    for row in matched:
        for entry in elements(row,'fulltext-instance'):
            kind=entry.get('desc');language=entry.get('lang','').lower()
            if kind not in ('claims','description') or entry.get('system')!='ops.epo.org':continue
            if not re.fullmatch(r'[a-z]{2,3}',language):continue
            if not any(text(fmt)=='text-only' for fmt in elements(entry,'fulltext-format')):continue
            available.setdefault(kind,[]).append(language)
    return {kind:sorted(set(languages)) for kind,languages in available.items()}

def constituent(root,publication,kind,languages,url):
    documents=[doc for doc in elements(root,'fulltext-document') if identity(doc)=={publication}]
    if not documents:raise SourceError('failed','OPS fulltext publication does not match the searched version.')
    candidates=[]
    for doc in documents:
        for node in elements(doc,kind):
            language=(node.get('lang') or doc.get('lang') or '').lower()
            if language in languages:candidates.append((language,node))
    if not candidates:raise SourceError('no_content','OPS did not return the advertised constituent language.')
    candidates.sort(key=lambda pair:(pair[0]!='en',pair[0]))
    language,node=candidates[0]
    entries=[];budget=40000 if kind=='claims' else 60000
    units=elements(node,'claim' if kind=='claims' else 'p')
    if not units:raise SourceError('no_content','OPS constituent contained no readable claims or paragraphs.')
    extracted=0;retained=0
    for index,unit in enumerate(units):
        value=text(unit);extracted+=len(value)
        if not value or retained>=budget or len(entries)>=500:continue
        kept=value[:budget-retained];retained+=len(kept)
        entries.append({'index':index+1,'number':unit.get('num'),'id':unit.get('id'),'text':kept,'content_truncated':len(kept)<len(value)})
    if not entries:raise SourceError('no_content','OPS constituent yielded no readable text.')
    return {'kind':kind,'language':language,'url':url,'publication_number':publication,'entries':entries,
            'content':'\n\n'.join(entry['text'] for entry in entries),'read_depth':'claims' if kind=='claims' else 'partial_text',
            'content_truncated':retained<extracted,'extracted_characters':extracted,'retained_characters':retained,
            'entries_available':len(units),'entries_retained':len(entries),'drawings_read':False,'legal_status_read':False}
