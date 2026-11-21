"""Preserve the original observed failure beside the first post-fix result."""
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
latest = json.loads((ROOT/'reports/leader-supplement-010.json').read_text(encoding='utf-8'))
original = dict(requested_additional_calls=1, prior_unused_calls=4, actual_fixture_dispatches=['search','fetch'], recorded_new_calls=2, network_calls=0, source_before='f063647ef85b59df2aad416f4127089919beed3bdb7db9d54cdddeb9a3217518', source_after='f063647ef85b59df2aad416f4127089919beed3bdb7db9d54cdddeb9a3217518', status='open', provenance='Restored from leader tool result; original report was overwritten by a coding-owner rerun.')
record = dict(original=original, post_fix=latest, verdict='Simple Bilibili case no longer reproduces; broader independent testing still required. Patent two-request boundary remains tracked by testing-012.')
(ROOT/'reports/leader-supplement-010-history.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
page = '<!doctype html><meta charset="utf-8"><title>补搜预算历史与复验</title><style>body{font:16px/1.7 system-ui;max-width:1000px;margin:40px auto}pre{white-space:pre-wrap}</style><h1>补搜独立预算：原始问题与修复证据</h1><p>原问题P1已真实离线复现：追加1次预算，旧额度余额使搜索和详情共派发2次。编码修复后的简单案例仅派发搜索1次；完整边界仍待独立验收，不能据此关闭专利两请求操作的剩余问题。</p><p>记录更正：编码复跑原脚本时意外覆盖了原JSON/HTML。本页从leader原工具输出恢复失败记录，并并列保存覆盖后的复验结果。脚本现只向标准输出写结果，不再覆盖报告。全部为真实service加内存适配器，无网络或费用。</p><p>复现：.venv/Scripts/python.exe coordination/leader-supplement-probe.py</p><pre>'+html.escape(json.dumps(record,ensure_ascii=False,indent=2))+'</pre>'
(ROOT/'reports/leader-supplement-010.html').write_text(page,encoding='utf-8')
