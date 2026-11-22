"""Build the evidence overview; historical reports remain unchanged."""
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

def link(name, label):
    if not (ROOT / 'reports' / name).is_file():
        raise FileNotFoundError(name)
    return f'<a href="{e(name)}">{e(label)}</a>'

def section(title, content):
    return f'<section><h2>{e(title)}</h2>{content}</section>'

matrix = read('reports/acceptance-matrix.json')
requirements = matrix.get('requirements', [])
counts = Counter(row.get('status', 'unknown') for row in requirements)
reports = sorted((ROOT / 'reports').glob('*.html'))
body = section('尚未完成产品验收', '<p>继续复用实际 GPT Researcher 页面和研究引擎，新增能力通过 Codex 插件调用。本页是开发证据总览，不是另做的产品界面。</p>'
    '<p><b>运行边界：</b>主服务仍是旧后端；后续集成主要在隔离数据库验证，不能把源码已修复当成主服务已升级。主部署仍保留此前自动审批拒绝状态，未重试。</p>'
    '<p><b>费用：</b>没有新增非 token 支出，不自动转付费。模型网关地址已提供，模型名称与本地认证配置尚缺；真实模型研究及三组效果对照尚未运行。</p>'
    f'<p>独立矩阵：{e(matrix.get("overall", "未验证"))}；{e(dict(counts))}。完整要求未验收，不按测试数量推断完成度。</p>')

latest = [
    ('coding-040.html', '剩余调用入口与外部条件', '限定只读审计未识别新必需代码缺陷；真实模型/来源/宿主效果与已有部署执行限制仍未解决，不声称全入口验收通过。'),
    ('acceptance-096-saved-source-relevance.html', '已采集资料相关性：独立复核', '8条记录仅支持4标题相关、1摘要相关和3具体条件未确认；另2题未执行。不是检索准确率或模型研究质量。'),
    ('acceptance-095-local-build-final.html', '本地构建与安装完整性：限定验收通过', '独立8组检查及972材料/5文件关联复核通过；C04/F15仍部分完成，部署、宿主生命周期及真实研究门槛保留。'),
    ('testing-build-069-070.html', '独立构建与安装测试', '完整202包环境重新核验；两后端与两editable独立构建；四包环境真实文件变动负例。没有重装完整运行时或启动服务。'),
    ('coding-039.html', '固定版本离线构建与安装记录', '代码7daf83c：新环境202个分发包、972个源码与材料文件哈希，作者15项检查通过。独立测试与验收正在进行；不代表主服务已部署或真实调研通过。'),
    ('leader-build-readiness-addendum-068.html', '继续推进：本地安装构建锁与产物核验', '独立审计发现仍可自主完成的C04/F15工程收尾，已交编码；不等待模型，不新增可搬迁发行格式。'),
    ('leader-readiness-audit-067.html', '完整第一版交付前核对', '保留39项要求和7个关键门槛；结论尚未完成，真实模型和三组对比仍未运行。'),
    ('leader-readable-host-ui-066.html', '原版深色界面的中文来源摘要', '实际浏览器验证默认摘要、计数与待读状态；模拟发现、零预算，不是真实宿主搜索。'),
    ('leader-source-coverage-065.html', '五领域真实免费来源补测', '16次来源请求：YouTube五题元数据；专利两题详情、一题超限、两题未执行。没有模型调用或自动重试。'),
    ('leader-live-incremental-062.html', '追加真实链接', '一次新网页读取，原资料、报告及 V1 保留；SQLite 重开一致。零预算重复追加样本本身不证明有预算去重。'),
    ('leader-incremental-ui-061.html', '原 UI 中的等待队列和历史', '实际浏览器显示零预算待读取链接和 V1 只读历史；隔离服务已退出，截图与证据仍可查看。'),
    ('testing-063.html', '历史读取凭据回归', '四组独立离线检查：缺正文/hash 可显式重读，正常正文/截断正文去重。人工异常记录不代表真实数据库发生损坏。'),
    ('testing-064.html', 'YouTube 诊断回归', '八组离线检查通过；诊断不增加请求，不代表先前真实搜索失败已修复。'),
    ('testing-068.html', '来源链中文展示独立检查', '8组展示检查通过；来源链协议另有17组范围验证及HD15部分检查，新stdio未运行。不是实际宿主或费用认证。'),
]
body += section('最近可以核对的效果', '<ul>' + ''.join(f'<li>{link(n,t)}：{e(d)}</li>' for n,t,d in latest) + '</ul>')

