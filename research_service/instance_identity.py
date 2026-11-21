"""Non-secret local instance identity, distinct from code compatibility or auth."""
import hashlib
import json
import os
from pathlib import Path


def canonical_path(path):
    return os.path.normcase(str(Path(path).resolve()))


def effective_database(root):
    """Relative RESEARCH_DB is anchored to the checkout, independent of caller cwd."""
    root = Path(root).resolve()
    configured = os.environ.get('RESEARCH_DB')
    path = Path(configured) if configured is not None else root / 'state/research.sqlite3'
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def instance_identity(root, database):
    # No API keys, tokens, model settings or other environment values enter this hash.
    payload = {'version': 1, 'root': canonical_path(root), 'database': canonical_path(database)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
