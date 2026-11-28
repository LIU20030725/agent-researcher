"""Revalidate an unchanged prepared environment for explicitly reviewed source edits.

Default execution is read-only. --apply backs up the receipt and updates its source
inventory after full installed-file verification. It does not install or rebuild.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

if not sys.flags.isolated:
    raise SystemExit('Run the prepared Python with -I to exclude user-site packages and PYTHONPATH.')
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dependency_provenance import environment, pins, sha, source_files, validate_upstream, verify_versions


def changed_sources(before, after):
    return [
        {'path': name, 'before': before.get(name), 'after': after.get(name)}
        for name in sorted(before.keys() | after.keys())
        if before.get(name) != after.get(name)
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', required=True)
    parser.add_argument('--allow-change', action='append', default=[])
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    receipt_path = Path(args.receipt).resolve(strict=True)
    if not receipt_path.is_relative_to(root):
        raise ValueError('Receipt must be inside the selected checkout.')
    receipt_hash = sha(receipt_path)
    previous_bytes = receipt_path.read_bytes()
    receipt = json.loads(previous_bytes.decode('utf-8-sig'))
    if receipt.get('schema_version') != 1 or Path(receipt.get('checkout', '')).resolve() != root:
        raise ValueError('Receipt checkout identity mismatch.')
    if Path(receipt.get('venv', '')).resolve() != Path(sys.prefix).resolve():
        raise ValueError('Run this script with the prepared environment recorded by the receipt.')
    if receipt_path.parent != Path(sys.prefix).resolve():
        raise ValueError('Receipt must belong to the active prepared environment.')

    current_sources = source_files(root)
    changes = changed_sources(receipt['source_files'], current_sources)
    protected = [item['path'] for item in changes if (
        item['path'].startswith(('requirements', 'upstream/', 'patches/'))
        or item['path'] in ('pyproject.toml', 'upstream.lock.json', 'scripts/dependency_provenance.py',
                            'scripts/rebuild_local.py', 'scripts/install_local.py')
    )]
    if protected:
        raise ValueError('Dependency, build or upstream changes require a rebuild: ' + ', '.join(protected))
    allowed = set(args.allow_change)
    actual = {item['path'] for item in changes}
    if args.apply and actual != allowed:
        raise ValueError('Reviewed --allow-change paths must exactly match the changed source inventory.')

    upstream = validate_upstream(root)
    if upstream != receipt.get('upstream_provenance'):
        raise ValueError('Upstream provenance differs from the existing receipt.')
    expected = pins(root)
    expected.update({'gpt-researcher': '0.17.0', 'codex-research-service': '0.1.0'})
    current_environment = environment()
    verify_versions(current_environment, expected)
    if current_environment != receipt.get('environment'):
        raise ValueError('Installed environment files or versions changed. Source refresh refused.')
    if current_sources != source_files(root) or receipt_hash != sha(receipt_path):
        raise ValueError('Source files or receipt changed during verification.')

    result = {
        'mode': 'apply' if args.apply else 'read_only', 'changes': changes,
        'environment_unchanged': True, 'dependencies_reinstalled': False, 'rebuilt': False,
        'previous_receipt_sha256': receipt_hash,
        'installed_tree_sha256': current_environment['installed_tree_sha256'],
    }
    if args.apply:
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup = receipt_path.with_name(receipt_path.stem + '.before-source-refresh-' + stamp + '-' + receipt_hash[:12] + '.json')
        with backup.open('xb') as handle:
            handle.write(previous_bytes)
        refresh = {
            'verified_at_utc': stamp, 'previous_receipt_sha256': receipt_hash,
            'backup': str(backup), 'changes': changes, 'environment_reverified': True,
            'dependencies_reinstalled': False, 'rebuilt': False,
            'project_commit': subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip(),
        }
        history = receipt.get('source_refresh_history', [])
        if not isinstance(history, list):
            raise ValueError('Invalid source refresh history.')
        receipt.update(kind='local-source-refresh-verified', source_files=current_sources,
                       source_refresh_history=history + [refresh])
        temporary = receipt_path.with_name(receipt_path.name + '.refresh-' + stamp + '.tmp')
        with temporary.open('x', encoding='utf-8', newline='\n') as handle:
            json.dump(receipt, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
        os.replace(temporary, receipt_path)
        result.update(receipt_sha256=sha(receipt_path), backup=str(backup))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