sources = [
    ('B站与 arXiv', 'leader-five-topics-031.html', '真实五主题采集', 'B站简介/元数据和论文摘要已取得；存在偏题视频，未证明语义筛选或字幕/论文全文效果。'),
    ('指定网页', 'leader-public-document-056.html', '真实公开 README 读取', '指定 URL 正文已取得。通用关键词搜索仍有挑战/相关性缺口；不能混为一项成功。'),
    ('本地资料与正文证据', 'leader-evidence-ui-057.html', '原 UI 正文窗口验证', '真实 README 中段可定位摘录已展示，正文覆盖修复有独立验收；尚未验证真实模型支持关系。'),
    ('YouTube', 'leader-source-coverage-065.html', '五领域隔离服务真实搜索/详情', '五题取得标题/作者等元数据；此前工业查询曾失败，非字幕或视频内容读取。主服务未升级。'),
    ('Google Patents', 'leader-source-coverage-065.html', '实际专利字段与大小限制', '本轮两题详情含一篇7项claims，一题详情过大仅保留片段、两题停止未执行；另有先前18claims样本，不保证每篇可读。'),
    ('X', 'testing-057.html', '离线集成检查', '已集成但默认禁用；真实认证尚未跑通，不能标成可用资源。'),
]
body += section('第一版资源池：当前实际边界', '<table><tr><th>来源</th><th>证据</th><th>范围与缺口</th></tr>' + ''.join(f'<tr><td>{e(n)}</td><td>{link(p,t)}</td><td>{e(d)}</td></tr>' for n,p,t,d in sources) + '</table><p>YouTube 与公开专利样本使用已有显式本地代理，没有购买新代理。官方免费配额路线继续保留，不自动切换或假定账号额度可用。</p>')

role_rows = []
for label, name in [('编码','coding'), ('测试','testing'), ('独立验收','acceptance')]:
    state = read(f'coordination/{name}-status.json')
    report = state.get('latest_report') or state.get('report', '')
    report_link = link(Path(report).name, '查看证据') if report.startswith('reports/') and (ROOT / report).is_file() else '见下方归档'
    status = state.get('status') or state.get('state') or state.get('phase') or '查看报告'
    role_rows.append(f'<tr><td>{label}</td><td>{e(status)}</td><td>{report_link}</td></tr>')
body += section('各角色最新记录', '<table><tr><th>角色</th><th>状态</th><th>报告</th></tr>' + ''.join(role_rows) + '</table>')
body += section('完整独立验收矩阵', '<p>以下逐字读取验收角色的当前记录；历史样本与最终发布范围分开判断。</p><table><tr><th>ID</th><th>要求</th><th>状态</th><th>证据与缺口</th></tr>' + ''.join(f'<tr><td>{e(r.get("id"))}</td><td>{e(r.get("requirement"))}</td><td>{e(r.get("status"))}</td><td>{e(r.get("actual"))}</td></tr>' for r in requirements) + '</table>')
body += section('完整历史归档', '<p>旧失败和后续修复均保留。历史报告只说明其冻结版本。</p><details><summary>展开 HTML 报告</summary><ul>' + ''.join(f'<li>{link(p.name,p.stem)}</li>' for p in reports if p.name != 'index.html') + '</ul></details>')
html = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>研究插件 · 开发与验收</title><style>body{font:16px/1.75 system-ui;color:#18333d;background:#f1f5f6;max-width:1250px;margin:30px auto;padding:20px}section{background:white;border-radius:12px;padding:24px;margin:20px 0;overflow:auto}table{width:100%;border-collapse:collapse}td,th{padding:12px;border-bottom:1px solid #ddd;text-align:left;vertical-align:top;overflow-wrap:anywhere}a{color:#225cda}li{margin:10px 0}</style><h1>研究插件 · 开发与验收总览</h1>'
html += f'<p>快照生成：{e(datetime.now().astimezone().isoformat(timespec="seconds"))}，不是实时监控。</p>' + body + '</html>'
(ROOT / 'reports/index.html').write_text(html, encoding='utf-8')
print(json.dumps({'requirements':len(requirements),'counts':dict(counts),'html_reports':len(reports)-1},ensure_ascii=False))
