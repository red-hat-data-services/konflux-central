#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["ruamel.yaml", "jinja2", "cel-python", "requests"]
# ///
"""Check component PR filename collisions before sync.

Downstream-only PR pipelines are allowed without an ownership allowlist. Reject
collisions with KC non-PR files and unsafe inputs. No generation, adoption,
copying, or deletion is performed.
"""
import argparse
from pathlib import Path
import re
import sys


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
    for directory in (source / "pipelineruns", origin.parent, origin, destination):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError("missing or unsafe .tekton directory")
    if not (source / "pipelineruns").is_dir():
        raise ValueError("missing KC pipelineruns directory")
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
            if not pipelines:
                continue
            data = pipelines[0]
            if classify_pipeline(file.name, data, config) != "pull-request":
                continue
            if directory == destination and (origin / file.name).is_file():
                expected = yaml.load((origin / file.name).read_text())
                if (not isinstance(expected, dict) or expected.get("kind") != "PipelineRun"
                        or classify_pipeline(file.name, expected, config) != "pull-request"):
                    raise ValueError(f"component PR collides with KC non-PR: {file.name}")
    print("Component PR collision checks passed; downstream-only PRs allowed and unchanged.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "target", "tooling", "policy"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--repository", required=True)
    check(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
