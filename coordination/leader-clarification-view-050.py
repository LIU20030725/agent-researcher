"""Run a pinned application snapshot for synthetic, zero-call UI acceptance."""
import argparse, asyncio, io, json, os, re, socket, subprocess, sys, tarfile, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('commit')
parser.add_argument('--seconds', type=int, default=300)
args = parser.parse_args()
if not re.fullmatch(r'[0-9a-f]{7,40}', args.commit):
    raise SystemExit('Expected explicit commit')
work = ROOT / 'work' / ('leader-clarification-' + uuid.uuid4().hex[:10])
snapshot = work / 'snapshot'
snapshot.mkdir(parents=True)
for repo, revision, subtree, target in [
    (ROOT, args.commit, 'research_service', snapshot),
    (ROOT / 'upstream', 'ddd4db36208d9c8e49f3b2436efda97baecb5433', 'frontend', snapshot / 'upstream'),
]:
    target.mkdir(parents=True, exist_ok=True)
    archive = subprocess.check_output(['git', '-C', str(repo), 'archive', revision, subtree])
    with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
        bundle.extractall(target, filter='data')
os.environ['RESEARCH_DB'] = str(work / 'isolated.sqlite3')
os.environ.pop('RESEARCH_MODEL_CONFIG', None)
sys.path.insert(0, str(snapshot))
from research_service.app import app, service, BUILD_HASH

draft = service.clarifications.create({
    'raw_request': '离线模拟验收：调研工业缺陷检测方案，必须本地部署，排除云端服务。',
    'origin': 'manual',
    'brief': {'query': '离线模拟验收：工业缺陷检测', 'sources': ['arxiv'],
              'max_source_calls': 0, 'generate_report': False,
              'hard_conditions': ['必须本地部署'], 'exclusions': ['排除云端服务']},
    'questions': [{'id': 'sample_count', 'text': '可提供多少张正常样本？',
                   'reason': '样本规模会影响候选技术路线。', 'blocking': True}],
})
original_connect = socket.socket.connect
attempts = []
def loopback_only(sock, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1', 'localhost'):
        attempts.append('blocked non-loopback connect')
        raise RuntimeError('Synthetic UI acceptance denies outbound networking')
    return original_connect(sock, address)
socket.socket.connect = loopback_only

@app.get('/leader-fixture-status')
async def fixture_status():
    return {'draft_id': draft['draft_id'], 'commit': args.commit, 'build_hash': BUILD_HASH,
            'database': str(work / 'isolated.sqlite3'), 'outbound_attempts': attempts,
            'question_origin': 'synthetic fixture, not AI-generated', 'tasks': service.store.list_tasks()}

import uvicorn
server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=8766, log_level='warning'))
async def main():
    async def stop():
        await asyncio.sleep(max(30, min(args.seconds, 600)))
        server.should_exit = True
    metadata = {'url': 'http://127.0.0.1:8766/?draft_id=' + draft['draft_id'],
                'draft_id': draft['draft_id'], 'commit': args.commit, 'build_hash': BUILD_HASH,
                'database': str(work / 'isolated.sqlite3'), 'snapshot': str(snapshot)}
    (work / 'manifest.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    print(json.dumps(metadata), flush=True)
    timer = asyncio.create_task(stop())
    try:
        await server.serve()
    finally:
        timer.cancel()
asyncio.run(main())
