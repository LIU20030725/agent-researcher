"""Offline package source and pinned-patch contract checks; never installs."""
import hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from package_plugin import source_snapshot
from install_local import content_for,prepare,InstallError
from dependency_provenance import validate_upstream,PIN

class Packaging(unittest.TestCase):
 def test_actual_reviewed_patch(self):
  provenance=validate_upstream(ROOT)
  self.assertEqual(provenance['base_commit'],PIN)
  head=subprocess.check_output(['git','-C',str(ROOT/'upstream'),'rev-parse','HEAD'],text=True).strip()
  self.assertEqual(provenance['patched_commit'],head)
 def test_current_source_and_skill(self):
  files=content_for({'checkout':str(ROOT),'python':'explicit-python','readiness':'review-only'})
  prefix='plugins/codex-research-local/'
  for name in ('native_drafts.py','native_worker.py','native_projects.py'):
   self.assertEqual(files[prefix+'source/research_service/'+name],(ROOT/'research_service'/name).read_bytes())
  self.assertEqual(files[prefix+'skills/research/SKILL.md'],(ROOT/'skills/research/SKILL.md').read_bytes())
  for resource in ('SKILL.md', 'LICENSE.md'):
   path='skills/research/references/humanizer-zh/'+resource
   self.assertEqual(files[prefix+path],(ROOT/path).read_bytes())
  record=json.loads(files['local-install-record.json'])
  self.assertEqual(record['kind'],'local-checkout-reference-not-standalone')
  for name,digest in record['files'].items():self.assertEqual(hashlib.sha256(files[name]).hexdigest(),digest)
  self.assertFalse(any(x in n.split('/') for n in files for x in ('state','work','logs','.venv','accounts')))
 def test_allowlisted_extensions(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'research_service').mkdir();(root/'skills/research').mkdir(parents=True)
   (root/'.codex-plugin').mkdir()
   (root/'.codex-plugin/plugin.json').write_text(json.dumps({'name':'codex-research-local','version':'0.0.0','mcpServers':'./.mcp.json','skills':'./skills/'}),encoding='utf-8')
   (root/'research_service/mcp_server.py').write_text('# synthetic')
   for name in ('credentials.json','accounts.db','secret.env','events.log'):(root/'research_service'/name).write_text('synthetic secret')
   (root/'skills/research/SKILL.md').write_text('skill')
   required_assets=('frontend/mcp-app/dist/index.html','scripts/prepare-media-runtime.ps1')
   for name in required_assets:
    path=root/name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text('fixture')
   self.assertEqual(set(source_snapshot(root)),{'source/research_service/mcp_server.py','skills/research/SKILL.md',
      'source/frontend/mcp-app/dist/index.html','setup/prepare-media-runtime.ps1'})
 def test_immutable_output(self):
  with tempfile.TemporaryDirectory() as d:
   output=Path(d)/'bundle';check={'checkout':str(ROOT),'python':'explicit-python'}
   prepare(check,output);prepare(check,output)
   (output/'unexpected.txt').write_text('preserve')
   with self.assertRaises(InstallError):prepare(check,output)
   self.assertTrue((output/'unexpected.txt').exists())

if __name__=='__main__':unittest.main()
