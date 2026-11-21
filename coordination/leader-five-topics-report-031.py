import json
from html import escape
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
r=json.loads((ROOT/'reports/leader-five-topics-031.json').read_text(encoding='utf-8'))
rows=[]
for item in r['tasks']:
    t=item.get('task',{})
    for d in t.get('documents',[]):
        rows.append('<tr>'+''.join('<td>'+escape(str(x))+'</td>' for x in (item['topic'],d['platform'],d['title'],d['read_depth'],d.get('published_at'),t['calls_reserved']))+'</tr>')
count=sum(len(t.get('task',{}).get('documents',[])) for t in r['tasks'])
calls=sum(t.get('task',{}).get('calls_reserved',0) for t in r['tasks'])
html='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>五主题真实免费搜索 031</title><style>body{font:16px/1.65 system-ui;max-width:1200px;padding:24px;margin:auto;color:#243d48}table{border-collapse:collapse;width:100%}td,th{padding:9px;border-bottom:1px solid #ccc;text-align:left}aside{background:#fff0da;padding:20px}</style><h1>五主题真实免费搜索 031</h1><p>验证范围：实际本地服务、B站公开 Raw 接口与 arXiv Atom，每主题每平台仅一条。模型关闭，无自动重试或扩大搜索。接口接通不等于内容相关或报告质量通过。</p>'''
html+=f'<p>结果：{len(r["tasks"])} 个任务，{count} 份资料，{calls} 次来源 HTTP 预留。五个任务所有来源操作 success，模型未启用。正文/字幕/论文全文没有读取。</p>'
html+='''<aside><strong>产品质量缺口：</strong>“机器人抓取”的 B站首条是《饥荒联机》游戏视频，不能作为机器人技术资料。大模型推理加速的 arXiv 首条摘要讨论失败轨迹与 agent 微调，未直接支持推理加速调研。当前采集成功状态不会识别这些语义偏题。该观察基于本次标题/简介/摘要人工审阅，不是模型评测，也不推广为所有查询的准确率。</aside><p>下一步应保留原始检索结果及证据，单独记录候选相关性和排除理由；关键词消歧与必要补搜继续受明确预算控制。不应简单隐藏错误结果或把上游排名当相关性验证。</p><h2>实际采集结果</h2><table><tr><th>主题</th><th>平台</th><th>标题</th><th>深度</th><th>发布时间</th><th>任务总请求</th></tr>'''+''.join(rows)+'</table>'
html+='<h2>证据与边界</h2><p><a href="leader-five-topics-031.json">完整请求、来源状态、文档、证据和版本记录</a></p><p>固定旧服务 build '+escape(r['health_before']['build_hash'])+'。每次创建前核对相同服务版本；脚本若输出已存在则拒绝重跑，创建前持久化状态，避免超时后自动重复提交。</p><p>这是五主题成功路径的小样本，未验证分页、日期范围、空结果、全来源失败矩阵；尚无真实模型综合报告或三组产品对比。固态电池视频没有简介，保留 metadata 深度；不因此断言平台没有字幕。</p></html>'
(ROOT/'reports/leader-five-topics-031.html').write_text(html,encoding='utf-8')
print(json.dumps({'tasks':len(r['tasks']),'documents':count,'http_reservations':calls,'model_enabled':r['model_enabled']}))
