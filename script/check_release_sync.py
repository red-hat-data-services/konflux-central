#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["ruamel.yaml", "jinja2", "cel-python", "requests"]
# ///
"""Check for unexpected component PR pipelines before sync.

Read-only checks reject component PR filenames missing from KC, filename
collisions, and changes to explicitly preserved component pipeline identities.
No generation, copying, or deletion is performed.
"""
import argparse
from pathlib import Path
import re
import sys

from prepare_release_sync import preserved_pr_policy, pr_identity


def check(source, target, tooling, policy, branch, repository):
    if not re.fullmatch(r"rhoai-\d+\.\d+(?:-ea\.\d+)?", branch):
        raise ValueError("invalid release branch")
    if (not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", repository)
            or repository in (".", "..")):
        raise ValueError("invalid repository")
    sys.path.insert(0, str(tooling.resolve()))
    from ruamel.yaml import YAML
    from lib.tekton import classify_pipeline
    from lib.tekton_config import load_config
    config = load_config(str(policy.resolve()))
    yaml = YAML(typ="safe")
    origin = source / "pipelineruns" / repository / ".tekton"
    destination = target / ".tekton"
    if not origin.is_dir() or origin.is_symlink() or destination.is_symlink():
        raise ValueError("missing or unsafe .tekton directory")
    exclusions = preserved_pr_policy(policy, yaml, branch, repository)
    for directory in (origin, destination):
        for file in sorted(directory.iterdir()) if directory.exists() else []:
            if file.suffix not in (".yaml", ".yml"):
                continue
            if file.is_symlink() or not file.is_file():
                raise ValueError(f"unsafe pipeline file: {file}")
            docs = list(yaml.load_all(file.read_text()))
            pipelines = [doc for doc in docs if isinstance(doc, dict) and doc.get("kind") == "PipelineRun"]
            if len(docs) > 1 and pipelines:
                raise ValueError(f"multi-document PipelineRun: {file}")
            if directory == origin and file.name in exclusions:
                raise ValueError(f"KC file conflicts with separately managed PR: {file.name}")
            if not pipelines:
                continue
            data = pipelines[0]
            if classify_pipeline(file.name, data, config) != "pull-request":
                continue
            if directory == destination:
                if file.name in exclusions:
                    identity = pr_identity(data)
                    if any(identity[key] != exclusions[file.name][key] for key in identity):
                        raise ValueError(f"preserved PR identity changed: {file.name}")
                elif not (origin / file.name).is_file():
                    raise ValueError(f"component PR is not tracked in KC; review migration: {file.name}")
                else:
                    expected = yaml.load((origin / file.name).read_text())
                    if (not isinstance(expected, dict) or expected.get("kind") != "PipelineRun"
                            or classify_pipeline(file.name, expected, config) != "pull-request"):
                        raise ValueError(f"component PR collides with KC non-PR: {file.name}")
    print("Component PR filename and preserved pipeline identity checks passed; no generation performed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "target", "tooling", "policy"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--repository", required=True)
    check(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
