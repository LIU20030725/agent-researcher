"""Build an auditable local-checkout reference, never an installed-cache update.

The bundled Python sources are an integrity snapshot; MCP intentionally runs the
selected checkout's prepared environment. No state, credentials or dependencies
are copied. Runtime readiness is separately checked by install_local.py.
"""
import argparse
from pathlib import Path


def source_snapshot(root):
    root=Path(root).resolve()
    names=[p for p in (root/'research_service').rglob('*.py') if '__pycache__' not in p.parts]
    names += [p for p in (root/'skills/research').rglob('*.md')]
    files={}
    for path in sorted(names):
        if not path.resolve().is_relative_to(root) or path.is_symlink():
            raise ValueError('Redirected package source')
        relative=path.relative_to(root).as_posix()
        target=relative if relative.startswith('skills/') else 'source/'+relative
        files[target]=path.read_bytes()
    if 'source/research_service/mcp_server.py' not in files and not any('mcp' in n for n in files):
        raise ValueError('Missing MCP source')
    return files


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,help='New review-only directory; never installed cache')
    parser.add_argument('--service-url',help='Explicit loopback service paired with --db; does not validate readiness')
    parser.add_argument('--db',help='Existing absolute database path')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    from dependency_provenance import validate_source_checkout, validate_upstream
    from install_local import prepare, service_binding
    validate_source_checkout(root)
    check={'checkout':str(root),'python':str(root/'.venv/Scripts/python.exe'),
           'readiness':'source-review-only; environment not validated; not installation-ready',
           'upstream_provenance':validate_upstream(root)}
    binding=service_binding(args.service_url,args.db)
    if binding: check['service_env']=binding
    prepare(check,Path(args.output))
    print(str(Path(args.output).resolve()))

if __name__=='__main__':main()
