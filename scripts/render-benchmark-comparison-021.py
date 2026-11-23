"""Offline comparison renderer. No network, model calls or automatic quality scores.
Usage: python scripts/render-benchmark-comparison-021.py --input reports/benchmark-comparison-021.json --output reports/benchmark-comparison-021.html
report_path, when supplied, is relative to the input JSON directory. UTF-8 only.
"""
import argparse
import hashlib
import html
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

LABELS = {"no_sources_not_report":"无来源，未形成研究报告", "failed_no_evidence":"采集无证据，未形成报告", "review_complete_with_limitations":"审阅完成", "pending":"待完成", "not_run":"未运行", "running":"运行中", "completed":"已完成", "partial":"部分完成", "failed":"未完成", "unknown":"未知", "reviewed":"已审阅", "unreviewed":"待审阅"}
DIMENSIONS = [("task_completion","任务完成度"),("coverage","内容与资源覆盖"),("freshness","时效性"),("traceability","可追溯性"),("decision_value","决策价值"),("images","图片与图表"),("limitations","冲突与证据缺口")]
def esc(value):
    return html.escape(str(value if value is not None else "未记录"))
def display(value):
    return esc(LABELS.get(value,value)) if isinstance(value,str) else esc(value)
def source_link(url,title):
    try:
        u=urlsplit(url or "")
        valid=u.scheme in ("http","https") and bool(u.hostname) and not u.username and not u.password
    except ValueError:
        valid=False
    return '<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(title or url)+'</a>' if valid else esc(title or url or "未记录来源")
def bullets(values):
    return '<ul>'+''.join('<li>'+esc(v)+'</li>' for v in values)+'</ul>' if values else '<p class="muted">未记录</p>'
def metric(cell):
    if not cell:
        return '<span class="muted">待评估，不计零分</span>'
    if isinstance(cell,str):
        return esc(cell)
    status=cell.get("status","pending")
    value=cell.get("value")
    result='<span class="tag">'+display(status)+'</span>'
    if status not in ("pending","not_run","unknown","running") and value is not None:
        result+='<strong>'+esc(value)+'</strong>'
        if cell.get("denominator") is not None: result+=' / '+esc(cell["denominator"])
    result+='<p>'+esc(cell.get("reason","尚未给出评审依据"))+'</p>'
    if cell.get("evidence"): result+='<small>'+esc(cell["evidence"])+'</small>'
    return result

def inline(text):
    # Escape everything first; only known Markdown constructs become HTML.
    pattern=r'\[([^\]]+)\]\((https?://[^\s)]+)\)'
    parts=[];last=0
    for match in re.finditer(pattern,text):
        parts.append(esc(text[last:match.start()]))
        parts.append(source_link(match.group(2),match.group(1)))
        last=match.end()
    parts.append(esc(text[last:]))
    return re.sub(r'\*\*([^*]+)\*\*',r'<b>\1</b>',''.join(parts))
def markdown(text):
    if not text:return '<p class="muted">待产物归档</p>'
    lines=text.splitlines();out=[];i=0
    while i<len(lines):
        line=lines[i].strip()
        if not line:i+=1;continue
        if line.startswith('|') and i+1<len(lines) and re.match(r'^\s*\|?[ :|-]+\|[ :|-]*$',lines[i+1]):
            cells=lambda value:[x.strip() for x in value.strip().strip('|').split('|')]
            out.append('<div class="table"><table><thead><tr>'+''.join('<th>'+inline(c)+'</th>' for c in cells(line))+'</tr></thead><tbody>');i+=2
            while i<len(lines) and lines[i].strip().startswith('|'):
                out.append('<tr>'+''.join('<td>'+inline(c)+'</td>' for c in cells(lines[i]))+'</tr>');i+=1
            out.append('</tbody></table></div>');continue
        heading=re.match(r'^(#{1,6})\s+(.+)$',line)
        if heading:
            level=min(6,len(heading.group(1))+1);out.append(f'<h{level}>'+inline(heading.group(2))+f'</h{level}>');i+=1;continue
        if re.match(r'^(?:[-*]|\d+\.)\s+',line):
            ordered=bool(re.match(r'^\d+\.',line));tag='ol' if ordered else 'ul';out.append('<'+tag+'>')
            while i<len(lines) and re.match(r'^(?:[-*]|\d+\.)\s+',lines[i].strip()):
                out.append('<li>'+inline(re.sub(r'^(?:[-*]|\d+\.)\s+','',lines[i].strip()))+'</li>');i+=1
            out.append('</'+tag+'>');continue
        out.append('<p>'+inline(line)+'</p>');i+=1
    return ''.join(out)

