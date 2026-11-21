"""Capture read-only server evidence for the leader's actual browser interaction."""
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
import hashlib
import html
import json
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
TASK = '384fad467b23492e99414507a3ac7e54'
opener = build_opener(ProxyHandler({}))
def get(path):
    with opener.open('http://127.0.0.1:8765'+path,timeout=5) as response:
        return json.load(response)
health = get('/health')
task = get('/api/research/'+TASK)
record = dict(captured_at=datetime.now(timezone.utc).isoformat(),health=health,task=task,
              ui_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'research_service/static/research.js',ROOT/'research_service/static/research.css')},
              observed_browser_steps=['Created through original form with Bilibili selected, source budget 0, report generation unchecked','Appended a hard condition through Save revision; observed V2','Reloaded same task URL; observed same task, V2 and both conditions'],
              scope='Real localhost UI and running service; no remote source dispatch or model generation requested. Existing running build only, not a claim newest source is deployed.')
(ROOT/'reports/leader-ui-014.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
assert task['revision_id']==2 and task['calls_reserved']==0 and not task['brief']['generate_report']
assert len(task['brief']['hard_conditions'])==2
page='<!doctype html><meta charset="utf-8"><title>原版UI真实后端验证</title><style>body{font:16px/1.7 system-ui;max-width:1080px;margin:40px auto}pre{white-space:pre-wrap}img{max-width:100%}</style><h1>原版界面：真实创建、修订、刷新恢复</h1><p>范围内通过：浏览器实际提交零预算B站任务，保存第二条硬条件后V2，刷新仍恢复同一task_id、版本和需求。来源预留0，模型生成未勾选。任务部分完成并明确显示预算阻止请求；没有假装得到搜索结果。</p><p>限制：这是当时运行后端构建的验证，不代表所有最新源码已部署。尚未验证本轮真实取消、下载内容、资料卡引用、平台搜索、模型报告或Codex插件调用。页面原连接状态仍显示Disconnected/Inactive，原Research History也没有本任务，应统一到共享任务状态；这是待处理的界面一致性问题，不影响本轮已确认的URL恢复。</p><img src="leader-ui-014.jpg" alt="真实后端任务的缺口显示"><details><summary>健康信息、任务数据及UI哈希</summary><pre>'+html.escape(json.dumps(record,ensure_ascii=False,indent=2))+'</pre></details>'
(ROOT/'reports/leader-ui-014.html').write_text(page,encoding='utf-8')
print(json.dumps(dict(task_id=TASK,revision=task['revision_id'],calls=task['calls_reserved'],build_hash=health.get('build_hash'))))
