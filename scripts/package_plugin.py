"""Build the small local-dev plugin; never copies state, secrets or dependencies."""
import json
from pathlib import Path
import shutil

root = Path(__file__).resolve().parents[1]
package = root / 'plugins/codex-research-local'
(package / '.codex-plugin').mkdir(parents=True, exist_ok=True)
(package / 'skills/research').mkdir(parents=True, exist_ok=True)
shutil.copyfile(root / '.codex-plugin/plugin.json', package / '.codex-plugin/plugin.json')
shutil.copyfile(root / 'skills/research/SKILL.md', package / 'skills/research/SKILL.md')
command = str(root / '.venv/Scripts/python.exe')
(package / '.mcp.json').write_text(json.dumps({'mcpServers': {'codex-research-local': {'command': command, 'args': ['-m', 'research_service.launcher']}}}, ensure_ascii=False, indent=2), encoding='utf-8')
print(str(package))
