import json,os,subprocess,sys,uuid
from pathlib import Path
root=Path(__file__).resolve().parents[1];base=root/'tests'/('installer 独立 '+uuid.uuid4().hex[:8]);base.mkdir();checkout=base/'目标 checkout 中文'
def run(args):subprocess.run([str(a) for a in args],cwd=base,env={**os.environ,'GIT_LFS_SKIP_SMUDGE':'1'},check=True,capture_output=True,timeout=60)
run(['git','clone','--local','--no-hardlinks','--quiet',root,checkout])
run(['git','clone','--shared','--quiet',root/'upstream',checkout/'upstream'])
run([sys.executable,'-m','venv','--without-pip',checkout/'.venv'])
(checkout/'.venv/Lib/site-packages/fixture_shared_dependencies.pth').write_text('\n'.join([str(checkout),str(checkout/'upstream'),str(root/'.venv/Lib/site-packages')])+'\n',encoding='utf-8')
(root/'tests/testing-installer-fixture.json').write_text(json.dumps({'isolated_target':str(checkout),'scope':'local clone and synthetic venv referencing existing installed dependencies; no downloads'},ensure_ascii=False),encoding='utf-8')
print(str(base))
