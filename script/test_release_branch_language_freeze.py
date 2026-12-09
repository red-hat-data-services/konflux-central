"""Release branches must not receive direct language package updates."""

import json
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FREEZE = "renovate/release-branch-language-freeze.json5"
FREEZE_PRESET = (
    "github>red-hat-data-services/konflux-central//renovate/"
    "release-branch-language-freeze.json5"
)
DISTRIBUTION = "renovate/release-branch-language-freeze-distribution.json"


class ReleaseBranchLanguageFreezeTests(unittest.TestCase):
    def test_freeze_blocks_language_managers_on_release_branches(self):
        config = json.loads((ROOT / FREEZE).read_text())
        self.assertEqual(len(config["packageRules"]), 1)
        rule = config["packageRules"][0]
        self.assertEqual(rule["matchBaseBranches"], ["/^rhoai-/"])
        self.assertFalse(rule["enabled"])
        self.assertEqual(rule["allowedVersions"], "!/.*/")
        for manager in ["gomod", "npm", "cargo", "pip-compile", "poetry", "maven"]:
            self.assertIn(manager, rule["matchManagers"])
        for manager in ["dockerfile", "rpm", "rpm-lockfile", "custom.regex", "tekton"]:
            self.assertNotIn(manager, rule["matchManagers"])
        # OSV rules are appended after this rule and force enabled=true.
        # The nested rule is reapplied later and has to win.
        nested = rule["packageRules"]
        self.assertEqual(len(nested), 1)
        self.assertEqual(nested[0]["matchManagers"], rule["matchManagers"])
        self.assertEqual(nested[0]["matchBaseBranches"], ["/^rhoai-/"])
        self.assertFalse(nested[0]["force"]["enabled"])
        self.assertEqual(nested[0]["force"]["allowedVersions"], "!/.*/")

    def test_presets_that_allow_language_managers_extend_the_freeze(self):
        for path in [
            "renovate/default-renovate.json5",
            "renovate/ogx-renovate.json5",
            "renovate/garak-renovate.json",
        ]:
            text = (ROOT / path).read_text()
            self.assertIn(FREEZE_PRESET, text, path)

    def test_repos_without_a_renovate_file_sync_the_freeze_only(self):
        groups = yaml.safe_load((ROOT / "config.yaml").read_text())
        mappings = {
            repository["name"]: group["renovate-config"]
            for group in groups
            for repository in group["sync-repositories"]
            if repository["name"]
            in {
                "red-hat-data-services/trustyai-service",
                "red-hat-data-services/vllm-cpu",
            }
        }
        self.assertEqual(
            mappings,
            {
                "red-hat-data-services/trustyai-service": DISTRIBUTION,
                "red-hat-data-services/vllm-cpu": DISTRIBUTION,
            },
        )
        distribution = json.loads((ROOT / DISTRIBUTION).read_text())
        self.assertEqual(distribution["extends"], [FREEZE_PRESET])
        self.assertNotIn("enabledManagers", distribution)


if __name__ == "__main__":
    unittest.main()