def sample_appendix(samples,base):
    output=[]
    for sample in samples:
        report=sample.get("report") or ""
        if sample.get("report_path"): report=(base/sample["report_path"]).resolve().read_text(encoding="utf-8-sig")
        digest=hashlib.sha256(report.encode("utf-8")).hexdigest() if report else None
        if sample.get("report_sha256") and digest!=sample["report_sha256"]: raise ValueError("Sample hash mismatch")
        sources=''.join('<li>'+source_link(x.get("url"),x.get("title"))+'</li>' for x in sample.get("sources",[]))
        output.append('<article class="paper"><span class="eyebrow">附录 · 不参与本轮排名</span><h2>'+esc(sample.get("name","已有人工辅助样本"))+'</h2><p>'+esc(sample.get("scope"))+'</p><p>原始问题：'+esc(sample.get("original_query"))+'</p>'+bullets(sample.get("review_notes",[]))+(audit_table({'title':'具体内容观察','scope':'署名文本审阅与root局部核查','rows':sample['review_examples']}) if sample.get('review_examples') else '')+'<details><summary>展开已有报告全文</summary><div class="report">'+(markdown(report) if report else '<p>本轮未形成研究报告；失败过程见预算与运行记录。</p>' if run.get('status') in ('failed_no_evidence','no_sources_not_report') else markdown(report))+'</div>'+('<small class="hash">SHA-256 '+digest+'</small>' if digest else '')+'</details><details><summary>原样本来源</summary><ol>'+sources+'</ol></details></article>')
    return '<section>'+''.join(output)+'</section>' if output else ''

def audit_table(audit):
    if not audit: return ''
    rows=''.join('<tr><td>'+esc(r.get('claim'))+'</td><td>'+esc(r.get('verdict'))+'</td><td>'+esc(r.get('basis'))+'<br>'+source_link(r.get('url'),'复核来源')+'</td></tr>' for r in audit.get('rows',[]))
    return '<section><h2>'+esc(audit.get('title'))+'</h2><p>'+esc(audit.get('scope'))+'</p><div class="table"><table><thead><tr><th>报告陈述</th><th>本次抽查结论</th><th>依据与局限</th></tr></thead><tbody>'+rows+'</tbody></table></div></section>'

def render(data,base):
    runs=data.get("runs",[])
    if len(runs)!=3: raise ValueError("Exactly three runs required; use pending entries for missing results")
    cards=[]
    for run in runs:
        report=run.get("report")
        if run.get("report_path"):
            report=(base/run["report_path"]).resolve().read_text(encoding="utf-8-sig")
        report=report or ""
        digest=hashlib.sha256(report.encode("utf-8")).hexdigest() if report else None
        actual_hash=run.get("report_sha256")
        if actual_hash and digest!=actual_hash: raise ValueError("Report hash mismatch: "+str(run.get("name")))
        source_rows=''.join('<li>'+source_link(s.get("url"),s.get("title"))+'<small>'+esc(s.get("basis","读取层级未记录"))+'</small></li>' for s in run.get("sources",[]))
        config=run.get("configuration",{})
        budget=run.get("budget",{})
        cards.append('<article class="paper"><span class="eyebrow">'+esc(run.get("id"))+ '</span><h2>'+esc(run.get("name"))+'</h2><p class="tag">'+display(run.get("status","pending"))+'</p><p>'+esc(run.get("summary","实际报告尚未交付，不能判断质量"))+'</p>'+('<details class="budget-note"><summary>预算差异 · '+esc(run.get('budget_label','查看本轮用量'))+'</summary><p>'+esc(run['budget_note'])+'</p></details>' if run.get('budget_note') else '')+'<dl><dt>实际模型</dt><dd>'+esc(config.get("model"))+'</dd><dt>采集方式</dt><dd>'+esc(config.get("collection"))+'</dd><dt>运行范围与介入</dt><dd>'+esc(config.get("interventions"))+'</dd></dl><details><summary>预算与运行记录</summary><pre>'+esc(json.dumps(budget,ensure_ascii=False,indent=2))+'</pre>'+bullets(run.get("limits",[]))+'</details><details><summary>完整报告'+(' · '+str(len(re.findall(r"[\u4e00-\u9fff]",report)))+' 个汉字（机械统计）' if report else ' · 本轮未形成报告' if run.get('status') in ('failed_no_evidence','no_sources_not_report') else ' · 待交付')+'</summary><div class="report">'+(markdown(report) if report else '<p>本轮未形成研究报告；失败过程见预算与运行记录。</p>' if run.get('status') in ('failed_no_evidence','no_sources_not_report') else markdown(report))+'</div>'+(('<small class="hash">报告文本 SHA-256 '+digest+'</small>') if digest else '')+'</details><details><summary>引用来源清单'+(' · '+str(len(run.get("sources",[]))) if run.get("sources") else ' · 本轮无报告引用' if run.get('status') in ('failed_no_evidence','no_sources_not_report') else ' · 尚未归档')+'</summary><ol>'+source_rows+'</ol><p class="muted">列出引用不等于核验引用支持关系；打开报告不会自动请求这些网页。</p></details></article>')
    rows=''.join('<tr><th scope="row">'+label+'</th>'+''.join('<td>'+metric(r.get("assessment",{}).get(key))+'</td>' for r in runs)+'</tr>' for key,label in DIMENSIONS)
    review=data.get("review",{})
    return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src &apos;none&apos;; style-src &apos;unsafe-inline&apos;; img-src &apos;none&apos;; base-uri &apos;none&apos;"><title>三路真实调研对比</title><style>'+CSS+'</style><main><header><span class="eyebrow">本轮单题 · 非等预算</span><h1>'+esc(data.get("title","机器人灵巧手：三路报告对比"))+'</h1><p>'+esc(data.get("subtitle","增强版 / 原版 GPT Researcher / Codex 原生"))+'</p></header><section class="conclusion"><span class="eyebrow">当前结论 · '+display(review.get("status","pending"))+'</span><h2>'+esc(review.get("headline","报告收集中，暂不判断优劣"))+'</h2>'+bullets(review.get("findings",[]))+'</section><details><summary>方法、预算与比较范围</summary><p>'+esc(review.get('method','署名审阅'))+'</p>'+bullets(data.get("comparison_limits",["单题、单轮结果不能证明整体优越。","实际模型、可用工具和预算不严格等额，必须结合配置判断。","界面易用性与报告事实质量分开；没有按视觉表现加分或自动汇总排名。"]))+'<details><summary>共同任务与截止日期</summary><p>资料截止：'+esc(data.get("cutoff"))+'</p><div class="report">'+esc(data.get("prompt"))+'</div></details></details><section class="columns">'+''.join(cards)+'</section><section><h2>逐项审阅</h2><p class="muted">待完成、缺日志和不可比较项不换算为零分。以下只展示已录入的评审与依据，不自动评分。</p><div class="table"><table><thead><tr><th>维度</th>'+''.join('<th>'+esc(r.get("name"))+'</th>' for r in runs)+'</tr></thead><tbody>'+rows+'</tbody></table></div></section>'+('<section><h2>我们该优先改什么</h2>'+bullets(data.get('priorities',[]))+'</section>' if data.get('priorities') else '')+('<details><summary>篇幅观察（统一汉字计数，不作排名）</summary>'+bullets([r['name']+'：'+str(r['han_characters'])+' 个汉字' for r in data.get('length_observations',[])])+'<p>仅计汉字，不计英文、数字、标点和Markdown符号；篇幅长不等于证据更好。</p></details>' if data.get('length_observations') else '')+audit_table(data.get('claim_audit'))+sample_appendix(data.get('sample_artifacts',[]),base)+'<footer>本报告为离线 HTML，无外部脚本、字体或图片请求。来源网页仅在明确点击链接后打开。</footer></main></html>'

