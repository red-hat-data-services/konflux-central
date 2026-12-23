#!/usr/bin/env python3

import argparse
import re
import sys

import yaml


# Matches "github>owner/repo//<path>" preset refs that point back at this
# repository. Extraction is regex-based (not json.loads) so JSON5 configs
# with comments parse the same as plain JSON.
LOCAL_PRESET_REF = re.compile(r"konflux-central//([\w./-]+)")


def local_preset_closure(config_path):
    """Return config_path plus every local preset it transitively extends.

    Walks the extends chain: the file itself, then every
    konflux-central//<path> reference found in it, recursively. Missing
    files contribute nothing; unreadable files are skipped.
    """
    closure = set()
    queue = [config_path]
    while queue:
        current = queue.pop()
        if current in closure:
            continue
        closure.add(current)
        try:
            with open(current) as f:
                content = f.read()
        except OSError:
            continue
        for match in LOCAL_PRESET_REF.finditer(content):
            ref = match.group(1)
            if ref not in closure:
                queue.append(ref)
    return closure


def main():
    parser = argparse.ArgumentParser(
        description="Given a list of changed files, output which repos are affected."
    )
    parser.add_argument(
        "--config-file",
        default="config.yaml",
        help="Path to the Renovate sync config.yaml (default: config.yaml)",
    )
    parser.add_argument(
        "changed_files",
        nargs="*",
        help="Changed file paths (also reads from stdin if no args given)",
    )
    args = parser.parse_args()

    if args.changed_files:
        changed = set(args.changed_files)
    else:
        changed = set(line.strip() for line in sys.stdin if line.strip())

    if not changed:
        # No changed files means every repo is affected (deliberate: an
        # empty diff dry-runs everything rather than nothing).
        print("all")
        return

    # If config.yaml itself changed, all repos are affected
    if args.config_file in changed or "config.yaml" in changed:
        print("all")
        return

    with open(args.config_file) as f:
        config = yaml.safe_load(f)

    affected = set()

    for group in config:
        dist_config = group["renovate-config"]
        repos_in_group = {repo["name"].split("/")[-1] for repo in group["sync-repositories"]}

        # A repo is affected if the distribution config or any local preset
        # in its extends closure changed.
        if changed & local_preset_closure(dist_config):
            affected.update(repos_in_group)

    # Check if konflux-central's own config or its local presets changed
    if changed & local_preset_closure(".github/renovate.json"):
        affected.add("konflux-central")

    if not affected:
        print("none")
    else:
        for repo in sorted(affected):
            print(repo)


if __name__ == "__main__":
    main()
