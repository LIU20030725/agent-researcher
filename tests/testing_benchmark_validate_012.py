"""Create/validate an unexecuted benchmark scorecard. Never performs research."""
import copy, hashlib, html, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'tests/testing-benchmark-012.json'
METRICS = ['citation_support', 'factual_errors', 'key_dimension_coverage', 'task_completion', 'decision_value', 'research_blindspots', 'traceability', 'freshness', 'platform_reading_depth', 'image_traceability', 'ux_control', 'elapsed_seconds', 'input_tokens', 'cached_input_tokens', 'output_tokens', 'source_http_requests', 'incremental_non_token_cost']
def validate(data):
    assert data['winner'] is None, 'Pilot has no aggregate winner rule'
    assert data['cutoff'] == '2026-11-23T23:59:59+08:00'
    assert set(data['tracks']) == {'E', 'S'}
    for track in data['tracks'].values():
        assert set(track['arms']) == {'A', 'B', 'C'}
        for arm in track['arms'].values():
            assert arm['status'] in {'not_run', 'running', 'completed', 'blocked', 'failed'}
            assert set(arm['metrics']) == set(METRICS)
            for item in arm['metrics'].values():
                assert item['status'] in {'not_run', 'unknown', 'measured', 'reviewed'}
                if item['status'] in {'not_run', 'unknown'}:
                    assert item['value'] is None, 'Unknown/unrun is not zero'
            if arm['status'] == 'not_run':
                assert all(v['status'] == 'not_run' for v in arm['metrics'].values())
                assert arm['claims'] == [] and arm['report_artifact'] is None
            if arm['status'] in {'running', 'completed'}:
                assert data['budget']['frozen'] and arm['configuration_lock'], 'Freeze before execution'
            if arm['status'] == 'completed':
                assert arm['report_artifact'] and arm['report_sha256'] and arm['collection_finished_at']
            for source in arm['sources']:
                assert source['read_depth'] in {'unknown', 'metadata', 'snippet', 'body', 'abstract', 'claims', 'transcript', 'video_visual'}
                assert source['search_status'] in {'not_run', 'unknown', 'success', 'failed'}
                assert source['fetch_status'] in {'not_run', 'unknown', 'success', 'failed'}
    return True
def initial():
    plan = (ROOT/'coordination/testing-benchmark-plan.md').read_text(encoding='utf-8')
    prompt = '\n\n'.join(line[2:] for line in plan.splitlines() if line.startswith('> '))
    def arm(name):
        return dict(name=name,status='not_run',configuration_lock=None,blind_id=None,collection_started_at=None,collection_finished_at=None,report_artifact=None,report_sha256=None,metrics={k:dict(status='not_run',value=None,denominator=None,reason='尚未运行或评分') for k in METRICS},sources=[],images=[],claims=[],interventions=[],limits=[])
    return dict(schema_version=1,status='not_run',winner=None,scope='Single topic pilot; no general superiority claim',cutoff='2026-11-23T23:59:59+08:00',timezone='Asia/Shanghai',recent_window=['2026-10-25','2026-11-23'],prompt=prompt,prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),budget=dict(frozen=False,seconds=1200,observable_tokens=60000,source_http_requests=40,unique_documents=30,incremental_non_token_cost=0,currency='CNY'),randomization_seed=None,execution_order=None,shared_evidence_manifest=None,tracks={k:dict(description=d,arms={a:arm(n) for a,n in [('A','原版 GPT Researcher'),('B','Codex 原生生态'),('C','增强版')]}) for k,d in [('E','真实端到端生态比较'),('S','同证据合成对照，单独执行和解释')]},claim_schema=dict(claim_id='string',text='atomic claim',criticality='core|decision|minor',source_url='string|null',locator='string|null',source_excerpt='string|null',verdict='supported|partially_supported|unsupported|contradicted|unknown',reviewer='blind reviewer id',rationale='string'),image_schema=dict(source_url='string',document_url='string',content_sha256='string|null',actually_acquired='boolean',visually_analyzed='boolean',relevance='string',display_basis='string|unknown'))
