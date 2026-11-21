"""Independent read-only preflight + exported-result contract probe (stdlib only).

python tests/testing_probe.py [--result path/to/export.json]
No network, service startup, credential reads, or application modifications.
Result shape is proposed until implementation schema is coordinated.
"""
import argparse
import datetime
import html
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def validate_result(data):
    problems = []
    docs = data.get('documents', [])
    evidence = data.get('evidence', [])
    runs = data.get('source_runs', [])
    if not isinstance(docs, list) or not isinstance(evidence, list) or not isinstance(runs, list):
        return ['documents/evidence/source_runs must be lists']
    ids = {d.get('document_id') for d in docs if isinstance(d, dict)}
    if len(ids) != len(docs) or None in ids:
        problems.append('document IDs missing or duplicated')
    for d in docs:
        if not isinstance(d, dict):
            problems.append('document must be object')
            continue
        for key in ('platform', 'original_id', 'url', 'read_level'):
            if not d.get(key):
                problems.append('document missing ' + key)
    for e in evidence:
        if not isinstance(e, dict) or e.get('document_id') not in ids:
            problems.append('dangling evidence reference')
    allowed = {'unconfigured','auth_required','network_error','rate_limited','quota_exhausted','success','empty'}
    for run in runs:
        if not isinstance(run, dict):
            problems.append('source run must be object')
            continue
        if run.get('status') not in allowed:
            problems.append('invalid source status')
        if run.get('status') == 'empty' and (run.get('result_count') != 0 or run.get('error')):
            problems.append('empty must mean successful zero results')
    if not data.get('task_id'):
        problems.append('missing task_id')
    if not runs:
        problems.append('missing source execution records')
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--result', type=Path)
    args = parser.parse_args()
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat()
    cases = json.loads((ROOT/'tests/testing-cases.json').read_text(encoding='utf-8'))
    checks = []
    def check(name, status, actual):
        checks.append(dict(name=name, status=status, actual=actual))
    git = subprocess.run(['git','-C',str(ROOT/'upstream'),'rev-parse','--verify','HEAD'], capture_output=True, text=True)
    check('upstream pinned commit', 'observed' if git.returncode == 0 else 'blocked', git.stdout.strip() if git.returncode == 0 else 'No readable HEAD; checkout may still be in progress')
    manifests = [str(p.relative_to(ROOT)) for pattern in ('pyproject.toml','package.json','requirements.txt') for p in ROOT.glob('*/'+pattern)]
    check('manifest inventory', 'observed' if manifests else 'blocked', ', '.join(manifests) or 'No application manifests at project / direct child level')
    if args.result:
        try:
            problems = validate_result(json.loads(args.result.read_text(encoding='utf-8')))
            check('offline exported-result contract (proposed schema)', 'fail' if problems else 'pass', '; '.join(problems) or 'Structural checks passed; does not prove source authenticity or runtime behavior')
        except (ValueError, TypeError, AttributeError, OSError) as exc:
            check('offline exported-result contract', 'fail', type(exc).__name__)
    else:
        check('application behavior', 'not_run', 'No result supplied; implementation entry points require coordination')
    esc = lambda x: html.escape(str(x))
    rows = ''.join('<tr>'+''.join('<td>'+esc(c[k])+'</td>' for k in ('name','status','actual'))+'</tr>' for c in checks)
    matrix = ''.join('<tr>'+''.join('<td>'+esc(c[k])+'</td>' for k in ('id','mode','priority','area','steps','expected'))+'<td>not_run</td></tr>' for c in cases)
    report = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>独立测试首轮</title><style>body{font:15px/1.6 system-ui;margin:32px;color:#17202a}table{border-collapse:collapse;width:100%;margin:20px 0}td,th{border:1px solid #ccd3da;padding:9px;text-align:left}th{background:#eef3f7}</style><h1>独立测试首轮：工程就绪与契约准备</h1><p>'+esc(now)+'</p><p>结论：未达到发布验收。离线结构检查不等于真实来源或应用端到端通过。当前无网络调用、费用、Cookie读取或账号写入。</p><h2>本轮实际执行与证据</h2><p>复现：在项目根目录运行 python tests/testing_probe.py。检查只读取Git HEAD和清单文件存在性。</p><table><tr><th>检查</th><th>状态</th><th>实际证据</th></tr>'+rows+'</table><h2>待执行清单</h2><p>下列均为测试设计，尚未执行；priority是风险优先级，不代表已确认缺陷严重度。各源真实认证/免费额度仍须项目内验证。</p><table><tr><th>ID</th><th>模式</th><th>优先级</th><th>范围</th><th>复现步骤</th><th>预期</th><th>状态</th></tr>'+matrix+'</table><h2>问题、限制与交接</h2><p>准备阻塞（非产品缺陷）：应用入口、实际导出schema和可运行服务尚待代码线程交付；得到后绑定契约并执行。不得以本脚本推断源码尚无实现。未启动原版UI，因此不能判断视觉复用或回归。真实模型与免费来源配置未检查；不读取任何密钥文件。</p><p>下一轮：绑定实际API/MCP入口，执行O01/O02/O05/O06/O09，建立独立故障复现；随后验证真实网页+B站及原版UI。测试线程不修改应用源码。完整首版范围保持在清单中。</p></html>'
    (ROOT/'reports').mkdir(exist_ok=True)
    (ROOT/'reports/testing-001.html').write_text(report, encoding='utf-8')
    status = dict(role='testing', iteration=1, updated_at=now, state='awaiting_application_contract', release_verdict='not_ready', checks=checks, live_tests_executed=0, planned_case_count=len(cases), report='reports/testing-001.html', next=['bind actual API/export schema','execute offline behavioral contracts','execute authorized free live sources'], application_modified=False)
    (ROOT/'coordination').mkdir(exist_ok=True)
    (ROOT/'coordination/testing-status.json').write_text(json.dumps(status,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(status,ensure_ascii=False,indent=2))
    return int(any(c['status']=='fail' for c in checks))


if __name__ == '__main__':
    raise SystemExit(main())
