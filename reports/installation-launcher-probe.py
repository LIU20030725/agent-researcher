"""Read-only launcher audit. All health HTTP and process starts are mocked."""
import ast,hashlib,importlib.util,io,json,os,socket,sys
from pathlib import Path
from unittest.mock import patch,Mock
ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'reports/installation-launcher-fixtures'
for name in ['checkout-a','checkout-b']:
    directory=FIX/name/'research_service';directory.mkdir(parents=True,exist_ok=True)
    file=directory/'synthetic.py'
    if file.exists():assert file.read_bytes()==b'SYNTHETIC_CODE = 1\n'
    else:file.write_bytes(b'SYNTHETIC_CODE = 1\n')
spec=importlib.util.spec_from_file_location('launcher_under_audit',ROOT/'research_service/launcher.py');launcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(launcher)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
before=sha(ROOT/'research_service/launcher.py')
codehash=hashlib.sha256(b'SYNTHETIC_CODE = 1\n').hexdigest()
base=dict(status='ok',upstream_commit='ddd4db36208d9c8e49f3b2436efda97baecb5433',build_hash=codehash,ui_build_hash='synthetic-ui')
records=[]
def run(name,caller_root,service_root,caller_db,service_db,payload):
    calls=[]
    class Opener:
        def open(self,url,timeout=None):
            calls.append(dict(url=url,timeout=timeout));return io.BytesIO(json.dumps(payload).encode())
    with patch.object(launcher,'ROOT',caller_root),patch.object(launcher,'build_opener',return_value=Opener()),patch.object(launcher.subprocess,'Popen',side_effect=AssertionError('MUST NOT start a process')) as spawn,patch.dict(os.environ,{'RESEARCH_DB':str(caller_db)},clear=True):
        healthy=launcher.healthy();error=None
        try:launcher.ensure_service()
        except RuntimeError as exc:error=str(exc)
    records.append(dict(name=name,caller_checkout=str(caller_root),server_checkout=str(service_root),caller_database=str(caller_db),server_database=str(service_db),healthy_returned=healthy,ensure_service_returned_without_error=error is None,error=error,spawn_calls=spawn.call_count,mock_health_requests=calls,server_identity_fields_sent=False))
A=FIX/'checkout-a';B=FIX/'checkout-b'
run('control_same_checkout_same_db',A,A,A/'state/research.sqlite3',A/'state/research.sqlite3',base)
run('same_code_different_checkout_defaults',B,A,B/'state/research.sqlite3',A/'state/research.sqlite3',base)
run('same_checkout_explicit_different_database',A,A,FIX/'selected-B.sqlite3',FIX/'server-A.sqlite3',base)
run('control_changed_code_rejected',B,A,B/'state/research.sqlite3',A/'state/research.sqlite3',base|{'build_hash':'different-code'})
assert records[0]['healthy_returned'] and records[0]['ensure_service_returned_without_error']
assert all(r['healthy_returned'] and r['ensure_service_returned_without_error'] for r in records[1:3])
assert records[3]['healthy_returned'] is False and records[3]['error']
assert all(r['spawn_calls']==0 for r in records)
assert sha(ROOT/'research_service/launcher.py')==before
# Only inspect app syntax; never import app (which opens a Store).
parsed=ast.parse((ROOT/'research_service/app.py').read_text(encoding='utf-8-sig'))
health=next(n for n in parsed.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='health')
returned=next(n for n in ast.walk(health) if isinstance(n,ast.Return)).value
keys=[x.value for x in returned.keys if isinstance(x,ast.Constant)]
assert 'build_hash' in keys and not any(k in keys for k in ['checkout_id','database_id','instance_id','config_fingerprint'])
evidence=dict(verdict='reproduced_identity_validation_gap',severity='P1 functional instance isolation',scope='synthetic health replies through actual launcher.healthy/ensure_service; no actual task data or live service queried',health_keys=keys,records=records,source_hashes={name:sha(ROOT/name) for name in ['research_service/launcher.py','research_service/app.py','research_service/mcp_server.py','scripts/install_local.py','README.md']},actual_network_requests=0,processes_started=0,app_imported=False,databases_opened=0,source_modified=False)
(ROOT/'reports/installation-launcher-001-evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(evidence,ensure_ascii=True,indent=2))
