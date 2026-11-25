"""Local metadata only; never installs packages or reads source credentials."""
import importlib.metadata
import json
from pathlib import Path
from .native_social_tools import PINS

def dependency_status():
    rows=[]
    for package, required in {**PINS, 'pypdf': '7.1.1'}.items():
        try:
            installed=importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            installed=None
        rows.append(dict(package=package, required=required, installed=installed,
                         state='ready' if installed==required else 'missing' if installed is None else 'version_mismatch'))
    return {'dependencies':rows,'network_checked':False,'automatic_install':False}

def upstream_snapshot(root):
    try:
        data=json.loads((Path(root)/'upstream.lock.json').read_text(encoding='utf-8'))
        return {'upstream_commit':data.get('patched_commit') or data['commit'],
                'upstream_base_commit':data.get('base_commit') or data['commit'],
                'upstream_revision_source':'reviewed_lock_not_live_git_probe'}
    except (OSError,ValueError,KeyError):
        return {'upstream_commit':None,'upstream_base_commit':None,'upstream_revision_source':'unavailable'}
