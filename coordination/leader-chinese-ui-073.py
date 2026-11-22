"""Record Chinese UI build and honest pending-browser status; no service startup."""
import json
from pathlib import Path
root = Path(__file__).resolve().parents[1]
build_id = (root/'frontend/.next/BUILD_ID').read_text().strip()
record = {
  'scope': 'Chinese original-style UI and no-cost regression',
  'source_freeze': '00458de', 'build_id': build_id,
  'build': 'passed, including TypeScript validation',
  'presentation_checks': '3 groups passed; no browser or network',
  'independent_backend_checks': ['reports/testing-072-backend.json', 'reports/testing-073-backend.json'],
  'changes': ['Chinese UI labels and accessible names; protocol/source prose preserved',
              'Validated current-revision model assessment display with evidence binding',
              'Source filter reset on revision change', 'Unknown elapsed time explicitly unrecorded', 'Archive filters use actual task statuses', 'Writing stage follows recorded model state', 'Fee declarations translated without implying billing verification'],
  'browser': 'not executed against the Chinese build',
  'startup': 'rejected by automatic approval: blocked by policy; no specific reason supplied',
  'policy': 'danger-full-access filesystem, approval never; escalation unavailable',
  'main_ui': 'old 3100 stopped for build; new 3100 not started',
  'test_ui': '3101 not attempted after preceding startup rejection',
  'real_source_calls': 0, 'real_model_calls': 0,
  'full_acceptance': False,
}
(root/'reports/leader-chinese-ui-073.json').write_text(json.dumps(record, ensure_ascii=False, indent=2)+'\n',encoding='utf-8')
(root/'reports/leader-chinese-ui-073.html').write_text('''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>中文原版界面：构建与测试记录</title><style>body{max-width:960px;margin:48px auto;padding:24px;background:#eee7d8;color:#1a1612;font:16px/1.8 system-ui}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #bbb3a5;padding:12px;text-align:left}code{overflow-wrap:anywhere}</style><h1>中文原版界面已构建，交互验收待启动</h1><p>源码冻结 00458de。保留 GPT Researcher 原版纸张、颜色、布局和字体层次；界面文案及无障碍名称改为中文，技术标识与用户、来源原文不翻译。</p><table><tr><th>项目</th><th>结果</th></tr><tr><td>生产构建、类型检查</td><td>通过</td></tr><tr><td>展示纯逻辑</td><td>3 组通过，包括有效建议、失败/旧版本/证据缺失回退、状态标签。</td></tr><tr><td>独立隔离后端</td><td>072/073 共 6 组检查通过；真实来源和模型调用均为 0。模拟调用不代表真实平台验证。</td></tr><tr><td>P2 条件表遗漏模型建议</td><td>代码修复：只显示当前版本有效且证据匹配的建议，保留未知与排除信息。浏览器复核待执行。</td></tr><tr><td>P2 历史筛选残留</td><td>代码修复：切换版本重置来源筛选。浏览器复核待执行。</td></tr><tr><td>中文浏览器 U01–U16</td><td>未完成，不计为通过。</td></tr></table><p>另已修复真实归档状态筛选、模型撰写阶段进度及费用声明中文化。<a href="leader-chinese-ui-073-build.log">最终构建日志</a>；独立回归结果见后续 testing076 报告。</p><h2>启动阻塞</h2><p>旧 3100 已在构建前停止。新服务启动命令被自动审批以 blocked by policy 拒绝，没有具体原因。文件系统完全访问不等于命令可获批准；当前审批为 never。未重试、换工具或拆分启动，3101 未启动。</p><p>用户可在本机 PowerShell 执行：<code>&amp; 'H:\\codex\\skill插件安装\\research-codex\\scripts\\start-next-ui.ps1'</code>。该脚本连接已有本地 8765 后端并在 3100 提供 UI，本身不触发研究。恢复允许的执行路径后继续完整交互测试。</p><h2>证据</h2><ul><li><a href="coding-043.html">中文化与修复报告</a></li><li><a href="testing-nextjs-interim-072.html">独立问题与隔离协议测试</a></li><li><a href="testing-073-backend.html">模拟来源、恢复及取消测试</a></li><li><a href="leader-chinese-ui-073.json">构建和运行状态记录</a></li></ul></html>''',encoding='utf-8')
p=root/'coordination/team.json';team=json.loads(p.read_text(encoding='utf-8-sig'))
team.update(status='chinese_ui_built_startup_approval_required',phase='Chinese build passed; startup rejected before browser regression',current_scope='Chinese UI and fixes at 00458de built successfully. Pure logic and isolated backend checks passed. Old UI stopped for build; new 3100 startup rejected blocked by policy, no specific reason, never prevents escalation. Chinese browser U01-U16 pending; no bypass or paid calls.',latest_root_audit='reports/leader-chinese-ui-073.html')
p.write_text(json.dumps(team,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('Recorded Chinese UI build and pending browser verification')
