"""Prepare exact git-byte snapshot for independent 046/047/048; no network."""
import hashlib,io,json,subprocess,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'tests/clarification-046-snapshot';COMMIT='43095f1';PIN='ddd4db36208d9c8e49f3b2436efda97baecb5433'
OUT.mkdir(exist_ok=True)
def archive(args,target):
    raw=subprocess.check_output(['git',*args],cwd=ROOT)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for entry in z.infolist():
            dest=(target/entry.filename).resolve()
            if not dest.is_relative_to(target.resolve()):raise ValueError('Archive outside snapshot')
        z.extractall(target)
archive(['archive','--format=zip',COMMIT,'research_service'],OUT)
(OUT/'upstream').mkdir(exist_ok=True)
archive(['-C','upstream','archive','--format=zip',PIN,'frontend'],OUT/'upstream')
hashes={p.relative_to(OUT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((OUT/'research_service').rglob('*')) if p.is_file() and '__pycache__' not in p.parts}
author=json.loads((ROOT/'reports/coding-022.json').read_text(encoding='utf-8-sig'))['source_hashes']
mismatch={k:dict(snapshot=v,author_worktree=author[k]['worktree_sha256']) for k,v in hashes.items() if k in author and v!=author[k]['worktree_sha256']}
normalized=[k for k in hashes if (ROOT/k).exists() and (OUT/k).read_bytes().replace(b'\r\n',b'\n')!=(ROOT/k).read_bytes().replace(b'\r\n',b'\n')]
data=dict(commit=COMMIT,handoff='73ab58e',upstream=PIN,hashes=hashes,author_worktree_mismatch=mismatch,normalized_worktree_mismatches=normalized,hash_note='Git archive bytes authoritative; Windows CRLF worktree hashes differ where noted. No author test outcomes imported.')
(OUT/'snapshot.json').write_text(json.dumps(data,indent=2),encoding='utf-8');print(json.dumps(dict(snapshot=str(OUT),files=len(hashes),normalized_worktree_mismatches=normalized)))
