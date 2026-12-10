"""Pruning is branch-opt-in even when downstream files carry KC ownership."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from sync_pipelineruns import inventory, sync
from test_sync_pipelineruns import pipeline


@pytest.fixture
def case(tmp_path):
    source, target, policy = [tmp_path / name for name in ('source', 'target', 'policy')]
    origin = source / 'pipelineruns/widget/.tekton'
    destination = target / '.tekton'
    for path in (origin, destination, policy):
        path.mkdir(parents=True)
    (origin / 'new.yaml').write_text(pipeline())
    (destination / 'old.yaml').write_text(pipeline())
    (policy / 'sync-policy.yaml').write_text('prune_enabled_branches: [main]\n')
    return source, target, policy, destination


@pytest.mark.parametrize('branch', ['rhoai-3.7-ea.1', 'rhoai-3.7', 'rhoai-3.6', 'rhoai-2.25'])
def test_other_releases_copy_without_pruning(case, branch):
    source, target, policy, destination = case
    assert inventory(source, target, 'widget', branch, policy)[3] == set()
    sync(source, target, 'widget', branch, policy)
    assert (destination / 'old.yaml').exists()
    assert (destination / 'new.yaml').exists()


def test_enabled_main_prunes_exactly_the_shared_plan(case):
    source, target, policy, destination = case
    assert inventory(source, target, 'widget', 'main', policy)[3] == {'old.yaml'}
    sync(source, target, 'widget', 'main', policy)
    assert not (destination / 'old.yaml').exists()
    assert (destination / 'new.yaml').exists()


@pytest.mark.parametrize('config', [None, 'prune_enabled_branches: []\n'])
def test_missing_or_empty_allowlist_is_copy_only(case, config):
    source, target, policy, destination = case
    path = policy / 'sync-policy.yaml'
    if config is None:
        path.unlink()
    else:
        path.write_text(config)
    sync(source, target, 'widget', 'main', policy)
    assert (destination / 'old.yaml').exists()
    assert (destination / 'new.yaml').exists()


@pytest.mark.parametrize('config', [
    '', '{}', 'prune_enabled_branches: main', 'prune_enabled_branches: null',
    'prune_enabled_branches: ["*"]', 'prune_enabled_branches: [main, main]',
    'prune_enabled_branches: [false]', 'prune_enabled_branches: [[main]]',
    'prune_enabled_branches: [main]\nunexpected: true', 'invalid: [',
])
def test_malformed_policy_fails_before_any_changes(case, config):
    source, target, policy, destination = case
    (policy / 'sync-policy.yaml').write_text(config)
    before = {p.name: p.read_bytes() for p in destination.iterdir()}
    with pytest.raises(Exception):
        sync(source, target, 'widget', 'main', policy)
    assert {p.name: p.read_bytes() for p in destination.iterdir()} == before


def test_policy_symlink_rejected(case):
    source, target, policy, destination = case
    path = policy / 'sync-policy.yaml'
    path.rename(policy / 'other.yaml')
    path.symlink_to(policy / 'other.yaml')
    with pytest.raises(ValueError, match='unsafe pruning policy'):
        sync(source, target, 'widget', 'main', policy)
    assert (destination / 'old.yaml').exists()
