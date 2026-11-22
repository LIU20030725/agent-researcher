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
<section><h2>从提问到结果：哪些环节已经能用</h2><p>这是验收说明页；产品界面继续使用 GPT Researcher 原版。下面按你的实际使用过程区分当前效果与待完成工作。</p><table><tr><th>使用步骤</th><th>当前可见效果</th><th>尚未通过的部分</th></tr><tr><td>1. 在 Codex 说明研究目标</td><td>插件已安装，原生 CLI 已发现 get_research 工具；已有任务可以从原版网页打开。</td><td>原生 Codex CLI 已实际调用插件读取同一任务，8项对照通过；当前桌面聊天动态工具与完整修改流程仍待验。<a href="leader-codex-host-046.html">原生调用证据</a></td></tr><tr><td>2. AI 追问并确认需求</td><td>原生 Codex 已实际生成澄清问题并通过插件写读草稿；原版网页可回答、修改条件、查看历史并确认启动。</td><td>澄清集成34项、查询与恢复21项独立检查及原生宿主正向链路已通过；真实需求理解质量与模型报告仍待验证。<a href="testing-041.html">协议测试</a> · <a href="leader-clarification-answer-043.html">已回答但未解决的历史缺陷</a>。手填表单不能代替理解需求。</td></tr><tr><td>3. 搜索免费资源</td><td>B站和 arXiv 已有真实搜索与读取样本，各来源状态和请求数可见。</td><td>视频样本仅简介、论文样本仅摘要。YouTube无key站内搜索与基本元数据已在既有代理下单独实测，尚未集成；官方API与专利免费账户路线仍待配置，X当前认证失败；公网搜索遇到验证限制。</td></tr><tr><td>4. 生成研究报告</td><td>原版 Summary、Resource 和单子主题 Detailed 链路通过相应离线测试；中断草稿与完整报告分开。</td><td>实际模型质量未验证。Deep 受控递归独立52项通过，原界面中断草稿可查看；仍不代表原版所有规模和在线递归搜索已恢复。<a href="testing-042.html">Deep测试</a> · <a href="leader-deep-draft-047.html">实际草稿界面</a><a href="testing-040.html">Detailed 最新独立测试</a></td></tr><tr><td>5. 修改条件并对比版本</td><td>真实任务已验证追加排除条件、定向补搜、旧版本查看和旧报告下载。</td><td>自动相关性判断与真实模型条件核验未通过；确定性文字排除不等于语义判别。<a href="leader-targeted-supplement-035.html">定向补搜证据</a></td></tr><tr><td>6. 判断是否优于现有工具</td><td>三组对照协议和合成验收输入已准备。</td><td>原版 GPT Researcher、普通 Codex、增强插件的真实对照尚未运行，不能宣称效果更好。</td></tr></table></section>
<section><h2>原界面增量改造：最新验证</h2><p>报告渲染的 CSS/SVG 被动资源问题已修复：<a href="leader-content-probe-048.html">保留原失败</a>，<a href="leader-content-fixed-049.html">实际浏览器同探针复验</a>与<a href="testing-044.html">独立8项回归</a>均通过。正常 Markdown、历史报告与下载保留；不扩大为所有页面安全验收。</p><p><a href="installation-isolation-001.html">独立依赖环境审计</a>：固定源码在同机新虚拟环境离线安装201包并通过基础运行检查；仍需现有缓存和Python，不是干净机器发行通过。需求澄清已完成原版UI和原生Codex CLI接入验证；真实模型质量与三组对照仍待运行。</p></section><section><h2>澄清流程：实际界面与原生宿主</h2><p><a href="leader-clarification-ui-050.html">原版UI实际操作</a>验证模糊回答仍阻塞、明确回答和条件保存、历史只读，以及确认后启动同一草稿V3的零预算任务。<a href="leader-codex-clarification-051.html">原生Codex实际写读</a>生成两项问题，通过插件创建并读回草稿，与HTTP完整相符，没有启动搜索。</p><p>澄清集成与两项P2已获范围内独立验收；上述结果不证明真实模型报告质量或当前桌面动态发现。<a href="x-adapter-001.html">X独立适配器</a>仅完成离线检查，尚未集成和live验证。<a href="acceptance-release-gates-059.html">完整首发门槛</a>保留视频、专利、真实模型与三组对照要求。</p></section><section class="notice"><h2>保留的真实宿主失败：查询词检查太晚</h2><p><a href="leader-codex-clarification-052.html">root052原生回答→更新→启动</a>四工具各一次成功，任务和已确认卡片相符；但生成的arXiv查询有16词，超过适配器12词限制，草稿仍ready并启动后才失败。该P2现已提前校验并补齐宿主关键词约束，独立testing049及root053正向验证通过，acceptance065已在该范围闭环。不能把此有限结果扩大为真实搜索质量通过。原失败来源预算0、无服务器模型调用。</p></section><section><h2>实际复用组件与原界面范围</h2><p><a href="dependency-provenance-001.html">20项组件用途、版本与安装前置</a>区分真正运行的依赖、B站/X独立辅助环境和仅参考的Agent Reach渠道组织。许可证按固定源码和元数据分别记录，不据此作完整合规结论。</p><p><a href="architecture-original-ui-scope-001.html">原界面范围审查</a>确认输入增强区缺少折叠入口，已排入原方案U02修复队列：沿用原版风格减轻展示负担，预算和执行保护保留。两个P2已完成固定版本独立复测；原界面简洁/展开功能已固定1e6951e，独立testing050的16项检查通过，acceptance071限定展示与操作范围验收；390px标题遮挡保留为归属未定的视觉观察。</p></section><section><h2>查询与恢复修复复测</h2><p><a href="testing-049.html">固定f53a188独立21项复测</a>覆盖超长查询提前拦截、旧草稿诊断修正和八类损坏记录的真实生命周期隔离。<a href="leader-codex-clarification-053.html">原生Codex修复后正向验证</a>实际生成4词查询，明确请求直接启动，正确因零预算停止。原052失败保留；真实检索相关性和报告质量仍未验收。</p></section><section><h2>独立安装包验证</h2><p><a href="installation-package-001.html">固定源码、本地独立克隆与新虚拟环境</a>验证201个依赖、中文路径与不同工作目录、生成文件幂等性及真实stdio列出13个工具。未启动该克隆的服务，未全局注册，也不代表另一台干净机器或桌面动态发现通过。</p></section><section><h2>原版UI与启动器：本轮检查</h2><p><a href="leader-compact-ui-054.html">实际浏览器简洁模式</a>显示折叠后仍保留条件、来源预算和模型开关。该记录哈希已与冻结版本一致；独立testing050的16项检查与acceptance071支持展示和操作范围通过，不代表所有原版报告执行或真实模型质量通过。</p><p><a href="installation-launcher-001.html">启动器实例识别缺口</a>已用模拟健康响应复现：相同代码可能误接受另一安装或数据库。没有发生真实串库的证据。问题已交编码单独修复；当前安装器通过记录不代表启动器隔离通过。</p></section><section><h2>真实文档：正文证据覆盖待修复</h2><p><a href="local-representative-001.html">真实README读取、导出与重开</a>通过；<a href="architecture-evidence-coverage-001.html">正文证据审计</a>发现条件判断引用只覆盖字段前1200字符，后文技术段缺少可定位摘录。普通报告候选仍保留全文，不能据此说模型只读开头。该P2已登记并进入有界摘录与覆盖披露修复。</p></section><section><h2>公开文档：一次真实网址读取</h2><p><a href="leader-public-document-056.html">固定README公开读取</a>经主服务一次HTTP取得19389字节，与Git固定blob一致。<a href="http://127.0.0.1:8765/?task_id=bf685b6d3cf34f3bab4f145849366c4f">打开已保存资料</a>。这是指定网址读取，不是关键词搜索恢复；模型关闭。正文安装要求已读到、引用摘录仍缺，纳入下一批修复。</p></section><section><h2>YouTube：新增无需API key的实测入口</h2><p><a href="youtube-keyless-audit-002.html">两次受控公开GET</a>通过既有代理获得18条站内视频结果及一个返回视频的标题、作者和缩略图。<a href="youtube-keyless-audit-001.html">原直连超时</a>保留。这是搜索与基本元数据实测，尚未集成插件，不包含简介、精确发布日期、字幕或视频内容。独立免费适配器正在开发，官方免费配额API继续保留，不自动回退。</p></section><section><h2>第一版免费资源池：当前能力边界</h2><table><tr><th>来源</th><th>已取得的证据</th><th>当前缺口</th></tr><tr><td>B站</td><td>主服务实际公开搜索和详情、分类及补搜已验证</td><td>仅元数据/简介；字幕与语义质量未验证</td></tr><tr><td>arXiv</td><td>主服务实际搜索与摘要采集、空结果样本</td><td>不是论文全文或模型质量通过</td></tr><tr><td>公开网页</td><td><a href="leader-public-document-056.html">指定网址一次真实读取</a></td><td>关键词搜索仍受挑战/相关性限制</td></tr><tr><td>本地资料</td><td><a href="local-representative-001.html">真实README读取、导出与重开</a></td><td>正文引用窗口修复中，模型研究未验证</td></tr><tr><td>YouTube</td><td><a href="youtube-keyless-audit-002.html">无key公开搜索与基本元数据实测</a>；<a href="testing-052.html">模块13项独立通过</a></td><td>尚未服务/UI集成；1项参数类型P3，非简介/字幕内容读取</td></tr><tr><td>Google Patents</td><td><a href="patent-public-audit-003.html">公开站内搜索</a>；<a href="patent-public-audit-004.html">单篇完整摘要与18编号claims</a></td><td>新适配器开发中，尚未集成；无法律结论</td></tr><tr><td>X</td><td>独立适配器离线检查；认证失败如实保留</td><td>尚未集成，实际有效登录态未验证</td></tr></table><p>YouTube和专利的无key实测使用机器已有的显式代理，没有新增代理服务。它们与官方免费配额API并列作为明确选择，不自动切换或转付费。真实模型报告与三组对照仍未完成。</p></section><section><h2>各角色最近交付</h2><div class="scroll"><table><tr><th>角色</th><th>状态</th><th>更新时间</th><th>报告</th></tr>{''.join(rows)}</table></div></section>
<section><h2>完整验收矩阵</h2><p>以下直接读取独立验收记录，保留未实现、部分实现、未运行与阻塞的区别。修复中的代码不能自动把这些条目变为通过。</p><div class="scroll"><table><tr><th>ID</th><th>要求</th><th>判定</th><th>实际证据与缺口</th></tr>{requirement_rows}</table></div></section>
<section><h2>逐轮 HTML 证据</h2><p>历史失败与后续修复同时保留。旧报告只说明当时的版本，不代表最新状态。</p><details><summary>展开全部历史验收与问题记录</summary><ul>{links}</ul></details><a href="../../search-research-plugin-plan/第一版方案.md">完整产品方案</a></section></html>'''
(ROOT / 'reports/index.html').write_text(html, encoding='utf-8')
print(json.dumps({'requirements': len(requirements), 'counts': dict(counts), 'html_reports': len(reports)-1}, ensure_ascii=False))
