"""Build an auditable local-checkout reference, never an installed-cache update.

The bundled Python sources are an integrity snapshot; MCP intentionally runs the
selected checkout's prepared environment. No state, credentials or dependencies
are copied. Runtime readiness is separately checked by install_local.py.
"""
import argparse
import json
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
    app_html = root / 'frontend/mcp-app/dist/index.html'
    if not app_html.is_file() or app_html.is_symlink() or not app_html.resolve().is_relative_to(root):
        raise ValueError('Build the self-contained research MCP App before packaging')
    files['source/frontend/mcp-app/dist/index.html'] = app_html.read_bytes()
    setup = root / 'scripts/prepare-media-runtime.ps1'
    if not setup.is_file() or setup.is_symlink() or not setup.resolve().is_relative_to(root):
        raise ValueError('Missing/redirected MediaCrawler setup script')
    files['setup/prepare-media-runtime.ps1'] = setup.read_bytes()
    manifest=json.loads((root/'.codex-plugin/plugin.json').read_text(encoding='utf-8-sig'))
    for key in ('logo', 'logoDark', 'composerIcon', 'composerIconDark'):
        asset=manifest.get('interface', {}).get(key)
        if asset is None:
            continue
        if not isinstance(asset, str) or not asset.startswith('./assets/') or '\\' in asset:
            raise ValueError('Plugin artwork must be a local ./assets/ path')
        relative=Path(asset)
        if '..' in relative.parts:
            raise ValueError('Redirected plugin artwork')
        path=root/relative
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('Missing/redirected plugin artwork')
        files[relative.as_posix()]=path.read_bytes()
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
