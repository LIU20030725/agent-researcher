"""Offline upgrade catalog identity and explicit runtime binding contracts."""
import ast,hashlib,json,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from install_local import service_binding,prepare,InstallError
class Upgrade(unittest.TestCase):
 def test_pair_and_local_only(self):
  for url,db in [('http://127.0.0.1:8774',None),('http://127.0.0.2:8774','x'),('http://[::1]:8774','x'),('http://user@127.0.0.1:8774','x'),('http://127.0.0.1:8774/path','x'),('http://127.0.0.1:8774',r'\\server\share\db'),('http://127.0.0.1:8774','C:/file:stream')]:
   with self.subTest(url=url,db=db),self.assertRaises(InstallError):service_binding(url,db)
 def test_prepared_current_sources(self):
  with tempfile.TemporaryDirectory() as d:
   db=Path(d)/'fixture.sqlite';db.touch();env=service_binding('http://127.0.0.1:8774',str(db))
   out=Path(d)/'catalog';prepare({'checkout':str(ROOT),'python':'explicit-python','service_env':env,'readiness':'fixture-only'},out)
   prefix=out/'plugins/codex-research-local'
   server=json.loads((prefix/'.mcp.json').read_text(encoding='utf-8'))['mcpServers']['codex-research-local']
   self.assertEqual(server['env'],env)
   self.assertEqual(json.loads((out/'.agents/plugins/marketplace.json').read_text(encoding='utf-8'))['name'],'research-codex-prepared')
   self.assertEqual((prefix/'skills/research/SKILL.md').read_bytes(),(ROOT/'skills/research/SKILL.md').read_bytes())
   tree=ast.parse((prefix/'source/research_service/mcp_server.py').read_text(encoding='utf-8'))
   names={n.name for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
   self.assertIn('pause_native_research',names)
   record=json.loads((out/'local-install-record.json').read_text(encoding='utf-8'))
   for name,digest in record['files'].items():self.assertEqual(hashlib.sha256((out/name).read_bytes()).hexdigest(),digest)
if __name__=='__main__':unittest.main()
