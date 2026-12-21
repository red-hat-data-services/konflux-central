"""Tests for affected-repository detection across the full preset chain."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("detect-affected-renovate-repos.py")


class DetectAffectedTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.addCleanup(self.directory.cleanup)

        self.renovate_dir = self.root / "renovate"
        self.renovate_dir.mkdir()

        # Multi-level chain: default <- mid-preset <- component <- dist
        # (models any preset chain, not just the one-level convention).
        self._write_config(
            "default-renovate.json5",
            {"extends": ["config:recommended"]},
            json5=True,
        )
        self._write_config(
            "mid-preset-renovate.json5",
            {"extends": ["github>red-hat-data-services/konflux-central//renovate/default-renovate.json5"]},
            json5=True,
        )
        self._write_config(
            "data-science-pipelines-renovate.json5",
            {"extends": ["github>red-hat-data-services/konflux-central//renovate/mid-preset-renovate.json5"]},
            json5=True,
        )
        self._write_config(
            "model-registry-renovate.json5",
            {"extends": ["github>red-hat-data-services/konflux-central//renovate/default-renovate.json5"]},
            json5=True,
        )
        self._write_config(
            "data-science-pipelines-renovate-distribution.json",
            {"extends": ["github>red-hat-data-services/konflux-central//renovate/data-science-pipelines-renovate.json5"]},
        )
        self._write_config(
            "model-registry-renovate-distribution.json",
            {"extends": ["github>red-hat-data-services/konflux-central//renovate/model-registry-renovate.json5"]},
        )

        self.config_file = self.root / "config.yaml"
        self.config_file.write_text(
            "- renovate-config: renovate/data-science-pipelines-renovate-distribution.json\n"
            "  sync-repositories:\n"
            "  - name: red-hat-data-services/data-science-pipelines\n"
            "- renovate-config: renovate/model-registry-renovate-distribution.json\n"
            "  sync-repositories:\n"
            "  - name: red-hat-data-services/model-registry\n"
        )

    def _write_config(self, name, content, json5=False):
        path = self.renovate_dir / name
        if json5:
            path.write_text("// comment\n" + json.dumps(content, indent=2) + "\n")
        else:
            path.write_text(json.dumps(content, indent=2) + "\n")
        return path

    def detect(self, *changed_files):
        # Run from the temp root: the script resolves konflux-central's own
        # `.github/renovate.json` relative to the working directory.
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--config-file", "config.yaml", *changed_files],
            capture_output=True,
            text=True,
            check=True,
            cwd=self.root,
        )
        return result.stdout.strip().splitlines()

    def test_distribution_change_affects_its_repos(self):
        self.assertEqual(
            self.detect("renovate/data-science-pipelines-renovate-distribution.json"),
            ["data-science-pipelines"],
        )

    def test_component_change_affects_its_repos(self):
        self.assertEqual(
            self.detect("renovate/data-science-pipelines-renovate.json5"),
            ["data-science-pipelines"],
        )

    def test_shared_base_change_affects_all_extending_repos(self):
        self.assertEqual(
            self.detect("renovate/mid-preset-renovate.json5"),
            ["data-science-pipelines"],
        )

    def test_default_preset_change_affects_all_repos(self):
        self.assertEqual(
            sorted(self.detect("renovate/default-renovate.json5")),
            ["data-science-pipelines", "model-registry"],
        )

    def test_unrelated_change_affects_nothing(self):
        self.assertEqual(self.detect("docs/some-file.md"), ["none"])

    def test_config_yaml_change_affects_all(self):
        self.assertEqual(self.detect("config.yaml"), ["all"])

    def test_konflux_central_own_config_tracks_local_presets(self):
        own = self.root / ".github" / "renovate.json"
        own.parent.mkdir()
        own.write_text(
            json.dumps(
                {
                    "extends": [
                        "github>red-hat-data-services/konflux-central//renovate/pipelines-renovate.json5"
                    ]
                }
            )
        )
        self._write_config(
            "pipelines-renovate.json5",
            {"extends": ["github>red-hat-data-services/konflux-central//renovate/default-renovate.json5"]},
            json5=True,
        )
        self.assertEqual(
            self.detect("renovate/default-renovate.json5"),
            ["data-science-pipelines", "konflux-central", "model-registry"],
        )

    def test_empty_diff_affects_all(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--config-file", "config.yaml"],
            input="",
            capture_output=True,
            text=True,
            check=True,
            cwd=self.root,
        )
        self.assertEqual(result.stdout.strip().splitlines(), ["all"])

    def test_preset_cycle_terminates_and_detects(self):
        # base extends shared, shared extends base — the closure must not loop.
        self._write_config(
            "mid-preset-renovate.json5",
            {
                "extends": [
                    "github>red-hat-data-services/konflux-central//renovate/shared-cycle-renovate.json5"
                ]
            },
            json5=True,
        )
        self._write_config(
            "shared-cycle-renovate.json5",
            {
                "extends": [
                    "github>red-hat-data-services/konflux-central//renovate/mid-preset-renovate.json5"
                ]
            },
            json5=True,
        )
        self.assertEqual(
            self.detect("renovate/mid-preset-renovate.json5"),
            ["data-science-pipelines"],
        )

    def test_missing_preset_file_is_tolerated(self):
        self._write_config(
            "mid-preset-renovate.json5",
            {
                "extends": [
                    "github>red-hat-data-services/konflux-central//renovate/does-not-exist.json5"
                ]
            },
            json5=True,
        )
        self.assertEqual(
            self.detect("renovate/does-not-exist.json5"),
            ["data-science-pipelines"],
        )


if __name__ == "__main__":
    unittest.main()
