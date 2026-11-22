"""Render a bounded, manual assessment of existing samples; no network."""
import hashlib, json
from pathlib import Path
from html import escape

root = Path(__file__).resolve().parents[1]
source = root / 'reports/leader-source-coverage-065-live.json'
data = json.loads(source.read_text(encoding='utf-8'))
judgments = {
 'jAhpRolF-zg': ('标题相关', '机器人抓取与操作课程标题直接对应问题；没有字幕或正文，不能推断技术细节。'),
 'GB2548959A': ('摘要相关', '已读摘要明确描述计算机控制的机器人末端手指与不同物体抓取；权利要求未被接受，不能据此比较保护范围。'),
 'FHc1HenZof8': ('标题相关', '标题明确提及固态电池；没有读取内容，不能把标题的产业判断当作事实。'),
 'US10886558B2': ('具体条件未确认', '摘要与7项权利要求描述电池堆叠压力调节；已读字段不足以确认固态电池条件。不能据此断言整篇不相关。'),
 'fViJHCFBjO0': ('标题相关', '标题明确提及工业热泵；效率倍数仅是标题主张，没有工况、基准或独立证据。'),
 'US11573557B2': ('具体条件未确认', '仅已读片段涉及工业加热过程的数据采集，未确立热泵技术关联；详情超限，不等于检索无结果。'),
 'KmILHLrUJOQ': ('标题相关', '标题包含晶圆芯片检测系统；不能推断检测指标、部署成本或实际效果。'),
 'SJvS0aQUuks': ('具体条件未确认', '标题仅写3D重建，频道为生物医学成像；不足以确认超声成像模态。'),
}
rows=[]
for r in data['results']:
 for d in r['final']['documents']:
  verdict, reason = judgments[d['original_id']]
  rows.append(dict(query=r['query'], platform=r['source'], document_id=d['document_id'],
   title=d['title'], url=d['url'], read_depth=d['read_depth'], judgment=verdict, reason=reason,
   fields_reviewed=['title','author'] if r['source']=='youtube' else ['title','abstract','snippet','claims'],
   published_at=d.get('published_at')))
result = dict(scope='Leader manual interpretation of saved fields, not independent expert review or model quality acceptance',
 source=str(source.relative_to(root)), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
 new_source_calls=0, new_model_calls=0, rows=rows, not_run=data['skipped'],
 summary={'title_related_only':4,'abstract_related':1,'specific_condition_unconfirmed':3,'not_run':2},
 limits=['Top-one saved sample per executed query; no search recall/precision estimate.',
 'No video watched or transcript read; publication timestamps unknown for all five YouTube documents.',
 'No legal opinion or patent validity determination; assessment only addresses topic matching.',
 'Original HTTP bodies not retained in this sample, so response hashes cannot be independently recomputed.'],
 next_required=['Use confirmed research constraints and evidence-linked assessment to keep unconfirmed candidates visibly distinct from supported conclusions.',
 'Two unexecuted patent topics remain not_run. Empty-result, pagination and time-filter live coverage cannot be inferred from these records.',
 'Evaluate relevance and unsupported claims during the authorized real-model three-arm comparison; these eight records cannot substitute for that evaluation.'])
out=root/'reports/leader-source-relevance-069'
out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
e=lambda x:escape(str(x))
table=''.join('<tr>'+''.join('<td>'+e(r[k])+'</td>' for k in ('platform','query','title','read_depth','judgment','reason'))+'</tr>' for r in rows)
html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>已采集来源相关性复核</title><style>body{font:16px/1.7 system-ui;max-width:1200px;margin:30px auto;padding:20px}td,th{padding:12px;border:1px solid #ccc;vertical-align:top}table{border-collapse:collapse}pre{white-space:pre-wrap}</style><h1>已采集来源相关性复核</h1><p>仅检查既有记录，零新增来源和模型调用。4条仅标题相关、1条摘要相关、3条具体条件未确认，另2题未执行。这不是产品准确率，也不是独立专家验收。</p><table><tr><th>平台</th><th>查询</th><th>标题</th><th>读取深度</th><th>判断</th><th>依据与限制</th></tr>'+table+'</table><h2>完整记录与剩余验证</h2><pre>'+e(json.dumps(result,ensure_ascii=False,indent=2))+'</pre></html>'
out.with_suffix('.html').write_text(html,encoding='utf-8')
print(json.dumps(result['summary']))
