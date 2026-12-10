#!/usr/bin/env python3
"""Select sync repositories, retaining both sides of renames and deletions."""
import argparse
import json
from pathlib import Path
import subprocess


def repositories(source, before=None, repository='all'):
    root = source / 'pipelineruns'
    if repository != 'all':
        return [repository]
    if not before or before == '0' * 40:
        return sorted(p.name for p in root.iterdir() if p.is_dir())
    paths = subprocess.run(['git', '-C', str(source), 'diff', '--no-renames', '--name-only', '-z', before, 'HEAD', '--', 'pipelineruns/'], check=True, capture_output=True).stdout.decode().split('\0')
    changed = {p.split('/')[1] for p in paths if len(p.split('/')) == 4 and p.split('/')[2] == '.tekton' and p.endswith(('.yaml', '.yml'))}
    if 'pipelineruns/README.md.in' in paths:
        changed |= {p.name for p in root.iterdir() if p.is_dir()}
    return sorted(changed)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--before')
    parser.add_argument('--repository', default='all')
    args = parser.parse_args()
    print(json.dumps([{'repo': f'red-hat-data-services/{repo}'} for repo in repositories(args.source, args.before, args.repository)]))
