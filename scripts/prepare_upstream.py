"""Prepare the pinned GPT Researcher source from the public base and checked-in patch."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from dependency_provenance import PIN, UPSTREAM_REPOSITORY, upstream_patch, validate_upstream


def prepare_upstream(root):
    root = Path(root).resolve()
    patch = upstream_patch(root)
    target = root / 'upstream'
    if target.exists() or target.is_symlink():
        return validate_upstream(root)

    identity = {
        'GIT_AUTHOR_NAME': 'Agent Researcher',
        'GIT_AUTHOR_EMAIL': 'agent-researcher@example.invalid',
        'GIT_AUTHOR_DATE': '2000-01-01T00:00:00Z',
        'GIT_COMMITTER_NAME': 'Agent Researcher',
        'GIT_COMMITTER_EMAIL': 'agent-researcher@example.invalid',
        'GIT_COMMITTER_DATE': '2000-01-01T00:00:00Z',
    }
    with tempfile.TemporaryDirectory(prefix='.prepare-upstream-', dir=root) as stage:
        checkout = Path(stage) / 'upstream'
        checkout.mkdir()

        def git(*args, **kwargs):
            return subprocess.check_output(
                ['git', '--no-replace-objects', '-C', str(checkout), *args], **kwargs
            ).decode('utf-8').strip()

        git('init', '--object-format=sha1', '--quiet')
        git('remote', 'add', 'origin', UPSTREAM_REPOSITORY)
        git('fetch', '--no-tags', '--depth=1', 'origin', PIN)
        git('checkout', '--detach', PIN)
        git('apply', '--cached', '--whitespace=nowarn', '-', input=patch)
        tree = git('write-tree')
        commit = git(
            '-c', 'commit.gpgSign=false', '-c', 'i18n.commitEncoding=utf-8',
            'commit-tree', tree, '-p', PIN, '-m', 'Apply locked Agent Researcher patch',
            env={**os.environ, **identity},
        )
        git('checkout', '--detach', '--force', commit)
        provenance = validate_upstream(root, checkout=checkout)
        if target.exists() or target.is_symlink():
            raise FileExistsError('Upstream checkout appeared during preparation')
        checkout.rename(target)
        return provenance


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkout', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        provenance = prepare_upstream(args.checkout)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print('Could not prepare upstream: ' + str(error), file=sys.stderr)
        return 1
    print('Verified upstream commit ' + provenance['patched_commit'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
