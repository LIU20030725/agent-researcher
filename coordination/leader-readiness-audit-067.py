"""Freeze the full acceptance scope and remaining release gates, without execution."""
import hashlib,json,subprocess
from datetime import datetime
from html import escape as e
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
out=ROOT/'reports/leader-readiness-audit-067.json'
if out.exists():raise SystemExit('Preserve prior audit; do not overwrite')
matrix_path=ROOT/'reports/acceptance-matrix.json'
matrix=json.loads(matrix_path.read_text(encoding='utf-8-sig'))
paths=['../search-research-plugin-plan/第一版方案.md','reports/acceptance-matrix.json','reports/acceptance-benchmark.json','reports/coding-031.json','reports/testing-066-evidence.json','reports/testing-067-evidence.json','reports/testing-068.json','reports/leader-source-coverage-065-live.json','examples/model-config.example.json','README.md']
hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
gates=[
    dict(id='MODEL',state='missing_configuration',requirement='真实 GPT Researcher 报告、条件判断、原版回归',evidence='只有网关地址；README记录未完成模型配置。没有真实模型成功记录。',next='用户提供精确模型ID和明确授权的本地配置路径/环境变量引用，再冻结小任务模型预算。不要发送聊天密钥，不扫描用户目录。'),
    dict(id='COMPARE',state='not_run',requirement='原版 GPTR / 无插件 Codex / 增强版三组真实对比',evidence='acceptance-benchmark.json为待模型锁定协议；B01真实0组/0轮。',next='模型与允许工具就绪后固定相同输入、时间窗口和预算；不能统一精确模型时只能做产品观察对照，不作因果优势结论。'),
    dict(id='DEPLOY',state='held_after_review_rejection',requirement='最新构建升级主服务、旧任务保留及安装启动验收',evidence='主服务旧后端，coding031只读就绪检查不等于部署；部署示例所在报告命令曾被审批拒绝。',next='需要该执行限制得到解决后才能执行主升级；不拆分/改写重试被拒操作，不用隔离测试冒充主部署。'),
    dict(id='STDIO',state='new_transport_check_not_run',requirement='最新宿主来源链经真实 MCP stdio 运行',evidence='testing067进程内FastMCP和ASGI通过，新子进程检查因脚本生成审批拒绝未运行。旧stdio证据仍限旧冻结版本。',next='保留缺口，待执行条件明确后检验实际传输；不把17完整+HD15部分验证写成18全链通过。'),
    dict(id='SOURCES',state='partial_live_coverage',requirement='所有声称支持来源的领域、空结果、分页、时间及失败覆盖',evidence='065：YouTube5题元数据；专利2题详情、1题too_large、2题未运行。通用网页搜索仍不稳定；B站/arxiv已有独立历史样本。',next='免费账户/准入配置由用户提供后验证相应官方路线；公开路线维持明确限制，不把元数据当字幕、片段当全文，不无限重试或购买服务。'),
    dict(id='HOST',state='conditional_not_live_verified',requirement='Codex自动发现链接、插件正文读取完整真实链',evidence='f4dbcbb及2053ad7协议和UI已有离线证据；宿主搜索/费用字段仍为客户端声明。',next='核实当前宿主真实工具和无新增费用依据后做一次有凭据的实际链；未知费用不自动调用，手工指定URL仍可使用。'),
    dict(id='VISUAL',state='partial',requirement='复用用户认可的原版界面并确认新增模块效果',evidence='实际原版源码与浏览器截图；中文来源摘要独立8组通过。截图不自动等于用户认可。',next='用实际页面确认最终效果；不重做另一套界面，也不根据截图推断完整使用体验。')]
record=dict(created_at=datetime.now().astimezone().isoformat(),head=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip(),scope='Full v0.10 and user goal retained; not a release acceptance',inputs_sha256=hashes,requirements=matrix['requirements'],release_gates=gates,verdict='not_achieved',model_comparison_runs=0,notes=['No new application changes, source/model calls or deployment in this audit.','Matrix statuses have their original broad requirement scope; partial does not mean no implementation exists.','Pending independent acceptance work must finish before treating all available progress as exhausted.'])
out.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>完整第一版交付前核对</title><style>body{font:16px/1.8 system-ui;max-width:1280px;margin:32px auto;padding:24px;color:#173648}table{border-collapse:collapse;width:100%}td,th{border:1px solid #d4dee4;padding:12px;text-align:left;vertical-align:top}aside{background:#fff0d6;padding:18px}.scroll{overflow:auto}</style><h1>完整第一版交付前核对</h1><aside>结论：尚未完成，不应发布为完整验收通过。已经实现并验证多项模块，但真实研究质量、完整宿主运行及三组对比不能用局部接口测试替代。</aside>'
html+='<p>按v0.10和原用户目标保留全部范围。本页是现状审计，不替代产品方案或独立验收。没有新模型、来源请求或部署。</p><h2>关键交付门槛</h2><div class="scroll"><table><tr><th>门槛</th><th>当前证据</th><th>下一步与依赖</th></tr>'+''.join(f'<tr><td>{e(g["requirement"])}<br>{e(g["state"])}</td><td>{e(g["evidence"])}</td><td>{e(g["next"])}</td></tr>' for g in gates)+'</table></div>'
html+='<h2>逐项范围快照</h2><p>39项的证据与未验范围直接取自当前独立矩阵；不因本次整理提高状态。后续变化以新的矩阵为准，输入字节哈希保存在JSON。</p><div class="scroll"><table><tr><th>ID</th><th>要求</th><th>独立状态</th><th>已证实及剩余范围</th></tr>'+''.join(f'<tr><td>{e(r["id"])}</td><td>{e(r["requirement"])}</td><td>{e(r["status"])}</td><td>{e(r.get("actual",""))}</td></tr>' for r in matrix['requirements'])+'</table></div>'
html+='<p><a href="leader-readiness-audit-067.json">完整快照与哈希</a> · <a href="index.html">最新开发总览</a> · <a href="leader-source-coverage-065.html">最新真实免费来源补测</a></p></html>'
(ROOT/'reports/leader-readiness-audit-067.html').write_text(html,encoding='utf-8')
print(json.dumps(dict(requirements=len(matrix['requirements']),gates=len(gates),verdict='not_achieved')))
