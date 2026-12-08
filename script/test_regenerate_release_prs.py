"""Tests for KC-local staging and fail-closed regeneration orchestration."""
import importlib.util
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent))
spec = importlib.util.spec_from_file_location(
    "regenerate_release_prs", Path(__file__).with_name("regenerate_release_prs.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / "kc"
    for name in ("alpha", "beta"):
        directory = root / "pipelineruns" / name / ".tekton"
        directory.mkdir(parents=True)
        (directory / "push.yaml").write_text("push\n")
    calls = []

    def prepare(source, target, tooling, policy, branch, repository, report):
        assert not target.exists()
        calls.append(repository)
        directory = target / ".tekton"
        directory.mkdir(parents=True)
        (directory / "push.yaml").write_text("push\n")
        (directory / "pr.yaml").write_text("derived\n")

    monkeypatch.setattr(module, "prepare", prepare)
    return root, calls


def run(root, **kwargs):
    return module.regenerate(root, Path("tooling"), Path("policy"), "rhoai-3.7", **kwargs)


def test_check_is_read_only(setup):
    root, calls = setup
    assert run(root) == 2
    assert calls == ["alpha", "beta"]
    assert not list(root.glob("pipelineruns/*/.tekton/pr.yaml"))


def test_fix_then_check_is_idempotent(setup):
    root, _ = setup
    assert run(root, fix=True) == 2
    assert run(root) == 0
    assert all(p.read_text() == "push\n" for p in root.glob("pipelineruns/*/.tekton/push.yaml"))


def test_repository_scope(setup):
    root, calls = setup
    assert run(root, repository="beta", fix=True) == 1
    assert calls == ["beta"]
    assert not (root / "pipelineruns/alpha/.tekton/pr.yaml").exists()


def test_failure_does_not_partially_apply(setup, monkeypatch):
    root, _ = setup
    prepare = module.prepare

    def fail(*args):
        if args[5] == "beta":
            raise ValueError("ambiguous parent")
        return prepare(*args)

    monkeypatch.setattr(module, "prepare", fail)
    with pytest.raises(ValueError, match="ambiguous"):
        run(root, fix=True)
    assert not list(root.glob("pipelineruns/*/.tekton/pr.yaml"))


@pytest.mark.parametrize("repository", ["..", "../alpha", "/tmp/alpha", "missing"])
def test_invalid_or_missing_repository(setup, repository):
    root, _ = setup
    with pytest.raises(ValueError):
        run(root, repository=repository, fix=True)


def test_symlink_component_rejected(setup):
    root, _ = setup
    (root / "pipelineruns/link").symlink_to(root / "pipelineruns/alpha")
    with pytest.raises(ValueError, match="unsafe component"):
        run(root, fix=True)


def test_retained_diagnostics(setup, tmp_path):
    root, _ = setup
    reports = tmp_path / "reports"
    assert run(root, report_dir=reports) == 2
    assert len(list(reports.glob("kc-release-prs-*/alpha/target/.tekton/pr.yaml"))) == 1
    assert not list(root.glob("pipelineruns/*/.tekton/pr.yaml"))
