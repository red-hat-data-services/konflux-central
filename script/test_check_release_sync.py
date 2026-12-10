"""Read-only sync collision and unmanaged-pipeline policy tests."""
import importlib.util
from pathlib import Path
import sys
import types

import pytest

sys.path.insert(0, str(Path(__file__).parent))
spec = importlib.util.spec_from_file_location("check_release_sync", Path(__file__).with_name("check_release_sync.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    tekton = types.ModuleType("lib.tekton")
    tekton.classify_pipeline = lambda name, data, config: data.get("type")
    config = types.ModuleType("lib.tekton_config")
    config.load_config = lambda path: object()
    monkeypatch.setitem(sys.modules, "lib.tekton", tekton)
    monkeypatch.setitem(sys.modules, "lib.tekton_config", config)
    source = tmp_path / "source"
    origin = source / "pipelineruns/widget/.tekton"
    target = tmp_path / "target"
    origin.mkdir(parents=True)
    (target / ".tekton").mkdir(parents=True)
    return source, target, origin


def run(setup):
    source, target, _ = setup
    module.check(source, target, Path("tooling"), Path("policy"), "rhoai-3.7", "widget")


def test_tracked_pr_allows_copy_without_mutation(setup):
    _, target, origin = setup
    content = "kind: PipelineRun\ntype: pull-request\n"
    (origin / "pr.yaml").write_text(content)
    live = target / ".tekton/pr.yaml"
    live.write_text(content + "# component copy\n")
    before = live.read_bytes()
    run(setup)
    assert live.read_bytes() == before


@pytest.mark.parametrize("owner", [None, "another-system", "red-hat-data-services/konflux-central"])
def test_downstream_only_pr_is_allowed_and_never_adopted_or_deleted(setup, owner):
    _, target, origin = setup
    annotation = ("metadata:\n  annotations:\n    rhoai.redhat.com/managed-by: " + owner + "\n") if owner else ""
    path = target / ".tekton/legacy.yaml"
    path.write_text("kind: PipelineRun\ntype: pull-request\n" + annotation)
    before = path.read_bytes()
    run(setup)
    assert path.read_bytes() == before
    assert not list(origin.iterdir())


def test_collision_with_non_pr_blocks_sync(setup):
    _, target, origin = setup
    (origin / "pr.yaml").write_text("kind: PipelineRun\ntype: push\n")
    (target / ".tekton/pr.yaml").write_text("kind: PipelineRun\ntype: pull-request\n")
    with pytest.raises(ValueError, match="collides"):
        run(setup)


def test_unrelated_resources_are_allowed(setup):
    _, target, _ = setup
    (target / ".tekton/resources.yaml").write_text("kind: ConfigMap\n---\nkind: Secret\n")
    run(setup)


def test_symlink_rejected(setup):
    _, target, _ = setup
    (target / ".tekton/unsafe.yaml").symlink_to("/nonexistent")
    with pytest.raises(ValueError, match="unsafe pipeline"):
        run(setup)


def test_unmanaged_identity_can_change_without_an_allowlist(setup):
    _, target, _ = setup
    path = target / ".tekton/legacy.yaml"
    for component in ["original", "changed"]:
        content = ("kind: PipelineRun\ntype: pull-request\nmetadata:\n  labels:\n"
                   f"    appstudio.openshift.io/component: {component}\n")
        path.write_text(content)
        run(setup)
        assert path.read_text() == content


def test_non_pipeline_filename_collision_still_blocks_sync(setup):
    _, target, origin = setup
    (origin / "pr.yaml").write_text("kind: ConfigMap\n")
    (target / ".tekton/pr.yaml").write_text("kind: PipelineRun\ntype: pull-request\n")
    with pytest.raises(ValueError, match="collides"):
        run(setup)


def test_multi_document_pipeline_is_rejected(setup):
    _, target, _ = setup
    (target / ".tekton/legacy.yaml").write_text("kind: PipelineRun\ntype: pull-request\n---\nkind: ConfigMap\n")
    with pytest.raises(ValueError, match="multi-document"):
        run(setup)


def test_duplicate_yaml_keys_are_rejected(setup):
    from ruamel.yaml.constructor import DuplicateKeyError
    _, target, _ = setup
    (target / ".tekton/legacy.yaml").write_text("kind: PipelineRun\nkind: ConfigMap\n")
    with pytest.raises(DuplicateKeyError):
        run(setup)


def test_removed_source_directory_allows_read_only_guard(setup):
    _, target, origin = setup
    origin.rmdir()
    origin.parent.rmdir()
    path = target / ".tekton/old.yaml"
    content = "kind: PipelineRun\ntype: pull-request\n"
    path.write_text(content)
    run(setup)
    assert path.read_text() == content


def test_source_repository_symlink_is_rejected(setup, tmp_path):
    _, _, origin = setup
    repository = origin.parent
    origin.rmdir()
    repository.rmdir()
    outside = tmp_path / "outside"
    (outside / ".tekton").mkdir(parents=True)
    repository.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="unsafe"):
        run(setup)