def render(data):
    rows=''.join('<tr><td>'+html.escape(k)+'</td>'+''.join('<td>未运行 / 未评分</td>' for _ in range(3))+'</tr>' for k in METRICS)
    return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>三路报告对比 · 待执行</title><style>body{background:#eee9d9;color:#28271f;font:16px/1.7 system-ui;margin:40px auto;max-width:1120px;padding:24px}article{background:#f8f5ec;border:1px solid #ccc5af;padding:32px}h1,h2{font-family:Georgia,serif}table{width:100%;border-collapse:collapse}td,th{padding:10px;border-bottom:1px solid #ddd6c3;text-align:left}aside{padding:16px;background:#e7dfc8}pre{white-space:pre-wrap}a{color:#73512d}</style><article><h1>机器人灵巧手：三路报告对比</h1><aside>状态：全部未运行。当前没有分数、没有胜负结论。基线不可用不代表增强版更好。</aside><p>截止：2026-11-23 · Asia/Shanghai。第一轮只有同题三路各一次；不外推行业普适优势。</p><h2>先看报告质量，再看使用体验</h2><p>重点核查正确性、关键结论证据、研究盲点和决策价值。平台数和图片数不直接加分；未知不计零分。UX/可控性另列。</p><h2>E：端到端生态对照</h2><table><thead><tr><th>记录项</th><th>原版 GPT Researcher</th><th>Codex 原生生态</th><th>增强版</th></tr></thead><tbody>'+rows+'</tbody></table><h2>S：同证据合成对照</h2><p>未运行；公共资料包和同模型配置尚未冻结。与 E 分开评分，不能混合归因。</p><h2>共同问题</h2><pre>'+html.escape(data['prompt'])+'</pre><h2>执行前待冻结</h2><p>原版免费检索器与 API 模型、三路实际模型/推理档、版本、预算、随机顺序、盲评映射。拟议上限每路 20 分钟 / 60k 可观测 token / 40 次来源请求；不是费用授权。额外非 token 支出必须为 0。</p><h2>逐条证据审核</h2><p>目前 0 条已审查断言，这不是错误率 0。运行后按 claim_id、原子断言、来源原文/定位、裁决、严重性和审核人记录；无法访问为 unknown。</p><p><a href="../tests/testing-benchmark-012.json">机器可读空表</a> · <a href="../coordination/testing-benchmark-plan.md">完整规程</a> · <a href="testing-benchmark-readiness-011.html">本地原版就绪检查</a></p></article></html>'
if __name__ == '__main__':
    if not MANIFEST.exists(): MANIFEST.write_text(json.dumps(initial(),ensure_ascii=False,indent=2),encoding='utf-8')
    data=json.loads(MANIFEST.read_text(encoding='utf-8'));validate(data)
    checks=['valid_not_run']
    for label,mutate in [('unknown_zero',lambda d:d['tracks']['E']['arms']['A']['metrics']['citation_support'].update(status='unknown',value=0)),('premature_score',lambda d:d['tracks']['E']['arms']['C']['metrics']['decision_value'].update(status='reviewed',value=4)),('premature_winner',lambda d:d.update(winner='C')),('unfrozen_run',lambda d:d['tracks']['E']['arms']['B'].update(status='running'))]:
        bad=copy.deepcopy(data);mutate(bad)
        try:validate(bad)
        except AssertionError:checks.append(label)
        else:raise AssertionError('Guard failed: '+label)
    (ROOT/'reports/testing-benchmark-comparison-012.html').write_text(render(data),encoding='utf-8')
    print(json.dumps(dict(validator_checks=checks,benchmark_status='not_run',model_calls=0,source_calls=0),ensure_ascii=False))
