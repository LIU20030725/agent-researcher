"""Render stored live sample evidence without requests or database mutations."""
import json
from html import escape as e
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
s=json.loads((ROOT/'reports/leader-source-coverage-065-live.json').read_text(encoding='utf-8'))
assert s['finished'] and s['reopened_tasks_equal'] and s['total_source_calls']==16
rows=[]
for r in s['results']:
    t=r['final'];d=t['documents'][0] if t['documents'] else {}
    claims=d.get('claims') or []
    depth=d.get('read_depth','none')
    detail=f"{depth}; claims={len(claims)}" if r['source']=='patents' else 'metadata；精确日期/字幕未取得'
    rows.append('<tr>'+''.join('<td>'+x+'</td>' for x in [e(r['source']),e(r['domain']),e(r['query']),e(t['status']),str(t['calls_reserved']),'<a href="'+e(d.get('url',''),quote=True)+'">'+e(d.get('title','无资料'))+'</a>',e(detail),e('; '.join(t.get('gaps',[])))])+'</tr>')
for r in s['skipped']:
    rows.append(f'<tr><td>{e(r["source"])}</td><td>{e(r["domain"])}</td><td>{e(r["query"])}</td><td>not_run</td><td>0</td><td colspan="3">前一专利详情读取超过上限后停止；没有重试或替代请求。</td></tr>')
html='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>五领域真实免费来源补测</title><style>body{font:15px/1.8 system-ui;max-width:1400px;margin:32px auto;padding:24px;color:#173648}table{width:100%;border-collapse:collapse}td,th{padding:10px;border:1px solid #d7dfe3;text-align:left;vertical-align:top}aside{background:#fff1d9;padding:18px}.scroll{overflow:auto}</style><h1>五领域真实免费来源补测</h1>'''
html+=f'<p>冻结 {e(s["commit"])}；使用已配置的本地代理，独立数据库，模型关闭。上限20次，实际16次；进程正常退出，所有任务重开数据库后完全一致。没有新增代理或付费API。</p>'
html+='<aside>已验证专用来源的部分实际采集能力，不是完整研究验收：YouTube 5题元数据成功；专利2题详情成功、1题too_large、2题停止未运行。五题元数据成功仍不证明字幕、时间过滤、分页、空结果、查询稳定性或模型结论质量。</aside>'
html+='<div class="scroll"><table><tr><th>来源</th><th>领域</th><th>实际查询</th><th>任务状态</th><th>预约请求</th><th>原记录</th><th>已读层级</th><th>缺口</th></tr>'+''.join(rows)+'</table></div>'
html+='<h2>人工核查：相关性不能靠请求成功推断</h2><ul><li>机器人视频标题直接提及抓取/操纵；专利摘要描述机器人抓取器，具备主题相关性，但不代表满足任何部署或性能条件。</li><li>固态电池视频标题相关；US10886558B2摘要讲电池堆叠压力调节，仅凭取得的摘要和标题不能判定固态电池路线符合需求，保留相关性未确认。</li><li>工业热泵视频标题相关，标题中的效率宣传没有观看或正文证据支持。专利搜索结果讲工业数据采集，详情过大未读，不能称已找到热泵技术方案。</li><li>晶圆检查视频标题相关；医学影像查询只取得3D重建视频元数据，无法据标题确认超声内容。没有给出医学判断。</li></ul>'
html+='<h2>保留的失败与边界</h2><p>US11573557B2详情返回 too_large，保留搜索片段，read_depth=snippet，未冒充摘要或权利要求。后续专利两题为未执行，不是空结果。没有自动重试、替代来源或放大读取上限。此前YouTube真实失败记录也仍有效，本轮成功不能删除其稳定性缺口。</p><p>正文哈希来自当前适配器持久字段，本批没有保存完整原始HTTP响应，因此不能声称独立重算原始响应字节。后续验收可核对源操作、字段、SQLite和预算；全文支持关系仍待真实研究。</p>'
html+='<p><a href="leader-source-coverage-065-live.json">实际任务与请求记录</a> · <a href="leader-source-coverage-065-preflight.json">零调用预检</a> · <a href="../coordination/leader-source-coverage-065.py">有界复验程序</a></p></html>'
(ROOT/'reports/leader-source-coverage-065.html').write_text(html,encoding='utf-8')
print(json.dumps(dict(tasks=len(s['results']),skipped=len(s['skipped']),source_calls=s['total_source_calls'],model_calls=0)))
