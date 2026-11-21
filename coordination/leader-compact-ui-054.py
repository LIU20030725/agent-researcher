"""Record bounded actual CUA display evidence; never submit a task."""
import hashlib
import json
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports'
opener = build_opener(ProxyHandler({}))
with opener.open('http://127.0.0.1:8765/health', timeout=5) as response:
    health = json.load(response)
js = ROOT / 'research_service/static/research.js'
digest = hashlib.sha256(js.read_bytes()).hexdigest()
ax = (OUT / 'leader-compact-ui-054-compact.txt').read_text(encoding='utf-8')
checks = {
    'served_ui_hash_matches_disk_after_observation': health['ui_build_hash'] == digest,
    'collapsed_settings_button': 'button (collapsed) 展开增强设置' in ax,
    'zero_budget_summary_retained': '来源调用上限 0' in ax,
    'condition_summary_retained': '仅本地部署（界面验收示例）' in ax,
    'model_off_summary': '模型生成 关闭（仅采集资料）' in ax,
    'original_report_control_preserved': 'What type of report would you like me to generate?' in ax,
}
evidence = {
    'scope': 'Actual original UI display-only CUA walkthrough; no task submitted',
    'health_after': health, 'ui_sha256': digest, 'checks': checks,
    'steps': ['Open main service fresh tab; initial enhanced settings collapsed',
              'Expand settings using displayed button',
              'Set synthetic hard condition and source call budget 0',
              'Collapse; observe both values and model-off in visible summary'],
    'limitations': ['Observed a working-tree UI before coding freeze; match final freeze hash before reuse',
                    'No browser network interception in this check; zero POST proof belongs to independent tests',
                    'No task, draft, model, source, history or mobile workflow exercised',
                    'No user visual approval inferred from this screenshot'],
    'screenshot': 'leader-compact-ui-054.jpg', 'ax': 'leader-compact-ui-054-compact.txt',
}
(OUT / 'leader-compact-ui-054.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
(OUT / 'leader-compact-ui-054.html').write_text('''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>054 原版UI简洁模式实际检查</title><style>body{max-width:1050px;margin:32px auto;font:16px/1.7 system-ui;background:#f2f5f6;color:#19313a;padding:24px}img{max-width:100%}section{background:white;padding:24px;margin:18px 0}</style><h1>054 原版 UI 简洁模式实际检查</h1><section><h2>预期与实际</h2><p>沿用 GPT Researcher 原版表单；增强设置默认收起，用户可以展开编辑。实际操作展开、填写合成条件和零来源预算、收起后，摘要保留来源、预算、模型关闭和条件，截图中文字可辨。</p><p>展示问题范围检查通过；没有提交任务、保存草稿或生成模型报告。不是整个 U02 或整套产品验收。</p><img src="leader-compact-ui-054.jpg" alt="原版界面中的折叠增强区域，保留条件和预算摘要"></section><section><h2>复现与边界</h2><p>打开本地8765首页→Start Researching→展开增强设置→硬条件输入“仅本地部署（界面验收示例）”→调用上限设0→收起。该记录观察开发工作树，须与最终冻结UI哈希匹配后纳入固定版本验收。</p><p>本次没有拦截浏览器网络，不能仅凭操作步骤证明全部零POST；无历史、移动端或草稿保护验收。初始截图未覆盖增强区，因此最终滚动后重新保存截图与完整AX。</p><a href="leader-compact-ui-054.json">健康信息、哈希及6项检查</a></section></html>''', encoding='utf-8')
print(json.dumps({'checks': checks, 'ui_sha256': digest}, ensure_ascii=False))
assert all(checks.values())
