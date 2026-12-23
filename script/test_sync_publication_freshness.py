"""Real-Git regression for delayed syncs; no GitHub jobs or remote writes.

Exercise the actual workflow source-ref choice, not a hardcoded freshness rule.
The per-component concurrency slot can admit jobs in either event order.
"""
from pathlib import Path
import subprocess
import sys

import pytest
from ruamel.yaml import YAML

sys.path.insert(0, str(Path(__file__).parent))
from pipelinerun_sync_matrix import repositories
from sync_pipelineruns import sync
from test_sync_pipelineruns import pipeline

ROOT = Path(__file__).resolve().parents[1]


def git(path, *args):
    return subprocess.run(
        ['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
         '-C', str(path), *args],
        check=True, capture_output=True, text=True,
    ).stdout.strip()


def commit(path):
    git(path, 'add', '.')
    git(path, 'commit', '-m', 'fixture')
    return git(path, 'rev-parse', 'HEAD')


def checkout_source(source, checkout, event_sha):
    """Resolve the workflow's checkout ref using the local fixture's context."""
    yaml = YAML(typ='safe')
    caller = yaml.load((ROOT / '.github/workflows/sync-pipelineruns.yml').read_text())
    # Follow the caller so these real-Git regressions exercise the shared jobs.
    called_workflow = caller['jobs']['sync']['uses'].split('@', 1)[0].split('/', 2)[2]
    workflow = yaml.load((ROOT / called_workflow).read_text())
    source_ref = next(step['with']['ref'] for step in workflow['jobs']['sync']['steps']
                      if step.get('with', {}).get('path') == 'source')
    ref = {'${{ github.sha }}': event_sha,
           '${{ github.ref_name }}': 'origin/main'}[source_ref]
    git(checkout.parent, 'clone', '--no-checkout', str(source), str(checkout))
    git(checkout, 'checkout', '--detach', ref)


@pytest.mark.parametrize('change', ['rename', 'delete-last', 'update'])
@pytest.mark.parametrize('newer_first', [False, True])
def test_delayed_jobs_converge_to_latest_source(tmp_path, change, newer_first):
    source = tmp_path / 'kc'
    source.mkdir()
    git(source, 'init', '--initial-branch=main')
    old = source / 'pipelineruns/widget/.tekton/old.yaml'
    old.parent.mkdir(parents=True)
    old.write_text(pipeline('initial'))
    # Keep the inventory root tracked even after the last component is removed.
    (source / 'pipelineruns/README.md.in').write_text('fixture\n')
    initial_sha = commit(source)
    old.write_text(pipeline('older-event'))
    older = commit(source)
    if change == 'rename':
        old.rename(old.with_name('new.yaml'))
    elif change == 'delete-last':
        old.unlink()
        old.parent.rmdir()
        old.parent.parent.rmdir()
    else:
        old.write_text(pipeline('newer-event'))
    newer = commit(source)

    policy = tmp_path / 'policy'
    policy.mkdir()
    (policy / 'sync-policy.yaml').write_text('prune_enabled_branches: [main]\n')
    remote = tmp_path / 'component.git'
    git(tmp_path, 'init', '--bare', '--initial-branch=main', str(remote))
    target = tmp_path / 'initial-target'
    git(tmp_path, 'clone', str(remote), str(target))
    initial_source = tmp_path / 'initial-source'
    git(tmp_path, 'clone', '--no-checkout', str(source), str(initial_source))
    git(initial_source, 'checkout', '--detach', initial_sha)
    sync(initial_source, target, 'widget', 'main', policy)
    commit(target)
    git(target, 'push', 'origin', 'main')

    order = [newer, older] if newer_first else [older, newer]
    for index, event in enumerate(order):
        checkout, target = tmp_path / f'source-{index}', tmp_path / f'target-{index}'
        checkout_source(source, checkout, event)
        # A delayed job checks out the component after the preceding job pushed.
        git(tmp_path, 'clone', str(remote), str(target))
        sync(checkout, target, 'widget', 'main', policy)
        if git(target, 'status', '--porcelain'):
            commit(target)
        git(target, 'push', 'origin', 'main')

    expected = [] if change == 'delete-last' else [
        '.tekton/new.yaml' if change == 'rename' else '.tekton/old.yaml']
    assert git(remote, 'ls-tree', '-r', '--name-only', 'main', '--', '.tekton/').splitlines() == expected
    if change == 'update':
        assert git(remote, 'show', 'main:.tekton/old.yaml') == pipeline('newer-event').strip()


def test_later_other_repo_event_keeps_earlier_matrix_work(tmp_path):
    source = tmp_path / 'kc'
    source.mkdir()
    git(source, 'init', '--initial-branch=main')
    for repository in ('widget', 'other'):
        path = source / f'pipelineruns/{repository}/.tekton/pr.yaml'
        path.parent.mkdir(parents=True)
        path.write_text(pipeline('initial'))
    initial = commit(source)
    (source / 'pipelineruns/widget/.tekton/pr.yaml').write_text(pipeline('widget-update'))
    older = commit(source)
    (source / 'pipelineruns/other/.tekton/pr.yaml').write_text(pipeline('other-update'))
    newer = commit(source)
    # Matrix setup retains the event snapshot even though publication is fresh.
    for event, before, expected in [(older, initial, ['widget']), (newer, older, ['other'])]:
        git(source, 'checkout', '--detach', event)
        assert repositories(source, before) == expected
