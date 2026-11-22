"""Independent synthetic provenance fixtures, not host execution receipts."""
import copy
A='https://example.com/A';B='https://example.com/B';C='https://example.com/C'
def candidate(id,url,selected=True,rank=1):return dict(result_id=id,rank=rank,url=url,title='HOST_TITLE_ONLY',snippet='HOST_SNIPPET_ONLY <img src="https://evil.invalid/pixel" onerror="window.probe=1">',selected=selected,selection_reason='explicit selection')
def run(id,items):return dict(run_id=id,query='discovery fixture',observed_at='2026-11-22T08:00:00Z',tool_name='synthetic.tool',call_reference=None,reference_kind='unavailable',outcome='results',results=items,returned_count=len(items),omitted_count=0,receipt_hash=None)
def brief(urls=None,budget=2):
 urls=[A,B] if urls is None else urls
 items=[candidate('c'+str(i),u,True,i+1) for i,u in enumerate(urls)]+[candidate('unselected',C,False,len(urls)+1)]
 return dict(query='Independent provenance fixture',sources=['web'],source_urls=urls,hard_conditions=['BODY_ONLY supports source statement'],max_source_calls=budget,max_results=1,generate_report=False,discovery_mode='host_discovered',host_discovery=dict(schema_version=1,host='codex',trust='host_attested',runs=[run('r0',items)],accounting=dict(host_tool_calls_observed=1,underlying_provider_requests=None,non_token_fee_status='unknown',fee_basis_reference=None)))
def changed(path,value):
 b=brief();target=b
 for part in path[:-1]:target=target[part]
 target[path[-1]]=value;return b