CSS="""*{box-sizing:border-box}body{margin:0;background:#eee8d8;color:#29251f;font:15px/1.75 system-ui,'Microsoft YaHei',sans-serif}main{max-width:1440px;margin:auto;padding:48px 28px}h1,h2,summary{font-family:Georgia,'Noto Serif SC','Songti SC',serif}h1{font-size:clamp(28px,4vw,44px);line-height:1.3;max-width:950px}h2{font-size:23px;line-height:1.4}header{border-bottom:1px solid #c8beaa;padding-bottom:24px}.eyebrow{font-size:11px;letter-spacing:.12em;color:#7a6b57}.conclusion{border-left:3px solid #a13c26;background:#f6f2e8;padding:20px 28px;margin:30px 0}.columns{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}.paper{background:#f7f3e9;border:1px solid #d6cdbb;padding:24px;min-width:0}.paper h2{min-height:2.8em}.budget-note{border-left:3px solid #a13c26;background:#eee5d5;padding:12px;font-size:13px}.tag{font-size:12px;color:#9b4029}.muted,small{color:#756d60}small{display:block;font-size:11px}.hash{overflow-wrap:anywhere;margin-top:15px}dl{font-size:13px}dt{color:#756d60;margin-top:10px}dd{margin:0;overflow-wrap:anywhere}details{border-top:1px solid #d6cdbb;padding:14px 0}summary{cursor:pointer}a{color:#8e3526;text-decoration-thickness:1px;text-underline-offset:3px;overflow-wrap:anywhere}pre{font-size:11px;white-space:pre-wrap;overflow-wrap:anywhere}.report h2,.report h3{font-size:21px;margin-top:26px}.report table{min-width:550px}.report p{margin:12px 0}.report{white-space:normal;overflow-wrap:anywhere;font-family:Georgia,'Noto Serif SC','Songti SC',serif;line-height:1.95;margin-top:18px}section{margin:28px 0}ul,ol{padding-left:22px}li{margin:8px 0}.table{overflow:auto}table{border-collapse:collapse;width:100%;min-width:760px;table-layout:fixed}th,td{border-bottom:1px solid #cfc5b1;text-align:left;vertical-align:top;padding:18px 14px;overflow-wrap:anywhere}th{font-size:13px}td{font-size:13px}td p{margin:8px 0}strong{display:block}footer{border-top:1px solid #cfc5b1;padding-top:20px;color:#756d60;font-size:12px}@media(max-width:1000px){.columns{grid-template-columns:1fr}.paper h2{min-height:0}main{padding:28px 16px}}@media print{details>*{display:block!important}.columns{display:block}.paper{break-inside:avoid}body{background:white}}"""
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--input",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    data=json.loads(args.input.read_text(encoding="utf-8-sig"))
    args.output.write_text(render(data,args.input.resolve().parent),encoding="utf-8")
    print(str(args.output.resolve()))
