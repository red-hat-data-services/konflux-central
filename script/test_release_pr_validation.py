"""Exercise the release policy through the real, non-fixing validate-tekton CLI."""
import copy
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

POLICY = Path(__file__).resolve().parents[1] / "tekton-templates/release-pr"


@pytest.fixture
def inventory(tmp_path, request):
    branch = getattr(request, "param", "rhoai-3.7")
    expression = (f'event == "push" && target_branch == "{branch}" '
                  '&& konflux_cluster == "stone-prod-p02" '
                  '&& ("src/**".pathChanged() || ".tekton/widget-push.yaml".pathChanged())')
    parent = {"apiVersion": "tekton.dev/v1", "kind": "PipelineRun", "metadata": {
        "name": "widget-on-push", "labels": {"appstudio.openshift.io/component": "widget"},
        "annotations": {"pipelinesascode.tekton.dev/on-cel-expression": expression,
                        "build.appstudio.openshift.io/repo": "https://example.com/widget?rev={{revision}}"}},
        "spec": {"params": [{"name": "output-image", "value": "quay.io/example/widget:latest"}],
                 "timeouts": {"pipeline": "2h"}}}
    child = {"apiVersion": "tekton.dev/v1", "kind": "PipelineRun", "metadata": {
        "name": "widget-on-pull-request-{{pull_request_number}}",
        "labels": {"appstudio.openshift.io/component": "widget"},
        "annotations": {
            "build.appstudio.openshift.io/repo": "https://example.com/widget?rev={{revision}}",
            "build.appstudio.redhat.com/commit_sha": "{{revision}}",
            "build.appstudio.redhat.com/target_branch": "{{target_branch}}",
            "build.appstudio.redhat.com/pull_request_number": "{{pull_request_number}}",
            "pipelinesascode.tekton.dev/max-keep-runs": "3",
            "pipelinesascode.tekton.dev/cancel-in-progress": "true",
            "pipelinesascode.tekton.dev/on-comment": "^/build-konflux",
            "pipelinesascode.tekton.dev/on-cel-expression": expression.replace('"push"', '"pull_request"').replace('widget-push.yaml', 'widget-pull-request.yaml').replace(' && ', '\n&& ')}},
        "spec": {"params": [{"name": name, "value": value} for name, value in [
            ("git-url", "{{source_url}}"), ("revision", "{{revision}}"),
            ("output-image", "quay.io/example/widget:on-pr-{{pull_request_number}}"),
            ("image-expires-after", "30d"), ("enable-slack-failure-notification", "false")]],
            "pipelineRef": {"params": [{"name": "revision", "value": branch}]},
            "workspaces": [{"name": "git-auth", "secret": {"secretName": "{{ git_auth_secret }}"}}]}}
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    directory = tmp_path / "pipelineruns/widget/.tekton"
    directory.mkdir(parents=True)
    (directory / "widget-push.yaml").write_text(yaml.safe_dump(parent))
    (directory / "widget-pull-request.yaml").write_text(yaml.safe_dump(child))
    return tmp_path, branch, directory, child


def validate(inventory, child=None):
    root, branch, directory, _ = inventory
    if child is not None:
        (directory / "widget-pull-request.yaml").write_text(yaml.safe_dump(child, sort_keys=False))
    tooling = os.environ.get("VALIDATE_TEKTON_TOOLING")
    if not tooling:
        pytest.skip("Set VALIDATE_TEKTON_TOOLING to run the shared validator CLI")
    before = {p: p.read_bytes() for p in directory.iterdir()}
    result = subprocess.run([sys.executable, str(Path(tooling) / "scripts/validate-tekton"),
        "--path", str(root), "--config-dir", str(POLICY), "--branch", branch,
        "--no-checkout", "--json"], capture_output=True, text=True)
    assert {p: p.read_bytes() for p in directory.iterdir()} == before
    return result


@pytest.mark.parametrize("inventory", ["rhoai-3.7", "rhoai-3.7-ea.1"], indirect=True)
def test_valid_original_passes_without_rewriting(inventory):
    result = validate(inventory)
    assert result.returncode == 0, result.stdout + result.stderr


def test_pr_specific_build_settings_and_ordering_are_allowed(inventory):
    child = copy.deepcopy(inventory[3])
    child["spec"]["timeouts"] = {"pipeline": "4h", "tasks": "2h"}
    child["spec"]["taskRunSpecs"] = [{"pipelineTaskName": "build", "computeResources": {"requests": {"memory": "2Gi"}}}]
    child["spec"]["params"].append({"name": "build-args", "value": ["PR_ONLY=true"]})
    child["spec"]["params"].reverse()
    result = validate(inventory, child)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("field,value", [("output-image", "quay.io/wrong/widget:latest"),
    ("image-expires-after", "90d"), ("additional-tags", ["release"])])
def test_invalid_template_parameter_fails_without_repair(inventory, field, value):
    child = copy.deepcopy(inventory[3])
    child["spec"]["params"] = [p for p in child["spec"]["params"] if p["name"] != field]
    child["spec"]["params"].append({"name": field, "value": value})
    result = validate(inventory, child)
    assert result.returncode != 0
    assert field in result.stdout + result.stderr


def test_wrong_event_fails_without_repair(inventory):
    child = copy.deepcopy(inventory[3])
    key = "pipelinesascode.tekton.dev/on-cel-expression"
    child["metadata"]["annotations"][key] = child["metadata"]["annotations"][key].replace('"pull_request"', '"push"')
    result = validate(inventory, child)
    assert result.returncode != 0


def test_missing_parent_fails(inventory):
    (inventory[2] / "widget-push.yaml").unlink()
    result = validate(inventory)
    assert result.returncode != 0
    assert "no matching push" in result.stdout + result.stderr


def test_validation_does_not_create_missing_children(inventory):
    (inventory[2] / "widget-pull-request.yaml").unlink()
    result = validate(inventory)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (inventory[2] / "widget-pull-request.yaml").exists()
