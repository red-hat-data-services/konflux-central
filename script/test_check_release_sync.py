"""Read-only sync migration guard tests (no remote component access)."""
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
    monkeypatch.setattr(module, "preserved_pr_policy", lambda *args: {})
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


def test_untracked_pr_blocks_duplicate_trigger(setup):
    _, target, _ = setup
    (target / ".tekton/legacy.yaml").write_text("kind: PipelineRun\ntype: pull-request\n")
    with pytest.raises(ValueError, match="not tracked in KC"):
        run(setup)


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


def test_preserved_identity_is_checked(setup, monkeypatch):
    _, target, _ = setup
    (target / ".tekton/owned.yaml").write_text("kind: PipelineRun\ntype: pull-request\n")
    monkeypatch.setattr(module, "preserved_pr_policy", lambda *args: {"owned.yaml": {"component": "expected"}})
    monkeypatch.setattr(module, "pr_identity", lambda data: {"component": "changed"})
    with pytest.raises(ValueError, match="identity changed"):
        run(setup)
