"""Launcher identity routing; in-memory HTTP only and all process launches forbidden."""
import hashlib,html,io,json,os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from research_service import launcher as l
from offline_transport_guard import deny_external_network
checks=[];network=[]
with tempfile.TemporaryDirectory() as temp,deny_external_network(network),patch.object(l.subprocess,'Popen',side_effect=AssertionError('process launch forbidden')) as spawn:
    for name in ('explicit_healthy','unavailable','wrong_hash','wrong_db','external_rejected','default_healthy'):
        urls=[]
        env={'RESEARCH_DB':str(Path(temp)/'isolated.sqlite')}
        if name!='default_healthy':env['RESEARCH_SERVICE_URL']='https://example.org' if name=='external_rejected' else 'http://127.0.0.1:8774'
        class Opener:
            def open(self,url,timeout):
                urls.append(url)
                if name=='unavailable':raise OSError('fixture unavailable')
                data={'status':'ok','upstream_commit':'ddd4db36208d9c8e49f3b2436efda97baecb5433','build_hash':hashlib.sha256(b''.join(p.read_bytes() for p in sorted((ROOT/'research_service').glob('*.py')))).hexdigest(),'instance_id':l.instance_identity(ROOT,l.effective_database(ROOT))}
                if name=='wrong_hash':data['build_hash']='wrong'
                if name=='wrong_db':data['instance_id']='wrong'
                return io.BytesIO(json.dumps(data).encode())
        try:
            with patch.dict(os.environ,env),patch.object(l,'build_opener',return_value=Opener()):
                if name=='default_healthy':os.environ.pop('RESEARCH_SERVICE_URL',None)
                failed=False
                try:l.ensure_service()
                except (RuntimeError,ValueError):failed=True
                assert failed==(name not in ('explicit_healthy','default_healthy'))
            assert urls==([] if name=='external_rejected' else ['http://127.0.0.1:'+('8765' if name=='default_healthy' else '8774')+'/health']),urls
            assert not spawn.called
            checks.append({'name':name,'status':'pass','http_fixture_urls':urls,'process_launches':0})
        except BaseException as e:checks.append({'name':name,'status':'fail','error':str(e)})
result={'scope':'actual launcher and service URL validation, mocked HTTP opener; no service startup; default healthy reuse only','checks':checks,'network_attempts':network,'source_sha256':hashlib.sha256((ROOT/'research_service/launcher.py').read_bytes()).hexdigest()}
out=ROOT/'reports/testing-phase1-launcher'
out.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
out.with_suffix('.html').write_text('<!doctype html><meta charset="utf-8"><h1>Launcher routing regression</h1><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf-8')
print(json.dumps(result));sys.exit(int(bool(network) or any(c['status']=='fail' for c in checks)))
