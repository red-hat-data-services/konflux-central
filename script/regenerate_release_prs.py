#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["ruamel.yaml", "jinja2", "cel-python", "requests"]
# ///
"""Check (default) or regenerate checked-in release PRs using main's policy.

No component checkout, network access, commits, or publication. All components
must pass preparation before --fix copies any changes into the KC checkout.
"""
import argparse
from contextlib import nullcontext
import difflib
from pathlib import Path
import re
import tempfile

from prepare_release_sync import prepare


def regenerate(path, tooling, policy, branch, repository=None, fix=False, report_dir=None):
    path = path.resolve()
    if not re.fullmatch(r"rhoai-\d+\.\d+(?:-ea\.\d+)?", branch):
        raise ValueError("invalid release branch")
    if repository and (not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", repository)
                       or repository in (".", "..")):
        raise ValueError("invalid repository")
    inventory = path / "pipelineruns"
    if not inventory.is_dir() or inventory.is_symlink():
        raise ValueError("missing or unsafe pipelineruns inventory")
    repositories = [inventory / repository] if repository else sorted(
        item for item in inventory.iterdir() if item.is_dir())
    if not repositories:
        raise ValueError("empty repository inventory")
    changes = []
    if report_dir is not None:
        report_dir.mkdir(parents=True, exist_ok=True)
    context = (nullcontext(tempfile.mkdtemp(prefix="kc-release-prs-", dir=report_dir))
               if report_dir is not None else tempfile.TemporaryDirectory(prefix="kc-release-prs-"))
    with context as temporary:
        if report_dir is not None:
            print(f"Retained diagnostics: {temporary}")
        root = Path(temporary)
        for component in repositories:
            if component.is_symlink() or not component.is_dir():
                raise ValueError(f"missing or unsafe component: {component}")
            if not (component / ".tekton").exists():
                if repository:
                    raise ValueError(f"missing .tekton directory: {component}")
                continue
            # Empty target intentionally prevents live component state from
            # overriding the checked-in filenames, comments, or build settings.
            target = root / component.name / "target"
            prepare(path, target, tooling, policy, branch, component.name,
                    root / component.name / "report")
            for expected in sorted((target / ".tekton").iterdir()):
                destination = component / ".tekton" / expected.name
                before = destination.read_bytes() if destination.exists() else b""
                after = expected.read_bytes()
                if before != after:
                    changes.append((destination, after))
                    print("".join(difflib.unified_diff(
                        before.decode().splitlines(keepends=True),
                        after.decode().splitlines(keepends=True),
                        fromfile=str(destination.relative_to(path)),
                        tofile=str(destination.relative_to(path)))), end="")
        if fix:
            for destination, content in changes:
                destination.write_bytes(content)
    print(f"{len(changes)} file(s) {'updated' if fix else 'require regeneration'}")
    return len(changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, required=True)
    parser.add_argument("--tooling", type=Path, required=True)
    parser.add_argument("--policy", type=Path,
                        default=Path(__file__).resolve().parents[1] / "tekton-templates/release-pr")
    parser.add_argument("--branch", required=True)
    parser.add_argument("--repository")
    parser.add_argument("--report-dir", type=Path,
                        help="Retain isolated staging and validation reports locally")
    parser.add_argument("--fix", action="store_true")
    args = parser.parse_args()
    changed = regenerate(**vars(args))
    if changed and not args.fix:
        parser.exit(1, "Release PR pipelines are stale; rerun with --fix and include the diff.\n")


if __name__ == "__main__":
    main()
