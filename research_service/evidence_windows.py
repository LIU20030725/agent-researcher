"""Bounded deterministic excerpts and selection; text matches are not fact support."""
import hashlib
import json
import re

WINDOW=1200
OVERLAP=120
PER_DOCUMENT=32
PER_TASK=240
MODEL_EVIDENCE_BYTES=96000


def line_span(value,start,end,base=1):
    boundaries=[m.end() for m in re.finditer(r'\r\n|[\n\r\v\f\x85\u2028\u2029]',value)]
    return base+sum(x<=start for x in boundaries),base+sum(x<end for x in boundaries)


def terms(text):
    value=text.casefold()
    result=set(re.findall(r'[a-z0-9_]{2,}',value))
    for run in re.findall(r'[\u3400-\u9fff]+',value):
        result.update(run[i:i+2] for i in range(max(1,len(run)-1)))
    return result


def rank_refs(refs,brief):
    """First/middle/last per field, then lexical ranking; no semantic judgment."""
    wanted=terms(' '.join([brief.get('query',''),*brief.get('hard_conditions',[]),*brief.get('outline',[])]))
    fields={}
    for ref in refs:fields.setdefault(ref['locator']['field'],[]).append(ref)
    queues=[]
    for group in fields.values():
        chosen=[]
        for index in (0,len(group)//2,len(group)-1):
            if group[index] not in chosen:chosen.append(group[index])
        rest=[r for r in group if r not in chosen]
        rest.sort(key=lambda r:(-len(wanted & terms(r['quote'])),r['locator']['start']))
        queues.append(chosen+rest)
    return [queue[i] for i in range(max(map(len,queues),default=0)) for queue in queues if i<len(queue)]


def select_model_evidence(brief,documents,evidence):
    """Selection is explicit and shared by report and assessment payloads."""
    queues=[rank_refs([r for r in evidence if r['document_id']==d['document_id']],brief) for d in documents]
    selected=[];used=2
    for i in range(max(map(len,queues),default=0)):
        for queue in queues:
            if i>=len(queue):continue
            ref=queue[i];size=len(json.dumps(ref,ensure_ascii=False,separators=(',',':')).encode('utf-8'))+1
            if used+size<=MODEL_EVIDENCE_BYTES and len(selected)<PER_TASK:
                selected.append(ref);used+=size
    ids={r['evidence_id'] for r in selected}
    return [r for r in evidence if r['evidence_id'] in ids],dict(policy='bounded_field_representatives_then_lexical_ranking_not_fact_support',byte_limit=MODEL_EVIDENCE_BYTES,encoded_evidence_bytes=used,selected_ids=[r['evidence_id'] for r in evidence if r['evidence_id'] in ids],omitted_ids=[r['evidence_id'] for r in evidence if r['evidence_id'] not in ids],complete=len(ids)==len(evidence),fact_verified=False)


def windows(doc,field,content,location):
    digest=hashlib.sha256(content.encode('utf-8')).hexdigest();result=[];start=0
    while start<len(content):
        end=min(start+WINDOW,len(content));quote=content[start:end]
        if quote.strip():
            key=(doc['document_id']+'\0'+field+'\0'+quote) if start==0 else '\0'.join([doc['document_id'],'v2',field,str(start),str(end),quote])
            base=location.get('line_start',1);first,last=line_span(content,start,end,base)
            locator={**location,'field':field,'start':start,'end':end,'line_start':first,'line_end':last}
            result.append(dict(evidence_id=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24],document_id=doc['document_id'],quote=quote,locator=locator,read_depth=doc['read_depth'],evidence_schema_version=2,source_field_hash=digest,supports='observed_source_text_only',unknowns=['No semantic condition judgment has been verified.']))
        if end==len(content):break
        start=end-OVERLAP
    return result


def coverage(fields,refs):
    records=[]
    for field,text,_ in fields:
        intervals=[]
        for ref in sorted((r for r in refs if r['locator']['field']==field),key=lambda r:r['locator']['start']):
            start,end=ref['locator']['start'],ref['locator']['end']
            if intervals and start<=intervals[-1][1]:intervals[-1][1]=max(end,intervals[-1][1])
            else:intervals.append([start,end])
        cursor=0;missing=[]
        for start,end in intervals:
            if start>cursor:missing.append([cursor,start])
            cursor=end
        if cursor<len(text):missing.append([cursor,len(text)])
        records.append(dict(field=field,read_chars=len(text),covered_chars=sum(b-a for a,b in intervals),covered_ranges=intervals,omitted_ranges=missing))
    return dict(schema_version=2,fields=records,read_chars=sum(r['read_chars'] for r in records),covered_chars=sum(r['covered_chars'] for r in records),complete=all(not r['omitted_ranges'] for r in records),stored_windows=len(refs),per_document_limit=PER_DOCUMENT,task_limit=PER_TASK,scope='enumerated_source_fields_not_verified_reading_or_semantic_support')
