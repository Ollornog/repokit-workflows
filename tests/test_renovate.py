#!/usr/bin/env python3
"""The shared Renovate pieces: the preset `renovate/base.json`, the pin `renovate.Dockerfile` and the reusable workflow
`.github/workflows/renovate.yml` (todo @b70d58). The preset is also validated by Renovate itself in the CI job
`renovate-pin` (network, the pinned image); here: what must hold without the network.

Run from the repository root: `python3 tests/test_renovate.py`.
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import test_workflows as tw  # noqa: E402

WORKFLOW = "renovate.yml"
# Repository options that belong into a shared base; managers, rules and groups are the repository's own business.
ALLOWED = {"$schema", "description", "dependencyDashboard", "prHourlyLimit", "labels", "minimumReleaseAge",
           "statusCheckNames", "automerge", "automergeType", "platformAutomerge"}
IMAGE = re.compile(r"renovate/renovate:[0-9][A-Za-z0-9._-]*@sha256:[0-9a-f]{64}")


def preset() -> dict:
    return json.loads((ROOT / "renovate" / "base.json").read_text(encoding="utf-8"))


class PresetTest(unittest.TestCase):
    def test_only_shared_settings(self):
        extra = set(preset()) - ALLOWED
        self.assertEqual(extra, set(), f"{sorted(extra)}: managers, rules and groups stay in the repository")

    def test_the_values_the_repositories_had_in_common(self):
        p = preset()
        self.assertEqual((p["dependencyDashboard"], p["prHourlyLimit"], p["labels"]), ({"enabled": False}, 0, ["dependencies"]))
        self.assertEqual((p["minimumReleaseAge"], p["statusCheckNames"]), ("3 days", {"minimumReleaseAge": None}))
        self.assertEqual((p["automerge"], p["automergeType"], p["platformAutomerge"]), (True, "pr", False))

    def test_it_explains_use_and_pinning(self):
        text = " ".join(preset()["description"])
        self.assertIn("extends", text)
        self.assertIn("Pin the tag", text)

    def test_no_environment_setting_hides_in_it(self):
        # Git author, platform commit, onboarding and the config requirement are no repository options: they belong to
        # the environment of the workflow (Renovate would ignore or reject them here).
        for key in ("gitAuthor", "platformCommit", "onboarding", "requireConfig", "repositories", "token"):
            self.assertNotIn(key, preset())


class PinTest(unittest.TestCase):
    def test_the_dockerfile_pins_tag_and_digest(self):
        lines = [z for z in (ROOT / "renovate.Dockerfile").read_text(encoding="utf-8").splitlines() if z.startswith("FROM ")]
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], rf"^FROM {IMAGE.pattern}$")

    def test_dependabot_watches_the_root_for_it(self):
        dep = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertRegex(dep, r'package-ecosystem: docker\n\s+directories: \["/"')


class WorkflowTest(unittest.TestCase):
    T = tw.text(WORKFLOW)
    JOB = tw.jobs(T)["renovate"]

    def test_only_workflow_call_no_concurrency_no_rights(self):
        on = self.T.split("\non:\n", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(re.findall(r"^  ([a-z_]+):", on, re.M), ["workflow_call"])
        self.assertNotRegex(self.T, r"(?m)^\s*concurrency:")
        self.assertIn("\npermissions: {}\n", self.T)
        self.assertRegex(self.JOB, r"(?m)^    permissions: \{\}$")

    def test_runner_and_app_come_from_the_caller(self):
        self.assertRegex(self.JOB, r"(?m)^    runs-on: \$\{\{ inputs\.runner \}\}$")
        self.assertEqual(tw.inputs_declared(self.T), ["runner", "app_client_id", "allowed_post_upgrade_commands"])
        for inp in tw.inputs_declared(self.T):
            self.assertRegex(self.T, rf"inputs\.{inp}\b")
        self.assertRegex(self.T, r"secrets:\n      AUTOMERGE_APP_KEY:\n        description: [^\n]+\n        required: true")
        self.assertIn("private-key: ${{ secrets.AUTOMERGE_APP_KEY }}", self.T)
        self.assertNotRegex(self.T, r"secrets:\s*inherit")

    def test_the_image_comes_from_the_pinned_commit_of_this_repository(self):
        self.assertIn("WORKFLOWS_REPO: ${{ job.workflow_repository }}", self.T)
        self.assertIn("WORKFLOWS_SHA: ${{ job.workflow_sha }}", self.T)
        self.assertIn('contents/renovate.Dockerfile?ref=$WORKFLOWS_SHA', self.T)
        self.assertIn("RENOVATE_IMAGE: ${{ steps.image.outputs.image }}", self.T)
        # the sed of the step accepts exactly the form of the pin and nothing else
        sed = re.search(r"sed -nE '(.+?)'\)\"", tw.run_blocks(self.JOB)[0]).group(1)
        self.assertIn("renovate\\/renovate:[0-9]", sed)
        self.assertIn("@sha256:[0-9a-f]{64}", sed)

    def test_no_expression_in_a_script_and_the_token_never_on_a_command_line(self):
        for block in tw.run_blocks(self.JOB):
            self.assertNotIn("${{", block)
        docker = tw.run_blocks(self.JOB)[1]
        self.assertIn("-e RENOVATE_TOKEN -e RENOVATE_REPOSITORIES", docker)
        self.assertNotRegex(docker, r"RENOVATE_TOKEN=")
        self.assertTrue(docker.rstrip().endswith('"$RENOVATE_IMAGE"'))
        for needle in ("RENOVATE_PLATFORM=github", "RENOVATE_ONBOARDING=false", "RENOVATE_REQUIRE_CONFIG=required",
                       "RENOVATE_PLATFORM_COMMIT=enabled", "RENOVATE_DOCKER_MAX_PAGES=10"):
            self.assertIn(needle, docker)

    def test_allowed_post_upgrade_commands_pass_by_name_after_a_json_check(self):
        run = tw.run_blocks(self.JOB)[1]
        self.assertIn("ALLOWED_COMMANDS: ${{ inputs.allowed_post_upgrade_commands }}", self.T)
        self.assertIn("jq -e 'type == \"array\" and all(type == \"string\")'", run)
        self.assertIn('export RENOVATE_ALLOWED_POST_UPGRADE_COMMANDS="$ALLOWED_COMMANDS"', run)
        # by name (the value never stands on the command line), and only when the input is set
        self.assertIn("extra=(-e RENOVATE_ALLOWED_POST_UPGRADE_COMMANDS)", run)
        self.assertIn('"${extra[@]}"', run)
        self.assertNotRegex(run, r"-e \"?'?RENOVATE_ALLOWED_POST_UPGRADE_COMMANDS=")
        self.assertRegex(self.T, r'allowed_post_upgrade_commands:\n        description: [^\n]+\n        type: string\n        default: ""')

    def test_the_app_token_has_the_rights_renovate_needs_and_no_more(self):
        rights = re.findall(r"permission-([a-z-]+): (read|write)", self.T)
        self.assertEqual(sorted(rights), [("checks", "read"), ("contents", "write"), ("issues", "write"),
                                          ("pull-requests", "write"), ("statuses", "read"), ("workflows", "write")])

    def test_ci_accepts_the_pin_with_renovates_own_validator(self):
        ci = tw.text("ci.yml").split("renovate-pin:", 1)[1]
        self.assertIn("renovate-config-validator --strict renovate/base.json", ci)
        self.assertIn("renovate.Dockerfile", ci)


if __name__ == "__main__":
    unittest.main()
