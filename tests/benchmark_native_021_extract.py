"""Postprocess recorded native artifacts only; never invent citation URLs or call tools."""
import hashlib,html,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'work/benchmark-20261123/native'
events=[]
for line in (OUT/'events.jsonl').read_text(encoding='utf8').splitlines():
 try:events.append(json.loads(line))
 except json.JSONDecodeError:pass
mapping={};urls=[]
def walk(value,event_index):
 if isinstance(value,dict):
  url=value.get('url');ref=value.get('ref_id') or value.get('reference_id')
  if isinstance(url,str) and re.match(r'^https?://',url):
   urls.append({'url':url,'title':value.get('title'),'event_index':event_index,'provenance':'explicit_event_url'})
   if isinstance(ref,str):mapping[ref]=url
  for v in value.values():walk(v,event_index)
 elif isinstance(value,list):
  for v in value:walk(v,event_index)
for i,event in enumerate(events):walk(event,i)
report=(OUT/'report.md').read_text(encoding='utf8') if (OUT/'report.md').exists() else ''
unresolved=[];footnotes={}
def replace_cite(match):
 refs=match.group(1).split('\ue202');marks=[]
 for ref in refs:
  if ref in mapping:
   url=mapping[ref];number=footnotes.setdefault(url,len(footnotes)+1);marks.append('[^native-'+str(number)+']')
  else:unresolved.append(ref);marks.append('〔引用链接未由CLI事件提供：'+ref+'〕')
 return ''.join(marks)
readable=re.sub('\ue200cite\ue202([^\ue201]+)\ue201',replace_cite,report)
if footnotes:readable+='\n\n'+ '\n'.join('[^native-'+str(n)+']: '+url for url,n in footnotes.items())
if unresolved:readable+='\n\n---\n引用说明：以上未解析标记保留原始引用ID。当前CLI JSON事件没有提供对应URL，未猜测或用搜索词替换来源；raw report.md完整保留。\n'
(OUT/'report-readable.md').write_text(readable,encoding='utf8')
index={'event_sources':urls,'event_ref_url_map':mapping,'unresolved_citation_ids':list(dict.fromkeys(unresolved)),'explicit_report_links':[{'label':m.group(1),'url':m.group(2),'provenance':'final_report_text_not_tool_verified'} for m in re.finditer(r'\[([^\]]+)\]\((https?://[^\s)]+)\)',report)],'report_raw_sha256':hashlib.sha256(report.encode()).hexdigest(),'mapping_policy':'Only explicit event reference-ID/URL pairs support generated footnotes; no guessing or additional calls','status':'report_extracted' if report else 'no_report'}
(OUT/'source-index.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf8')
execution=json.loads((OUT/'execution.json').read_text(encoding='utf8'))
usage=next((e.get('usage',{}) for e in reversed(events) if e.get('type')=='turn.completed'),{})
execution['observable_usage']=usage
execution['observable_input_plus_output_tokens']=(usage.get('input_tokens',0)+usage.get('output_tokens',0)) if usage else None
execution['uncached_input_plus_output_tokens']=(usage.get('input_tokens',0)-usage.get('cached_input_tokens',0)+usage.get('output_tokens',0)) if usage else None
execution['target_exceeded_including_cached']=execution['observable_input_plus_output_tokens']>execution['target_observable_tokens'] if usage else None
execution['source_index_summary']={k:index[k] for k in ['status','unresolved_citation_ids','mapping_policy']}
execution['source_index_summary'].update(event_source_count=len(urls),explicit_report_link_count=len(index['explicit_report_links']))
execution['transport_notes']='Initial websocket connection refusal/retries; same CLI run recovered and completed native web research; no second benchmark run.'
execution['artifacts']={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir() if p.is_file() and p.name!='execution.json'}
(OUT/'execution.json').write_text(json.dumps(execution,ensure_ascii=False,indent=2),encoding='utf8')
for ext,value in [('json',json.dumps(execution,ensure_ascii=False,indent=2)),('html','<!doctype html><meta charset="utf-8"><h1>Codex 原生真实调研</h1><p>已完成单次运行，未独立评分；总可观测 token 超过拟议目标，不能声称等预算。链接来自最终正文，不冒充工具验证来源。</p><pre>'+html.escape(json.dumps(execution,ensure_ascii=False,indent=2))+'</pre>')]:
 (ROOT/f'reports/benchmark-native-021.{ext}').write_text(value,encoding='utf8')
print(json.dumps({'status':index['status'],'event_sources':len(urls),'mapped_refs':len(mapping),'unresolved_refs':len(index['unresolved_citation_ids']),'explicit_report_links':len(index['explicit_report_links'])}))
