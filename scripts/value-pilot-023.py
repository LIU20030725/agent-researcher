"""Read-only pilot export; no search/model dispatch or automatic quality scoring."""
import argparse, hashlib, html, json, re
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/benchmark-20261123/native/report.md'
OUT=ROOT/'reports'
def pick(obj,fields):return {k:obj[k] for k in fields if k in obj}
def safe_link(url):
 return '<a href="'+html.escape(url,quote=True)+'" target="_blank" rel="noopener noreferrer">原来源</a>' if isinstance(url,str) and re.match(r'^https?://',url) else '无有效网页链接'
def finalize_saved():
 # Manual review of this frozen pilot only; no requests or automated quality score.
 path=OUT/'codex-value-pilot-023.json';data=json.loads(path.read_text(encoding='utf8'))
 if data.get('task',{}).get('task_id')!='f89139410d1b491782fe7d6d9086321e':raise ValueError('unexpected frozen pilot')
 relations={
  'https://patents.google.com/patent/US10675767B2/en':'实际为机器人表面接触/接近传感与示教跟随模式设计，4条权利要求。不是灵巧手工业现场可靠性试验，也没有订单或收入证据。',
  'https://patents.google.com/patent/CN115723688B/en':'实际为商用车辆手柄的触摸传感、手势位置与意图操作识别。仅摘要；claims存在解析歧义未接受。与灵巧手工业落地问题不匹配。'}
 old={d.get('url'):d['candidate_relation'] for d in data['documents']}
 for d in data['documents']:d['candidate_relation']=relations.get(d.get('url'),'尚未人工核对相关性。')
 data['task_snapshot_selected_fields_sha256']=hashlib.sha256(json.dumps({'task':data['task'],'documents':data['documents'],'source_runs':data['source_runs']},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
 data['manual_review']={'author':'codex_backend read-only review; independent reviewer verdict separate','finding':'本次未取得足以补足原生报告三项关键缺口的新证据；不是所有查询或平台均无价值的证明。',
  'bilibili':'prepare_search成功，但search返回无效结果列表；零视频文档，未读简介/字幕/画面。',
  'patents':'搜索与两次详情成功，但一条为机器人示教设计，一条为商用车手柄；成功下载不等于相关。',
  'gaps':[{'gap':'实际交付与收入','status':'not_supported','reason':'无客户验收单、收入确认或复购证据。'},
          {'gap':'工业可靠性','status':'not_supported','reason':'无统一负载循环试验、故障间隔、维护工时或触觉漂移数据。'},
          {'gap':'任务经济性','status':'not_supported','reason':'无工位连续运行成功率、节拍或总拥有成本对照。'}],
  'scope':'5次持久来源预留/上限8，模型关闭；不追加检索，不改查询，不修改应用。'}
 data['root_ui_evidence']=['value-pilot-023-page.png','value-pilot-023-ax.txt']
 page=(OUT/'codex-value-pilot-023.html').read_text(encoding='utf8')
 for url,before in old.items():page=page.replace(html.escape(before),html.escape(relations.get(url,'尚未人工核对相关性。')))
 summary='<section><h2>本次实际结果：尚未补足三项缺口</h2><p>B站准备成功、搜索失败，没有视频材料；专利取得2篇，但主题分别是机器人示教跟随和商用车辆手柄。任务 partial，实际预留5次/上限8，模型关闭。</p><p>下载成功与阅读深度不能代替相关性。本次不宣布产品增益，也不外推平台永远无价值。</p><pre>'+html.escape(json.dumps(data['manual_review'],ensure_ascii=False,indent=2))+'</pre><p><a href="value-pilot-023-page.png">实际页面截图</a> · <a href="value-pilot-023-ax.txt">页面可访问性文本</a></p></section>'
 page=page.replace('<h1>B站与专利：实际增量价值检查</h1>','<h1>B站与专利：实际增量价值检查</h1>'+summary)
 path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');(OUT/'codex-value-pilot-023.html').write_text(page,encoding='utf8')
 print('Frozen pilot review finalized; no network requests.')
def export(task_id=None):
 baseline=BASE.read_text(encoding='utf8')
 data={'scope':'轻量价值验证；只读导出；不自动评分，不预设新增来源有价值','created_at':datetime.now(timezone.utc).isoformat(),
  'status':'awaiting_task' if not task_id else 'captured',
  'orchestration':{'owner':'本次 Codex 人工编排，不是插件已自动规划','queries':{'bilibili':'灵巧手 工业 应用','patents':'dexterous hand tactile sensing'},'source_budget':8,'max_results_per_source':2},
  'static_audit':{
   'bilibili':{'paths':['research_service/bilibili_raw.py:normalize','research_service/bilibili.py:normalize','research_service/service.py:worker'],
    'capability':'搜索元数据；详情标题、作者、发布时间、时长、简介；raw可带封面URL。subtitle_status=not_requested，不下载字幕或视频。',
    'read_depth':'raw详情有简介为description，否则metadata；CLI详情标description但仍须检查实际简介非空。',
    'interpretation_limit':'简介/标题是发布者描述，不是观看画面，不证明工业连续运行、节拍或客户验收。封面URL不证明图片已下载。',
    'calls_for_two':'raw准备1+搜索1+详情2=最多4次；CLI子命令下HTTP数量不能仅由命令数推断。'},
   'patents_public':{'paths':['research_service/patents_public.py:parse_search','research_service/patents_public.py:parse_detail','research_service/patents.py:normalize_patent'],
    'capability':'搜索可得publication、title、snippet、日期、申请人；详情可解析摘要及带CLM编号的顶层权利要求。字段缺失保留；编号/数量歧义会丢弃claims并标ambiguous_not_accepted。',
    'read_depth':'有claims→claims；否则abstract/snippet/metadata。实际任务字段为准，不预设本次可取到。',
    'interpretation_limit':'取得权利要求文字不等于法律分析、有效性、保护范围或侵权判断；专利设计不能证明量产、商业落地或性能验证。',
    'calls_for_two':'搜索1+详情2=最多3次；每操作有界GET，无重试/重定向/付费回退。'},
   'storage':{'paths':['research_service/service.py:specialized','research_service/evidence.py:materialize','research_service/evidence_windows.py'],
    'fields':'documents保存来源/阅读深度/描述/claims；materialize保存title/description/content/逐claim窗口的quote、locator、content_hash、evidence_coverage。',
    'limit':'窗口有每文档/任务上限；保存文字不等于模型已读或事实已验证。fact_verified=false，硬条件初始unknown。'}},
  'baseline':{'path':str(BASE),'sha256':hashlib.sha256(baseline.encode()).hexdigest(),
    'anchors':[{'line':i+1,'text':line} for i,line in enumerate(baseline.splitlines()) if any(term in line for term in ['未逐项核对权利要求','未声称观看视频内容','百万次循环','连续运行至少30天'])]},
  'review_questions':['新增结果是否包含基线没有的、可定位且相关的事实？','能否改变原报告判断或具体下一步验证，而非只增加链接？','标题/简介/权利要求各自能支持到哪一步？','新增结果不相关或为空时，是否应接受本次无增益？'],
  'quality_score':None,'verified_incremental_value':None,'model_calls_by_exporter':0,'external_source_calls_by_exporter':0,'main_database_writes':0}
 if task_id:
  if not re.fullmatch(r'[0-9a-f]{32}',task_id):raise ValueError('invalid task ID')
  import httpx
  response=httpx.get('http://127.0.0.1:8765/api/research/'+task_id,timeout=15,follow_redirects=False);response.raise_for_status();task=response.json()
  data['task']=pick(task,['task_id','id','revision_id','status','calls_reserved','revision_call_limit','gaps','evidence_coverage'])
  data['task']['task_id']=task_id
  data['actual_brief']=pick(task.get('brief',{}),['query','sources','source_queries','max_source_calls','max_results','bilibili_backend','patents_backend','generate_report'])
  data['source_runs']=[pick(r,['platform','operation','query','status','result_count','provider_requests','backend_version','error','started_at','finished_at']) for r in task.get('source_runs',[])]
  data['documents']=[]
  for d in task.get('documents',[]):
   doc=pick(d,['document_id','platform','url','title','author','published_at','fetched_at','read_depth','subtitle_status','description','abstract','snippet','content','claims','claim_locations','claims_status','available','content_hash','evidence_coverage','backend_version'])
   doc['evidence']=[pick(e,['evidence_id','document_id','quote','locator','read_depth','source_url','content_hash']) for e in task.get('evidence',[]) if e.get('document_id')==d.get('document_id')]
   doc['candidate_relation']='待人工审核：视频简介与工业应用线索有关，但不能补足画面/连续工况验证。' if d.get('platform')=='bilibili' else '待人工审核：触觉专利可能补充设计及权利要求文字，不证明工业性能或商业落地。'
   doc['novelty_verified']=False;doc['supports_baseline_claim']=None
   data['documents'].append(doc)
  data['task_snapshot_selected_fields_sha256']=hashlib.sha256(json.dumps({'task':data['task'],'documents':data['documents'],'source_runs':data['source_runs']},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
 body='<!doctype html><meta charset="utf-8"><title>轻量价值验证：B站与专利</title><style>body{max-width:1040px;margin:40px auto;padding:20px;background:#f1eddf;color:#302e29;font:17px/1.7 Georgia,serif}article,section{padding:18px;border:1px solid #cec7b7;margin:20px 0;background:#faf7ef}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.6 monospace}a{color:#975431}</style><h1>B站与专利：实际增量价值检查</h1><p>本次检索词由 Codex 人工编排，不是插件自动规划成果。这里展示真实阅读深度与原文，质量与增量价值留待人工判断。</p>'
 for name,a in data['static_audit'].items():body+='<section><h2>'+html.escape(name)+'</h2><pre>'+html.escape(json.dumps(a,ensure_ascii=False,indent=2))+'</pre></section>'
 body+='<h2>原生 Codex 报告中尚未解决的边界</h2><pre>'+html.escape(json.dumps(data['baseline']['anchors'],ensure_ascii=False,indent=2))+'</pre>'
 for d in data.get('documents',[]):
  body+='<article><h2>'+html.escape(str(d.get('title') or '未命名来源'))+'</h2><p>'+safe_link(d.get('url'))+' · 实际深度：'+html.escape(str(d.get('read_depth')))+' · '+html.escape(d['candidate_relation'])+'</p><details open><summary>实际保存文字与证据窗口</summary><pre>'+html.escape(json.dumps(d,ensure_ascii=False,indent=2))+'</pre></details></article>'
 body+='<details><summary>完整审计数据与待评问题</summary><pre>'+html.escape(json.dumps(data,ensure_ascii=False,indent=2))+'</pre></details>'
 (OUT/'codex-value-pilot-023.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
 (OUT/'codex-value-pilot-023.html').write_text(body,encoding='utf8')
 print(json.dumps({'status':data['status'],'documents':len(data.get('documents',[])),'quality_score':None}))
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--task-id');parser.add_argument('--finalize-saved',action='store_true');args=parser.parse_args()
 if args.finalize_saved:finalize_saved()
 else:export(args.task_id)
