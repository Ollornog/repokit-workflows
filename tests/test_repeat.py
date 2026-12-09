"""The nightly repeat run: the gate and the compare step in real bash (repeat-gate.yml, repeat-compare.yml)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

WF = Path(__file__).resolve().parent.parent / ".github" / "workflows"
CALLER_REF = "o/r/.github/workflows/nightly-repeat.yml@refs/heads/main"


def script(name: str) -> str:
    """The `run: |` script of the one job that is not the load note, dedented."""
    text = (WF / name).read_text(encoding="utf-8")
    found = [s for s in re.findall(r"        run: \|\n((?:          .*\n|\n)+)", text) if "load-at-failure" not in s]
    assert len(found) == 1, name
    return "".join(z[10:] + "\n" for z in found[0].rstrip("\n").split("\n"))


def read(path: str) -> str:
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class GateTest(unittest.TestCase):
    LAST = '{"workflow_runs": [{"head_sha": "aaa111"}]}'

    def gate(self, event: str, sha: str, answer: str, rc: int = 0, ref: str = CALLER_REF) -> tuple[int, str, str, str]:
        """Run the gate script with a stand-in `curl` (an answer of the runs API, or an error)."""
        with tempfile.TemporaryDirectory() as t:
            bin_ = os.path.join(t, "bin")
            os.makedirs(bin_)
            with open(os.path.join(t, "answer.json"), "w", encoding="utf-8") as fh:
                fh.write(answer)
            with open(os.path.join(bin_, "curl"), "w", encoding="utf-8") as fh:
                fh.write(f'#!/bin/bash\necho "$@" >> "{t}/curl.log"\n[ {rc} -eq 0 ] || exit {rc}\ncat "{t}/answer.json"\n')
            os.chmod(os.path.join(bin_, "curl"), 0o755)
            output = os.path.join(t, "output")
            run = subprocess.run(["bash", "-c", script("repeat-gate.yml")], capture_output=True, text=True,
                                 env={"PATH": f"{bin_}:/usr/bin:/bin", "LC_ALL": "C", "GH_TOKEN": "t0ken",
                                      "EVENT_NAME": event, "REPO": "o/r", "BRANCH": "main", "SHA": sha,
                                      "WORKFLOW_REF": ref, "GITHUB_OUTPUT": output})
            return run.returncode, read(output), run.stdout + run.stderr, read(os.path.join(t, "curl.log"))

    def test_nothing_new_skips(self):
        rc, out, log_out, log = self.gate("schedule", "aaa111", self.LAST)
        self.assertEqual((rc, out), (0, "run=false\n"), log_out)
        self.assertIn("Nothing new", log_out)
        # What it asks: the successful runs of the CALLER's workflow on the default branch, newest first, one.
        self.assertIn("actions/workflows/nightly-repeat.yml/runs?branch=main&status=success&per_page=1", log)

    def test_new_commit_runs(self):
        rc, out, log_out, _ = self.gate("schedule", "bbb222", self.LAST)
        self.assertEqual((rc, out), (0, "run=true\n"), log_out)

    def test_without_green_run_runs(self):
        for answer in ('{"workflow_runs": []}', '{"total_count": 0}'):
            rc, out, log_out, _ = self.gate("schedule", "aaa111", answer)
            self.assertEqual((rc, out), (0, "run=true\n"), (answer, log_out))

    def test_by_hand_always_runs(self):
        for event in ("workflow_dispatch", "push"):
            rc, out, log_out, log = self.gate(event, "aaa111", self.LAST)
            self.assertEqual((rc, out), (0, "run=true\n"), log_out)
            self.assertEqual(log, "", "by hand it does not even ask")

    def test_api_error_is_red_not_skip(self):
        rc, out, _log_out, _ = self.gate("schedule", "aaa111", "", rc=22)
        self.assertNotEqual(rc, 0)
        self.assertNotIn("run=false", out, "a broken query must never look like 'nothing new'")

    def test_unreadable_caller_file_is_red(self):
        for ref in ("", "o/r/.github/workflows/@refs/heads/main", "o/r/.github/workflows/a b.yml@x"):
            rc, out, _log_out, log = self.gate("schedule", "aaa111", self.LAST, ref=ref)
            self.assertNotEqual(rc, 0, ref)
            self.assertEqual((out, log), ("", ""), ref)


class CompareTest(unittest.TestCase):
    def compare(self, run1: str, run2: str, gate: str = "success", gate_run: str = "true") -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as t:
            summary = os.path.join(t, "summary.md")
            run = subprocess.run(["bash", "-c", script("repeat-compare.yml")], capture_output=True, text=True,
                                 env={"PATH": "/usr/bin:/bin", "RUN_1": run1, "RUN_2": run2, "GATE": gate,
                                      "GATE_RUN": gate_run, "GITHUB_STEP_SUMMARY": summary})
            return run.returncode, run.stdout, read(summary)

    def test_gate_says_nothing_new(self):
        rc, out, summary = self.compare("skipped", "skipped", gate_run="false")
        self.assertEqual(rc, 0, out)
        self.assertIn("Nothing new", out)
        self.assertIn("Nothing new", summary)

    def test_gate_failed_itself_is_red(self):
        for gate in ("failure", "cancelled", "skipped", ""):
            rc, out, _ = self.compare("skipped", "skipped", gate=gate, gate_run="")
            self.assertEqual(rc, 1, (gate, out))
            self.assertIn("did not finish", out)

    def test_nothing_new_counts_only_from_the_gate(self):
        # the gate says "run", but the passes were skipped: that is not green.
        rc, _out, _ = self.compare("skipped", "skipped", gate_run="true")
        self.assertEqual(rc, 1)

    def test_both_green(self):
        rc, out, _ = self.compare("success", "success")
        self.assertEqual(rc, 0, out)

    def test_flaky_is_red(self):
        for a, b in (("success", "failure"), ("failure", "success")):
            rc, out, summary = self.compare(a, b)
            self.assertEqual(rc, 1, (a, b, out))
            self.assertIn("::error title=nightly-repeat::FLAKY", out)
            self.assertIn("FLAKY", summary)

    def test_both_red(self):
        rc, out, _ = self.compare("failure", "failure")
        self.assertEqual(rc, 1)
        self.assertIn("Both runs red", out)

    def test_without_second_run_not_green(self):
        # a skipped or cancelled run next to a green one counts as "one green, one not": red, never green.
        for a, b in (("success", "skipped"), ("success", "cancelled"), ("cancelled", "success")):
            rc, _out, _ = self.compare(a, b)
            self.assertEqual(rc, 1, (a, b))
        for a, b in (("cancelled", "cancelled"), ("skipped", "failure"), ("", "")):
            rc, out, _ = self.compare(a, b)
            self.assertEqual(rc, 1, (a, b))
            self.assertIn("did not finish", out)

    def test_scripts_are_shellcheck_clean(self):
        # The CI runs shellcheck through actionlint as well; here it also runs where actionlint does not.
        if shutil.which("shellcheck") is None:
            self.fail("shellcheck not installed")
        for name in ("repeat-gate.yml", "repeat-compare.yml"):
            run = subprocess.run(["shellcheck", "-"], input="#!/usr/bin/env bash\n" + script(name),
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout)


if __name__ == "__main__":
    unittest.main()
