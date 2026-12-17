"""Annotation-based sync tests; all repositories and files are local fixtures."""
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import sync_pipelineruns as module
from pipelinerun_sync_matrix import repositories


def pipeline(component='widget', kind='PipelineRun', application=None, owner=module.MANAGED_BY_VALUE):
    labels = ''
    if component is not None:
        labels += f'    appstudio.openshift.io/component: {component}\n'
    if application:
        labels += f'    appstudio.openshift.io/application: {application}\n'
    annotations = f'  annotations:\n    {module.MANAGED_BY_ANNOTATION}: {owner}\n' if owner is not None else ''
    return f'kind: {kind}\nmetadata:\n{annotations}  labels:\n{labels}'


@pytest.fixture
def tree(tmp_path):
    source, target = tmp_path / 'source', tmp_path / 'target'
    origin, dest = source / 'pipelineruns/widget/.tekton', target / '.tekton'
    origin.mkdir(parents=True)
    dest.mkdir(parents=True)
    policy = tmp_path / 'policy'
    policy.mkdir()
    (policy / 'sync-policy.yaml').write_text('prune_enabled_branches: [rhoai-3.7-ea.1]\n')
    return source, target, origin, dest, policy


def sync(tree):
    source, target, _, _, policy = tree
    module.sync(source, target, 'widget', 'rhoai-3.7-ea.1', policy)


def git(source, *args):
    return subprocess.run(['git', '-C', str(source), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(source):
    git(source, 'add', '.')
    git(source, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'fixture')
    return git(source, 'rev-parse', 'HEAD')


@pytest.mark.parametrize('name', ['old-push.yaml', 'old-pr.yml', 'arbitrary-name.yaml'])
@pytest.mark.parametrize('application', [None, 'old-application', 'rhoai-v3-7-ea-1'])
def test_deletion_uses_ownership_annotation(tree, name, application):
    _, _, _, dest, _ = tree
    (dest / name).write_text(pipeline(application=application))
    sync(tree)
    assert not (dest / name).exists()
    assert not list(dest.iterdir())  # No manifest or other tracking artifact.


def test_rename_deletion_and_manual_retry(tree):
    _, _, origin, dest, _ = tree
    (dest / 'old.yaml').write_text(pipeline())
    (origin / 'new.yaml').write_text(pipeline())
    sync(tree)
    assert not (dest / 'old.yaml').exists()
    assert (dest / 'new.yaml').read_bytes() == (origin / 'new.yaml').read_bytes()
    before = {p.name: p.read_bytes() for p in dest.iterdir()}
    sync(tree)
    assert before == {p.name: p.read_bytes() for p in dest.iterdir()}


def test_unannotated_and_non_pipelinerun_resources_preserved(tree):
    _, _, _, dest, _ = tree
    for name, content in {'unannotated.yaml': pipeline(owner=None), 'other-owner.yaml': pipeline(owner='another-org/another-repo'), 'task.yaml': pipeline(kind='Task'), 'config.yml': 'kind: ConfigMap\n', 'README.md': 'notes'}.items():
        (dest / name).write_text(content)
    before = {p.name: p.read_bytes() for p in dest.iterdir()}
    sync(tree)
    assert before == {p.name: p.read_bytes() for p in dest.iterdir()}


def test_entire_component_directory_removed(tree):
    _, _, origin, dest, _ = tree
    origin.rmdir()
    origin.parent.rmdir()
    (dest / 'last.yaml').write_text(pipeline())
    sync(tree)
    assert not (dest / 'last.yaml').exists()
    sync(tree)


@pytest.mark.parametrize('unsafe', ['symlink', 'multidoc', 'malformed', 'malformed-annotations'])
def test_unsafe_input_fails_before_deletion(tree, unsafe):
    _, _, _, dest, _ = tree
    (dest / 'a-old.yaml').write_text(pipeline())
    bad = dest / 'z-bad.yaml'
    if unsafe == 'symlink':
        bad.symlink_to(dest / 'outside')
    else:
        bad.write_text({'multidoc': pipeline() + '---\nkind: Task\n', 'malformed': 'x: [', 'malformed-annotations': 'kind: PipelineRun\nmetadata:\n  annotations: [invalid]\n'}[unsafe])
    with pytest.raises(Exception):
        sync(tree)
    assert (dest / 'a-old.yaml').exists()


def test_cross_repo_rename_and_deletion_matrix(tree):
    source, _, origin, _, _ = tree
    (origin / 'pr.yaml').write_text(pipeline())
    git(source, 'init')
    before = commit(source)
    new = source / 'pipelineruns/other/.tekton/new.yml'
    new.parent.mkdir(parents=True)
    (origin / 'pr.yaml').rename(new)
    commit(source)
    assert repositories(source, before) == ['other', 'widget']
    before = git(source, 'rev-parse', 'HEAD')
    new.unlink()
    commit(source)
    assert repositories(source, before) == ['other']


def test_manual_selection_after_directory_removal(tree):
    source, _, origin, _, _ = tree
    origin.rmdir()
    origin.parent.rmdir()
    assert repositories(source, repository='widget') == ['widget']


def test_no_changes_produces_empty_matrix(tree):
    source, _, origin, _, _ = tree
    (origin / 'pr.yaml').write_text(pipeline())
    git(source, 'init')
    before = commit(source)
    assert repositories(source, before) == []


def test_ownership_does_not_require_component_label(tree):
    _, _, _, dest, _ = tree
    (dest / 'old.yaml').write_text(pipeline(component=None))
    sync(tree)
    assert not (dest / 'old.yaml').exists()
