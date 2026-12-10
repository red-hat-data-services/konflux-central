#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["ruamel.yaml"]
# ///
"""Reconcile explicitly KC-managed PipelineRuns against KC without persistent state."""
import argparse
from pathlib import Path
import re
import shutil

from ruamel.yaml import YAML

MANAGED_BY_ANNOTATION = 'rhoai.redhat.com/managed-by'
MANAGED_BY_VALUE = 'red-hat-data-services/konflux-central'


def pipeline_data(path, yaml):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'unsafe pipeline file: {path}')
    docs = list(yaml.load_all(path.read_text()))
    pipelines = [doc for doc in docs if isinstance(doc, dict) and doc.get('kind') == 'PipelineRun']
    if pipelines and len(docs) != 1:
        raise ValueError(f'multi-document PipelineRun: {path}')
    return pipelines[0] if pipelines else None


def managed(data):
    """Only an exact ownership annotation authorizes pruning."""
    if data is None:
        return False
    annotations = data.get('metadata', {}).get('annotations') or {}
    if not isinstance(annotations, dict):
        raise ValueError('invalid annotations')
    return annotations.get(MANAGED_BY_ANNOTATION) == MANAGED_BY_VALUE


def pruning_enabled(policy, yaml, branch):
    """Missing policy is copy-only; malformed policy never authorizes changes."""
    path = policy / 'sync-policy.yaml'
    if path.is_symlink():
        raise ValueError('unsafe pruning policy')
    if not path.exists():
        return False
    data = yaml.load(path.read_text())
    if not isinstance(data, dict) or set(data) != {'prune_enabled_branches'}:
        raise ValueError('invalid pruning policy')
    branches = data['prune_enabled_branches']
    if (not isinstance(branches, list)
            or any(not isinstance(item, str) or not re.fullmatch(r'main|rhoai-\d+\.\d+(?:-ea\.\d+)?', item) for item in branches)
            or len(branches) != len(set(branches))):
        raise ValueError('invalid pruning branch allowlist')
    return branch in branches


def inventory(source, target, repository, branch, policy):
    if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*', repository):
        raise ValueError('invalid repository')
    origin = source / 'pipelineruns' / repository / '.tekton'
    destination = target / '.tekton'
    for path in (source / 'pipelineruns', origin.parent, origin, destination):
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError(f'unsafe directory: {path}')
    if not (source / 'pipelineruns').is_dir():
        raise ValueError('missing KC pipelineruns directory')
    yaml = YAML(typ='safe')
    enabled = pruning_enabled(policy, yaml, branch)
    current, owned = set(), set()
    for directory in (origin, destination):
        for path in sorted(directory.iterdir()) if directory.exists() else []:
            if path.suffix not in ('.yaml', '.yml'):
                continue
            data = pipeline_data(path, yaml)
            if directory == origin:
                current.add(path.name)
            elif managed(data):
                owned.add(path.name)
    # Never follow a target symlink, including one colliding with a source file.
    for name in current:
        path = destination / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f'unsafe target: {path}')
    return origin, destination, current, (owned - current) if enabled else set()


def sync(source, target, repository, branch, policy):
    origin, destination, current, retired = inventory(source, target, repository, branch, policy)
    destination.mkdir(parents=True, exist_ok=True)
    for name in sorted(retired):
        print(f'Remove KC-managed PipelineRun: {name}')
        (destination / name).unlink()
    for name in sorted(current):
        print(f'Copy KC file: {name}')
        shutil.copyfile(origin / name, destination / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'target', 'policy'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--branch', required=True)
    sync(**vars(parser.parse_args()))


if __name__ == '__main__':
    main()
