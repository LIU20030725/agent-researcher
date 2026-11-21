"""Offline launcher version identity probe, no process launch or network."""
import hashlib
import html
import io
import json
from pathlib import Path
import sys
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research_service import launcher

payload = dict(status='ok', upstream_commit='ddd4db36208d9c8e49f3b2436efda97baecb5433', build_hash='stale-extension-build')
opener = MagicMock()
opener.open.return_value.__enter__.return_value = io.BytesIO(json.dumps(payload).encode())
with patch.object(launcher, 'build_opener', return_value=opener):
    accepted = launcher.healthy()
result = dict(stale_build_accepted=accepted, mocked_health=payload, network_calls=0, processes_started=0, source_sha256=hashlib.sha256((ROOT/'research_service/launcher.py').read_bytes()).hexdigest(), status='open' if accepted else 'not_reproduced')
page = '<!doctype html><meta charset="utf-8"><title>Launcher build identity review</title><style>body{font:16px/1.6 system-ui;max-width:980px;margin:40px auto}pre{white-space:pre-wrap}</style><h1>插件启动器接受旧服务版本</h1><p>P2 open：健康检查只比较上游提交，未比较扩展构建或服务协议。实际healthy()面对已知不同build_hash仍返回true。若升级后旧服务占用8765，插件会连接旧API，用户可能看到新版界面与旧后端混用。</p><p>复现：.venv/Scripts/python.exe coordination/leader-launcher-probe.py。真实healthy函数，模拟HTTP响应，无网络、进程启动或配置修改。预期发现不匹配后给出明确升级/重启提示；不能未经判断杀死现有任务。下一步需安装/更新端到端验证。</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>'
# Preserve the original report: regression runs print evidence without overwriting it.
print(json.dumps(result))
