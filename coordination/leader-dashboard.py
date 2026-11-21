"""Rebuild the development evidence index from role-owned status files."""
import json
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(relative):
    try:
        return json.loads((ROOT / relative).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


def e(value):
    return escape(str(value))


matrix = read('reports/acceptance-matrix.json')
requirements = matrix.get('requirements', [])
counts = Counter(row.get('status', 'unknown') for row in requirements)
rows = []
for label, name in [('编码', 'coding'), ('测试', 'testing'), ('独立验收', 'acceptance'),
                    ('专利适配', 'patent-adapter'), ('YouTube适配', 'youtube-adapter'), ('本地资料适配', 'local-adapter')]:
    state = read(f'coordination/{name}-status.json')
    report = state.get('latest_report') or state.get('report', '')
    link = ''
    if report.startswith('reports/') and (ROOT / report).is_file():
        link = f'<a href="{e(Path(report).name)}">查看证据</a>'
    status = state.get('status') or state.get('state') or state.get('phase') or '尚未交付状态'
    rows.append(f'<tr><td>{label}</td><td>{e(status)}</td><td>{e(state.get("updated_at", "未记录"))}</td><td>{link}</td></tr>')

requirement_rows = ''.join(f'<tr><td>{e(r.get("id"))}</td><td>{e(r.get("requirement"))}</td>'
                         f'<td>{e(r.get("status"))}</td><td>{e(r.get("actual", "待验证"))}</td></tr>' for r in requirements)
reports = sorted((ROOT / 'reports').glob('*.html'))
links = ''.join(f'<li><a href="{e(p.name)}">{e(p.stem)}</a></li>' for p in reports if p.name != 'index.html')
summary = ' · '.join(f'{e(k)}: {v}' for k, v in sorted(counts.items()))
recent_evidence = '''<section><h2>最新真实场景：从偏题结果到追加条件</h2><p><a href="leader-five-topics-031.html">五主题 B站与 arXiv 搜索</a>实际取得10份资料，也发现游戏视频混入机器人技术搜索；这证明接通接口仍不足以保证相关性。</p><p><a href="leader-live-revision-032.html">零请求追加排除条件</a>保留旧证据，将明确命中“饥荒”的记录标为排除；不是AI自动判别。<a href="leader-ui-033.html">实际版本切换与旧报告下载</a>已验证 V1/V2 条件隔离、旧 Markdown 内容一致。</p><p><a href="http://127.0.0.1:8765/?task_id=26b66aa8c37b419a92b70957492f4d25">打开这份真实任务</a>查看当前及历史版本。<a href="leader-exclusion-payload-034.html">排除资料进入模型输入的问题记录</a>保留原失败证据；后续修复是否通过以独立验收为准。</p></section>'''
html = f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>研究插件 · 开发与验收</title><style>body{{font:15px/1.7 system-ui;color:#18333d;background:#f1f5f6;max-width:1280px;margin:30px auto;padding:20px}}section{{background:white;border-radius:12px;padding:24px;margin:20px 0}}table{{width:100%;border-collapse:collapse}}td,th{{text-align:left;padding:10px;border-bottom:1px solid #ddd;vertical-align:top;overflow-wrap:anywhere}}a{{color:#225cda}}.notice{{border-left:5px solid #c97717}}.scroll{{overflow:auto}}td:nth-child(3){{min-width:100px}}li{{margin:4px 0}}</style>
<h1>研究插件 · 开发与验收总览</h1><p>状态快照生成：{e(datetime.now().astimezone().isoformat(timespec='seconds'))}。下方各角色时间可能不同；不是实时监控。</p>
<section class="notice"><h2>尚未完成产品验收</h2><p>目标：复用实际 GPT Researcher UI 和研究引擎，Codex 插件接入，免费资源池、条件证据、有效增量及三组真实对照。基础模块测试通过不能替代完整目标。</p><p>独立矩阵：{e(matrix.get('overall', '未验证'))}。{summary}</p><p>仅允许模型 token 支出；缺少账号或额度时明确未配置/受限，不自动转付费。模型网关已给出，认证配置仍待用户提供；专利和 YouTube 的离线适配通过不等于真实来源通过。</p></section>
<section><h2>先看真实产品效果</h2><p>以下打开原版 GPT Researcher 的已保存任务，不会启动新研究；需要本地服务正在运行。</p><table><tr><th>可查看的效果</th><th>实际样本与证据</th><th>验收边界</th></tr><tr><td>同一任务收集视频与论文</td><td><a href="http://127.0.0.1:8765/?task_id=beb9868ffb9f49c6aa417b7810a040c7">打开 B站 + arXiv 真实任务</a><br><a href="leader-multisource-026.html">四次来源请求记录</a></td><td>视频简介、论文摘要；未读视频字幕或论文全文，未生成模型报告。</td></tr><tr><td>来源分类、条件表、下载</td><td><a href="leader-ui-027.html">查看真实界面与下载验证</a></td><td>筛选改变卡片和条件表，完整导出保留所有资料；未验证条件显示未知。</td></tr><tr><td>原版报告类型、语气、域名设置</td><td><a href="http://127.0.0.1:8765/?task_id=97024a037c3a44758ddc4420ebd15365">打开零调用设置样本</a><br><a href="leader-ui-028.html">实际保存与重新打开验证</a></td><td>Resource、Analytical、每来源1条、域名已保存；零来源预算、模型关闭。不是成功研究报告。</td></tr></table><p><a href="../README.md">本地使用和模型配置说明</a> · <a href="testing-032.html">原版提示词独立离线测试</a> · <a href="testing-033.html">域名限制独立离线测试</a></p></section>
{recent_evidence}
<section><h2>各角色最近交付</h2><div class="scroll"><table><tr><th>角色</th><th>状态</th><th>更新时间</th><th>报告</th></tr>{''.join(rows)}</table></div></section>
<section><h2>完整验收矩阵</h2><p>以下直接读取独立验收记录，保留未实现、部分实现、未运行与阻塞的区别。修复中的代码不能自动把这些条目变为通过。</p><div class="scroll"><table><tr><th>ID</th><th>要求</th><th>判定</th><th>实际证据与缺口</th></tr>{requirement_rows}</table></div></section>
<section><h2>逐轮 HTML 证据</h2><p>历史失败与后续修复同时保留。旧报告只说明当时的版本，不代表最新状态。</p><details><summary>展开全部历史验收与问题记录</summary><ul>{links}</ul></details><a href="../../search-research-plugin-plan/第一版方案.md">完整产品方案</a></section></html>'''
(ROOT / 'reports/index.html').write_text(html, encoding='utf-8')
print(json.dumps({'requirements': len(requirements), 'counts': dict(counts), 'html_reports': len(reports)-1}, ensure_ascii=False))
