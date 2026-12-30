"""Local contract tests for the snapshot resolver and image handoff."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

HERE = Path(__file__).resolve().parent
REPOSITORY = "quay.io/rhoai/odh-observability-rhel9"
REVISION = "a" * 40
DIGEST = "sha256:" + "b" * 64
IMAGE = f"{REPOSITORY}@{DIGEST}"


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run = yaml.safe_load((HERE / "pr-testing-pipeline.yaml").read_text())
        cls.tasks = {task["name"]: task for task in run["spec"]["pipelineSpec"]["tasks"]}

    @staticmethod
    def component(image=IMAGE, revision=REVISION):
        return {
            "name": "odh-observability-test",
            "containerImage": image,
            "source": {"git": {"revision": revision}},
        }

    def resolve(self, components, revision=REVISION):
        script = self.tasks["resolve-candidate"]["taskSpec"]["steps"][0]["script"]
        with tempfile.TemporaryDirectory() as directory:
            result = Path(directory) / "image"
            process = subprocess.run(
                ["bash", "-c", script],
                env={
                    **os.environ,
                    "SNAPSHOT": json.dumps({"components": components}),
                    "COMPONENT_NAME": "odh-observability-test",
                    "SOURCE_REVISION": revision,
                    "IMAGE_RESULT": str(result),
                },
                capture_output=True,
                text=True,
                check=False,
            )
            return process, result.read_text() if result.exists() else None

    def test_canonical_digest_selected_from_snapshot(self):
        other = {**self.component(), "name": "another-component"}
        for reference in (IMAGE, f"{REPOSITORY}:on-pr-1@{DIGEST}"):
            with self.subTest(reference=reference):
                process, result = self.resolve([other, self.component(reference)])
                self.assertEqual(process.returncode, 0, process.stderr)
                self.assertEqual(result, IMAGE)

    def test_rejects_fallbacks_and_wrong_builds(self):
        cases = {
            "missing": [],
            "duplicate": [self.component(), self.component()],
            "stale snapshot": [self.component(revision="c" * 40)],
            "missing image": [self.component(None)],
            "upstream digest": [self.component(f"quay.io/opendatahub/odh-observability@{DIGEST}")],
            "downstream tag": [self.component(f"{REPOSITORY}:latest")],
            "invalid digest": [self.component(f"{REPOSITORY}@sha256:short")],
            "newline": [self.component(IMAGE + "\n")],
        }
        for name, components in cases.items():
            with self.subTest(name=name):
                process, result = self.resolve(components)
                self.assertNotEqual(process.returncode, 0)
                self.assertIsNone(result)
        process, result = self.resolve([self.component()], revision="")
        self.assertNotEqual(process.returncode, 0)
        self.assertIsNone(result)

    def test_deployment_and_gate_share_the_same_result(self):
        deploy = self.tasks["deploy-and-test"]
        params = {item["name"]: item["value"] for item in deploy["params"]}
        self.assertEqual(params["candidate"], "$(tasks.resolve-candidate.results.image)")
        steps = {step["name"]: step for step in deploy["taskSpec"]["steps"]}
        install = steps["deploy-candidate"]
        gate = steps["monitoring-e2e"]
        for step, name in ((install, "CANDIDATE_IMAGE"), (gate, "E2E_TEST_DOWNSTREAM_IMAGE")):
            env = {item["name"]: item["value"] for item in step["env"]}
            self.assertEqual(env[name], "$(params.candidate)")
            self.assertNotIn("onError", step)
        self.assertIn("make e2e-test-monitoring-downstream", gate["script"])


if __name__ == "__main__":
    unittest.main()
