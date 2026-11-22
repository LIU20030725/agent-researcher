"""Targeted regression for testing052 non-string proxy only; no suite rerun."""
import hashlib,html,io,json,subprocess,sys,zipfile
from pathlib import Path
from unittest.mock import patch
from offline_transport_guard import deny_external_network
ROOT=Path(__file__).resolve().parents[1];SNAP=ROOT/'tests/clarification-058-snapshot';SNAP.mkdir(exist_ok=True)
files=['research_service/__init__.py','research_service/youtube_public.py','research_service/bilibili.py','research_service/storage.py']
with zipfile.ZipFile(io.BytesIO(subprocess.check_output(['git','archive','--format=zip','5cc203d',*files],cwd=ROOT))) as z:z.extractall(SNAP)
sys.path.insert(0,str(SNAP))
from research_service.youtube_public import YouTubePublic
from research_service.bilibili import SourceError
attempts=[];http_clients=[];result={}
def forbidden_client(*a,**kw):http_clients.append(True);raise AssertionError('HTTP client must not be constructed')
with deny_external_network(attempts),patch('httpx.AsyncClient',forbidden_client):
 try:YouTubePublic(proxy_url=123);raise AssertionError('nonstring proxy accepted')
 except SourceError as e:
  assert e.status=='unconfigured';assert '123' not in e.message and 'decode' not in e.message
  result=dict(exception_type=type(e).__name__,status=e.status,message=e.message)
assert not attempts and not http_clients
d=dict(iteration=58,freeze='5cc203d',status='pass',regression='testing052 nonstring proxy AttributeError closed by independent direct constructor check',expected='SourceError unconfigured sanitized zero HTTP',actual=result,http_clients_created=len(http_clients),network_attempts=attempts,model_calls=0,hashes={n:hashlib.sha256((SNAP/n).read_bytes()).hexdigest() for n in files},scope='Only proxy_url=123 constructor regression; no broader rerun or live test.')
s=json.dumps(d,ensure_ascii=False,indent=2);(ROOT/'reports/testing-058-evidence.json').write_text(s,encoding='utf-8');(ROOT/'reports/testing-058.html').write_text('<!doctype html><meta charset="utf-8"><h1>058 YouTube proxy类型P3定向回归通过</h1><p>复现 python tests/testing_youtube_proxy_058.py。固定5cc203d，仅直接构造proxy_url=123，期望脱敏SourceError/unconfigured且零请求；实际通过。保留052原AttributeError记录。</p><pre>'+html.escape(s)+'</pre>',encoding='utf-8');(ROOT/'coordination/testing-status.json').write_text(s,encoding='utf-8');print(s)
