#!/usr/bin/env python3
"""Behaviour of the plain-bash helpers of .github/workflows/auto-merge.yml.

The helper block between the `# >>> helpers` and `# <<< helpers` marks of the `check` step is cut out of the workflow
file and every function runs in real bash with `set -euo pipefail`, exactly as in the step. No API is involved.
Every case has a green and a red side: a guard that was never red is no guard.

Run from the repository root: `python3 tests/test_helpers.py`.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _wf  # noqa: E402
from _wf import APP, ENGLISH, GERMAN, HUB_PATCH, DISTROLESS_IMAGE, DISTROLESS_PATCH, NOREPLY  # noqa: E402


class HelperCase(unittest.TestCase):
    """Base: the helper block of the workflow under test and a way to call a function of it."""

    @classmethod
    def setUpClass(cls):
        cls.text = _wf.text()
        cls.helpers = _wf.helpers(cls.text)

    def bash(self, call: str, stdin: str = "", env: dict | None = None, args: tuple = (),
             cwd: str | None = None) -> subprocess.CompletedProcess:
        return _wf.bash_helpers(self.helpers, call, stdin, env, args, cwd)


class HelperBlockTest(HelperCase):
    def test_block_is_found_and_defines_the_functions(self):
        for name in ("valid_inputs", "red_action", "orphaned", "dependabot_gave_up", "stacked_below", "stacked_verdict",
                     "pr_kind", "touches_image", "only_files", "only_pin_lines", "repin_id", "repin_file", "inventory_pins", "pin_tags", "tag_kind",
                     "semver_break", "pin_source", "added_lines", "changelog_break", "attachment_source",
                     "attachment_expected", "attachments_ok", "docs_path", "only_docs", "is_translation", "language_free",
                     "is_german", "merge_way", "without_date", "wait_left", "first_sighting", "bumps_workflows_repo",
                     "workflows_update_types", "workflows_pin_step", "pin_job", "job_verdict", "young_catchup", "workflow_file", "new_pins", "copies_plan",
                     "companion_ok", "pinned_by_shared"):
            r = self.bash(f"type -t {name}")
            self.assertEqual((r.returncode, r.stdout.strip()), (0, "function"), name)

    def test_block_needs_no_api(self):
        # Plain bash without API: no gh call outside a function body of the helper block would run at definition time,
        # and the whole block loads with a `gh` that always fails.
        with tempfile.TemporaryDirectory(prefix="nogh-") as d:
            gh = os.path.join(d, "gh")
            with open(gh, "w", encoding="utf-8") as fh:
                fh.write("#!/bin/sh\nexit 99\n")
            os.chmod(gh, 0o755)
            r = self.bash("true", env={"PATH": d + os.pathsep + os.environ["PATH"]})
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))


class ValidInputsTest(HelperCase):
    """`valid_inputs`: the wrapper's inputs are lists of names; a wrong value is a wrong wrapper, not a reason to guess."""

    def check(self, **env) -> subprocess.CompletedProcess:
        base = {"REQUIRED_WORKFLOWS": "ci.yml", "DOCS_PR": None, "DOCS_LANGUAGE": None, "APP_PR": None}
        base.update(env)
        with tempfile.TemporaryDirectory(prefix="vi-") as cwd:      # empty directory: a glob stays a glob
            return self.bash("valid_inputs", env=base, cwd=cwd)

    def test_good_values(self):
        for env in ({}, {"REQUIRED_WORKFLOWS": "ci.yml release.yaml"}, {"REQUIRED_WORKFLOWS": "a-b_c.1.yml"},
                    {"DOCS_PR": ""}, {"DOCS_PR": "off"}, {"DOCS_LANGUAGE": ""}, {"DOCS_LANGUAGE": "de"},
                    {"APP_PR": ""}, {"APP_PR": "release"}, {"APP_PR": "pin"},
                    {"REQUIRED_WORKFLOWS": "ci.yml", "DOCS_PR": "off", "DOCS_LANGUAGE": "de", "APP_PR": "pin"}):
            with self.subTest(**env):
                r = self.check(**env)
                self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_bad_required_workflows(self):
        for value in ("ci", "ci.yml; rm", "ci.yml $(id).yml", "../x.yml", "dir/ci.yml", "ci.yml.bak", "*.yml", "CI.YAMLX",
                      "ci.yml\tx", ".yml", "ci.yml `id`.yml"):
            with self.subTest(value=value):
                r = self.check(REQUIRED_WORKFLOWS=value)
                self.assertEqual(r.returncode, 1, (value, r.stdout))
                self.assertIn("required_workflows: ", r.stdout)

    def test_post_merge_workflows(self):
        for value in ("", "ci.yml", "ci.yml pages.yaml"):
            r = self.check(POST_MERGE_WORKFLOWS=value)
            self.assertEqual((r.returncode, r.stdout), (0, ""), (value, r.stderr))
        for value in ("release.yml; rm", "../x.yml", "x", "a.yml $(id).yml", "*.yml"):
            r = self.check(POST_MERGE_WORKFLOWS=value)
            self.assertEqual(r.returncode, 1, value)
            self.assertIn("post_merge_workflows: ", r.stdout)

    def test_empty_required_workflows(self):
        for value in ("", "   "):
            r = self.check(REQUIRED_WORKFLOWS=value)
            self.assertEqual((r.returncode, r.stdout.strip()), (1, "required_workflows is empty"), repr(value))

    def test_bad_optional_inputs(self):
        for env, text in (({"DOCS_PR": "on"}, "docs_pr: only off"), ({"DOCS_PR": "OFF"}, "docs_pr: only off"),
                          ({"DOCS_PR": "off "}, "docs_pr: only off"), ({"DOCS_LANGUAGE": "DE"}, "docs_language: only de"),
                          ({"DOCS_LANGUAGE": "en"}, "docs_language: only de"),
                          ({"DOCS_LANGUAGE": "de "}, "docs_language: only de"),
                          ({"APP_PR": "all"}, "app_pr: only release or pin"),
                          ({"APP_PR": "Release"}, "app_pr: only release or pin"),
                          ({"APP_PR": "release pin"}, "app_pr: only release or pin")):
            with self.subTest(**env):
                r = self.check(**env)
                self.assertEqual((r.returncode, r.stdout.strip()), (1, text))


    def test_action_pin_jobs(self):
        """`action_pin_jobs`: <owner/repo>=<workflow>:<job>, the workflow one of the required ones, every action once."""
        for value in ("", "Ollornog/TinySesam=ci.yml:abbild", "o/a=ci.yml:x o/b=release.yml:y-1",
                      "o.x/a_b=ci.yml:job.2"):
            with self.subTest(value=value):
                r = self.check(REQUIRED_WORKFLOWS="ci.yml release.yml", ACTION_PIN_JOBS=value)
                self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        for value, text in (("o/a=ci.yml", "action_pin_jobs: o/a=ci.yml"),
                            ("o/a=ci.yml:", "action_pin_jobs: o/a=ci.yml:"),
                            ("o/a:ci.yml=x", "action_pin_jobs: o/a:ci.yml=x"),
                            ("a=ci.yml:x", "action_pin_jobs: a=ci.yml:x"),
                            ("o/a=ci:x", "action_pin_jobs: o/a=ci:x"),
                            ("o/a=ci.yml:*", "action_pin_jobs: o/a=ci.yml:*"),
                            ("o/a=ci.yml:x;id", "action_pin_jobs: o/a=ci.yml:x;id"),
                            ("o/a=../ci.yml:x", "action_pin_jobs: o/a=../ci.yml:x"),
                            ("o/a=lint.yml:x", "action_pin_jobs: lint.yml is no required workflow"),
                            ("o/a=ci.yml:x o/a=release.yml:y", "action_pin_jobs: o/a twice")):
            with self.subTest(value=value):
                r = self.check(REQUIRED_WORKFLOWS="ci.yml release.yml", ACTION_PIN_JOBS=value)
                self.assertEqual((r.returncode, r.stdout.strip()), (1, text))


class PinJobTest(HelperCase):
    """`pin_job` finds the entry of exactly one action; `job_verdict` passes only a job that ran and is green."""

    def test_pin_job(self):
        entries = ("o/a=ci.yml:abbild", "o/ab=release.yml:other")
        def pj(name: str) -> str:
            r = self.bash('pin_job "$@"', args=(name, *entries))
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.strip()
        self.assertEqual(pj("o/a"), "ci.yml abbild")
        self.assertEqual(pj("o/ab"), "release.yml other")
        for name in ("o/x", "o", "o/a/sub", "O/a", "", "o/a=ci.yml:abbild"):
            self.assertEqual(pj(name), "", name)
        self.assertEqual(self.bash('pin_job "$@"', args=("o/a",)).stdout, "", "no entries")

    def test_job_verdict(self):
        def verdict(lines: str, job: str = "abbild") -> tuple[int, str]:
            r = self.bash('job_verdict "$1"', lines, args=(job,))
            return r.returncode, r.stdout.strip()
        self.assertEqual(verdict("success lint\nsuccess abbild\n"), (0, ""))
        self.assertEqual(verdict("success build (a b)\n", "build (a b)"), (0, ""), "a name with blanks")
        self.assertEqual(verdict("skipped abbild\nsuccess lint\n"), (1, "job abbild: skipped"))
        self.assertEqual(verdict("failure abbild\n"), (1, "job abbild: failure"))
        self.assertEqual(verdict("null abbild\n"), (1, "job abbild: null"))
        self.assertEqual(verdict("success abbild\nskipped abbild\n"), (1, "job abbild: skipped"), "every line counts")
        self.assertEqual(verdict("success lint\nsuccess abbild-linien\n"), (1, "job abbild did not run"))
        self.assertEqual(verdict(""), (1, "job abbild did not run"))


class PinnedBySharedTest(HelperCase):
    """`pinned_by_shared`: $1 = action, $2 = the shared auto-merge.yml as it runs, stdin = the patches of the PR."""

    A = "actions/create-github-app-token"
    NEW = "a" * 40
    OLD = "b" * 40
    SHARED = (f"jobs:\n  act:\n    steps:\n      - name: token\n        uses: {A}@{NEW}  # v3.5.0\n"
              f"      - uses: actions/checkout@{OLD}  # v6\n")

    def patch(self, *added: str) -> str:
        return "".join(f"@@ -1,2 +1,2 @@\n-        uses: {self.A}@{self.OLD}  # v3.4.0\n+{a}\n" for a in added)

    def pinned(self, stdin: str, shared: str = SHARED, action: str = A) -> bool:
        r = self.bash('pinned_by_shared "$1" "$2"', stdin, args=(action, shared))
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return r.returncode == 0

    def test_the_same_commit_in_every_file_is_verified(self):
        self.assertTrue(self.pinned(self.patch(f"        uses: {self.A}@{self.NEW}  # v3.5.0")))
        self.assertTrue(self.pinned(self.patch(f"        uses: {self.A}@{self.NEW}  # v3.5.0",
                                               f"      - uses: {self.A}@{self.NEW}")))

    def test_another_commit_is_not(self):
        self.assertFalse(self.pinned(self.patch(f"        uses: {self.A}@{'c' * 40}  # v3.5.0")))
        # One file at the shared commit, another one elsewhere: held.
        self.assertFalse(self.pinned(self.patch(f"        uses: {self.A}@{self.NEW}  # v3.5.0",
                                                f"        uses: {self.A}@{'c' * 40}  # v3.5.0")))

    def test_a_tag_or_a_short_sha_is_not(self):
        self.assertFalse(self.pinned(self.patch(f"        uses: {self.A}@v3.5.0")))
        self.assertFalse(self.pinned(self.patch(f"        uses: {self.A}@{self.NEW[:12]}")))

    def test_no_added_line_of_the_action_is_not(self):
        self.assertFalse(self.pinned(""))
        self.assertFalse(self.pinned(self.patch(f"        uses: actions/checkout@{self.OLD}  # v6")))

    def test_the_shared_file_must_pin_the_same_action(self):
        # Another action at that commit, a comment, a mention in a script, a longer name: none of them is a run.
        for shared in (f"      - uses: actions/checkout@{self.NEW}\n",
                       f"      # uses: {self.A}@{self.NEW}\n",
                       f"        run: echo uses: {self.A}@{self.NEW}\n",
                       f"        uses: {self.A}-fork@{self.NEW}\n"):
            with self.subTest(shared):
                self.assertFalse(self.pinned(self.patch(f"        uses: {self.A}@{self.NEW}"), shared=shared))

    def test_a_dot_in_the_name_is_no_wildcard(self):
        shared = f"      - uses: o/a.b@{self.NEW}\n"
        self.assertTrue(self.pinned(f"+      - uses: o/a.b@{self.NEW}\n", shared=shared, action="o/a.b"))
        self.assertFalse(self.pinned(f"+      - uses: o/axb@{self.NEW}\n", shared=f"      - uses: o/axb@{self.NEW}\n",
                                     action="o/a.b"))


class BumpsWorkflowsRepoTest(HelperCase):
    """`bumps_workflows_repo`: stdin = dependency names, $1 = the repository of the shared workflows."""

    REPO = "Ollornog/repokit-workflows"

    def bumps(self, names: str, repo: str = REPO) -> bool:
        r = self.bash('bumps_workflows_repo "$1"', names, args=(repo,))
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return r.returncode == 0

    def test_exact_name(self):
        self.assertTrue(self.bumps(self.REPO + "\n"))

    def test_name_with_a_path_below_the_repository(self):
        self.assertTrue(self.bumps(self.REPO + "/.github/workflows/auto-merge.yml\n"))
        self.assertTrue(self.bumps(self.REPO + "/x\n"))

    def test_one_matching_line_among_others(self):
        self.assertTrue(self.bumps("actions/checkout\n" + self.REPO + "/.github/workflows/auto-merge.yml\nrequests\n"))
        # The step feeds the names with a here-string, so the last line always ends in a newline.
        self.assertTrue(self.bumps("requests\n" + self.REPO + "\n"))

    def test_prefix_needs_the_slash(self):
        self.assertFalse(self.bumps(self.REPO + "-other\n"))
        self.assertFalse(self.bumps(self.REPO + "x/y\n"))
        self.assertFalse(self.bumps("x" + self.REPO + "\n"))

    def test_foreign_name(self):
        self.assertFalse(self.bumps("actions/checkout\n"))
        self.assertFalse(self.bumps("Ollornog/other-repo/.github/workflows/auto-merge.yml\n"))
        self.assertFalse(self.bumps("repokit-workflows\n"))

    def test_nothing_to_compare(self):
        self.assertFalse(self.bumps(""))
        self.assertFalse(self.bumps("\n\n"))

    def test_empty_repository_never_matches(self):
        # Without WORKFLOWS_REPO nothing may count as "the shared workflows" -- not even an empty or a slash name.
        for names in ("", "\n", "/\n", "/x\n", self.REPO + "\n", "actions/checkout\n"):
            with self.subTest(names=names):
                self.assertFalse(self.bumps(names, repo=""))


class WorkflowsUpdateTypesTest(HelperCase):
    """`workflows_update_types`: stdin = the commit messages, $1 = the repository of the shared workflows. One line per
    entry of that repository: its update type, or `unknown`."""

    REPO = "Ollornog/repokit-workflows"

    def types(self, messages: str, repo: str = REPO) -> list[str]:
        r = self.bash('workflows_update_types "$1"', messages, args=(repo,))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    @staticmethod
    def entry(name: str, update_type: str | None = "version-update:semver-minor") -> str:
        out = f"- dependency-name: {name}\n  dependency-version: 1.5.0\n  dependency-type: direct:production\n"
        if update_type is not None:
            out += f"  update-type: {update_type}\n"
        return out + "  dependency-group: repokit-workflows\n"

    def message(self, *entries: str) -> str:
        return "ci: bump\n\nUpdates x\n\n---\nupdated-dependencies:\n" + "".join(entries) + "...\n\nSigned-off-by: x\n"

    def test_one_type_per_entry_of_the_repository(self):
        msg = self.message(self.entry(self.REPO + "/.github/workflows/auto-merge.yml"),
                           self.entry("actions/checkout", "version-update:semver-major"),
                           self.entry(self.REPO + "/.github/workflows/repeat-gate.yml", "version-update:semver-patch"))
        self.assertEqual(self.types(msg), ["version-update:semver-minor", "version-update:semver-patch"])

    def test_an_entry_without_type_is_unknown(self):
        self.assertEqual(self.types(self.message(self.entry(self.REPO, None))), ["unknown"])
        # The last entry of a message without the closing `...` counts as well.
        self.assertEqual(self.types("---\nupdated-dependencies:\n- dependency-name: " + self.REPO + "\n"), ["unknown"])
        # A type of the next entry or of another message is not borrowed.
        msg = self.message(self.entry(self.REPO, None), self.entry("actions/checkout")) + "\n" + self.message(
            self.entry("requests", "version-update:semver-patch"))
        self.assertEqual(self.types(msg), ["unknown"])

    def test_name_without_case_and_only_below_the_repository(self):
        self.assertEqual(self.types(self.message(self.entry("ollornog/REPOKIT-workflows/x.yml"))),
                         ["version-update:semver-minor"])
        for name in (self.REPO + "-other/x.yml", "x" + self.REPO, "repokit-workflows"):
            with self.subTest(name=name):
                self.assertEqual(self.types(self.message(self.entry(name))), [])

    def test_nothing_without_repository_or_entries(self):
        self.assertEqual(self.types(self.message(self.entry(self.REPO)), repo=""), [])
        self.assertEqual(self.types("Bump x\n\nno metadata\n"), [])
        self.assertEqual(self.types(""), [])


class WorkflowsPinStepTest(HelperCase):
    """`workflows_pin_step`: stdin = the patches of the PR, $1 = the repository of the shared workflows. Exit 0 with
    `<new sha> v<new> v<old>...` for a minor or patch step to one tagged-looking pin, else exit 1 with the reason."""

    REPO = "Ollornog/repokit-workflows"
    OLD = "1" * 40
    NEW = "2" * 40

    def line(self, sign: str, version: str | None, sha: str | None = None, path: str = "auto-merge.yml") -> str:
        sha = sha or (self.NEW if sign == "+" else self.OLD)
        tail = f"  # {version}" if version is not None else ""
        return f"{sign}    uses: {self.REPO}/.github/workflows/{path}@{sha}{tail}\n"

    def step(self, patch: str, repo: str = REPO) -> tuple[int, str]:
        r = self.bash('workflows_pin_step "$1"', patch, args=(repo,))
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return r.returncode, r.stdout.strip()

    def test_minor_and_patch(self):
        self.assertEqual(self.step(self.line("-", "v1.4.0") + self.line("+", "v1.5.0")), (0, f"{self.NEW} v1.5.0 v1.4.0"))
        self.assertEqual(self.step(self.line("-", "v1.4.0") + self.line("+", "v1.4.1")), (0, f"{self.NEW} v1.4.1 v1.4.0"))
        # Context lines and other pins do not count; leading zeros are numbers.
        patch = ("@@ -1,3 +1,3 @@\n     with:\n" + self.line(" ", "v9.0.0") + "-    uses: actions/checkout@x  # v4\n"
                 + self.line("-", "v1.04.0") + self.line("+", "v1.10.0"))
        self.assertEqual(self.step(patch), (0, f"{self.NEW} v1.10.0 v1.4.0"))

    def test_several_old_versions_to_one_new(self):
        patch = (self.line("-", "v1.4.0") + self.line("+", "v1.5.0") + self.line("-", "v1.2.0", path="r.yml")
                 + self.line("+", "v1.5.0", path="r.yml"))
        self.assertEqual(self.step(patch), (0, f"{self.NEW} v1.5.0 v1.2.0 v1.4.0"))

    def test_major_down_equal_and_zero_stay(self):
        self.assertEqual(self.step(self.line("-", "v1.4.0") + self.line("+", "v2.0.0")), (1, "major step v1.4.0 → v2.0.0"))
        self.assertEqual(self.step(self.line("-", "v2.0.0") + self.line("+", "v1.9.9")), (1, "major step v2.0.0 → v1.9.9"))
        self.assertEqual(self.step(self.line("-", "v1.5.0") + self.line("+", "v1.4.9")), (1, "no step up (v1.5.0 → v1.4.9)"))
        self.assertEqual(self.step(self.line("-", "v1.4.1") + self.line("+", "v1.4.0")), (1, "no step up (v1.4.1 → v1.4.0)"))
        self.assertEqual(self.step(self.line("-", "v1.4.0") + self.line("+", "v1.4.0")), (1, "no step up (v1.4.0 → v1.4.0)"))
        self.assertEqual(self.step(self.line("-", "v0.4.0") + self.line("+", "v0.4.1")),
                         (1, "v0.4.1 is a 0.x version (any step may break)"))

    def test_unclear_lines_stay(self):
        code, why = self.step(self.line("-", "v1.4.0") + self.line("+", None))
        self.assertEqual(code, 1)
        self.assertIn("pin line without commit and version", why)
        for bad in ("1.5.0", "v1.5", "v1.5.0-rc1", "v1.5.0 extra"):
            with self.subTest(bad=bad):
                self.assertEqual(self.step(self.line("-", "v1.4.0") + self.line("+", bad))[0], 1)
        # A branch or a short SHA is no pin.
        patch = self.line("-", "v1.4.0") + f"+    uses: {self.REPO}/.github/workflows/a.yml@main  # v1.5.0\n"
        self.assertEqual(self.step(patch)[0], 1)
        patch = self.line("-", "v1.4.0") + f"+    uses: {self.REPO}/.github/workflows/a.yml@{'2' * 39}  # v1.5.0\n"
        self.assertEqual(self.step(patch)[0], 1)
        # A line naming the repository in another case is read too (and must be a pin).
        patch = self.line("-", "v1.4.0") + "+  # see ollornog/REPOKIT-WORKFLOWS/docs\n" + self.line("+", "v1.5.0")
        self.assertEqual(self.step(patch)[0], 1)

    def test_new_pins_must_agree(self):
        patch = self.line("-", "v1.4.0") + self.line("+", "v1.5.0") + self.line("+", "v1.5.1", path="r.yml")
        self.assertEqual(self.step(patch), (1, f"the new pins differ ({self.NEW} v1.5.0, {self.NEW} v1.5.1)"))
        patch = self.line("-", "v1.4.0") + self.line("+", "v1.5.0") + self.line("+", "v1.5.0", sha="3" * 40, path="r.yml")
        self.assertEqual(self.step(patch)[0], 1)

    def test_one_side_missing(self):
        self.assertEqual(self.step(self.line("-", "v1.4.0")), (1, "no new pin in the diff"))
        self.assertEqual(self.step(self.line("+", "v1.5.0")), (1, "no old pin in the diff"))
        self.assertEqual(self.step(""), (1, "no new pin in the diff"))
        self.assertEqual(self.step(self.line("-", "v1.4.0") + self.line("+", "v1.5.0"), repo=""),
                         (1, "no workflow repository"))


class PinCopiesTest(HelperCase):
    """`pin_copies`: a pin PR may carry a copy of a file of its source (a test counterpart the calling repository cannot
    fetch itself) when the copy equals the source file at the new inventory pin; its companion (provenance note) only
    beside it. Here the plain parts: input form, new pin values, the plan per file, the companion's lines."""

    LINES = "inv/a.yml=alpha_pin inv/b.yml=beta_pin"
    COPY = "tests/tool/core.py=O/tool:src/core.py@alpha_pin"
    COMP = "tests/tool/ORIGIN=@alpha_pin"
    NEW = "d0fa145c7810a0f45ffb0f4f9a7a9a0095d1b71e"
    OLD = "6a3b8d46c95ab81b5b6b20e555f3162ce9fff7e2"

    def valid(self, copies: str, lines: str | None = None, app_pr: str = "pin") -> subprocess.CompletedProcess:
        env = {"REQUIRED_WORKFLOWS": "ci.yml", "DOCS_PR": None, "DOCS_LANGUAGE": None, "APP_PR": app_pr,
               "PIN_LINES": self.LINES if lines is None else lines, "PIN_COPIES": copies}
        with tempfile.TemporaryDirectory(prefix="vi-") as cwd:
            return self.bash("valid_inputs", env=env, cwd=cwd)

    def test_valid_inputs_pin_copies(self):
        for copies in ("", self.COPY, f"{self.COPY} {self.COMP}", f"{self.COMP} {self.COPY}",
                       f"{self.COPY} b/x.py=O/other:x.py@beta_pin b/HERKUNFT=@beta_pin"):
            with self.subTest(copies):
                r = self.valid(copies)
                self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        bad = {
            "no key": ("tests/tool/core.py=O/tool:src/core.py", "pin_copies: tests/tool/core.py=O/tool:src/core.py"),
            "no repo": ("tests/tool/core.py=src/core.py@alpha_pin", "pin_copies: tests/tool/core.py=src/core.py@alpha_pin"),
            "key not in pin_lines": ("x.py=O/tool:x.py@gamma_pin", "pin_copies: gamma_pin is no key of pin_lines"),
            "dot dot": ("../x.py=O/tool:x.py@alpha_pin", "pin_copies: ../x.py=O/tool:x.py@alpha_pin"),
            "dot dot in the source": ("x.py=O/tool:a/../x.py@alpha_pin", "pin_copies: x.py=O/tool:a/../x.py@alpha_pin"),
            "command": ("x.py=O/tool:$(id)@alpha_pin", "pin_copies: x.py=O/tool:$(id)@alpha_pin"),
            "companion alone": (self.COMP, "pin_copies: the companion of alpha_pin has no copy of alpha_pin"),
            "companion of another key": (f"{self.COPY} b/H=@beta_pin", "pin_copies: the companion of beta_pin has no copy of beta_pin"),
            "file twice": (f"{self.COPY} tests/tool/core.py=@alpha_pin", "pin_copies: tests/tool/core.py twice"),
            "copy is a pin_lines file": ("inv/a.yml=O/tool:x.yml@alpha_pin", "pin_copies: inv/a.yml is a file of pin_lines"),
        }
        for name, (copies, text) in bad.items():
            with self.subTest(name):
                r = self.valid(copies)
                self.assertEqual((r.returncode, r.stdout.strip()), (1, text), r.stderr)
        r = self.valid(self.COPY, app_pr="release")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "pin_copies: only with app_pr pin"))
        r = self.valid(self.COPY, lines="")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "pin_copies: alpha_pin is no key of pin_lines"))

    @staticmethod
    def raw(status: str, f: str, patch: str) -> str:
        return f"{status}\x1f{f}\x1f{__import__('base64').b64encode(patch.encode()).decode()}\n"

    def test_new_pins(self):
        patch_a = f"@@ -1,3 +1,3 @@\n # x\n-alpha_pin: {self.OLD}\n+alpha_pin: {self.NEW}\n other: 1\n"
        stdin = (self.raw("modified", "inv/a.yml", patch_a)
                 # a key of the other file, a fragment that looks like a pin line, an unlisted file, an added file
                 + self.raw("modified", "inv/b.yml", f"@@\n-alpha_pin: {self.OLD}\n+alpha_pin: {'e' * 40}\n")
                 + self.raw("added", "changelog.d/x.md", f"@@\n+alpha_pin: {'f' * 40}\n")
                 + self.raw("modified", "inv/c.yml", f"@@\n+alpha_pin: {'c' * 40}\n")
                 + self.raw("added", "inv/a.yml", f"@@\n+alpha_pin: {'9' * 40}\n"))
        r = self.bash('new_pins "$@"', stdin, args=tuple(self.LINES.split()))
        self.assertEqual((r.returncode, r.stdout), (0, f"alpha_pin {self.NEW}\n"), r.stderr)
        r = self.bash('new_pins "$@"', "", args=tuple(self.LINES.split()))
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def plan(self, files: str, pins: str, copies: str | None = None) -> list[str]:
        r = self.bash('copies_plan "$@"', files, args=(pins, *(copies or f"{self.COPY} {self.COMP}").split()))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()

    def test_copies_plan(self):
        pins = f"alpha_pin {self.NEW}"
        self.assertEqual(self.plan("modified tests/tool/core.py\nmodified tests/tool/ORIGIN\nmodified other.py\n", pins), [
            f"copy modified tests/tool/core.py alpha_pin {self.NEW} O/tool src/core.py",
            f"companion modified tests/tool/ORIGIN alpha_pin {self.NEW}",
            "rest modified other.py"])
        self.assertEqual(self.plan("added tests/tool/core.py\n", pins),
                         [f"copy added tests/tool/core.py alpha_pin {self.NEW} O/tool src/core.py"])
        # removed or renamed, no new value of its key, the key twice with two values: no statement, the file stays.
        for files, p in (("removed tests/tool/core.py\n", pins), ("renamed tests/tool/core.py\n", pins),
                         ("modified tests/tool/core.py\n", f"beta_pin {self.NEW}"),
                         ("modified tests/tool/core.py\n", ""),
                         ("modified tests/tool/core.py\n", f"{pins}\nalpha_pin {'e' * 40}")):
            with self.subTest(files=files, pins=p):
                self.assertEqual(self.plan(files, p), [f"rest {files.split()[0]} tests/tool/core.py"])
        # The same value twice is one value.
        self.assertEqual(self.plan("modified tests/tool/core.py\n", f"{pins}\n{pins}"),
                         [f"copy modified tests/tool/core.py alpha_pin {self.NEW} O/tool src/core.py"])
        # A look-alike path is no copy.
        self.assertEqual(self.plan("modified tests/tool/core.pyc\nmodified Tests/tool/core.py\n", pins),
                         ["rest modified tests/tool/core.pyc", "rest modified Tests/tool/core.py"])
        self.assertEqual(self.plan("", pins), [])

    def test_companion_ok(self):
        good = ("@@ -1,9 +1,9 @@\n core.py — a copy of the tool.\n \n"
                f"-Commit:  {self.OLD}\n+Commit:  {self.NEW}\n Datei:   src/core.py\n"
                f"-sha256:  {'1' * 64}\n+sha256:  {'2' * 64}\n"
                "-Bezogen: 2026-12-08 durch scripts/vendor.sh\n+Bezogen: 2026-12-09 durch Tool scripts/fc_pin.py (Pin-PR)\n"
                " \n Never rolled out.\n")
        r = self.bash('companion_ok "$1"', good, args=(self.NEW,))
        self.assertEqual(r.returncode, 0, r.stderr)
        bad = {
            "does not name the new pin": good.replace(f"+Commit:  {self.NEW}", f"+Commit:  {'e' * 40}"),
            "the pin only in a removed line": f"@@\n-Commit: {self.NEW}\n+Commit: {'e' * 40}\n",
            "a free line": good + "+import os\n",
            "a free removed line": good + "-Never rolled out.\n",
            "an empty added line": good + "+\n",
            "no field name": good + "+: x\n",
            "only context": " Commit: x\n",
        }
        for name, patch in bad.items():
            with self.subTest(name):
                self.assertEqual(self.bash('companion_ok "$1"', patch, args=(self.NEW,)).returncode, 1)
        self.assertEqual(self.bash('companion_ok "$1"', good, args=("main",)).returncode, 1)
        self.assertEqual(self.bash('companion_ok "$1"', good, args=("",)).returncode, 1)


class WorkflowFileTest(HelperCase):
    """`workflow_file`: the caller's workflow file from github.workflow_ref, the one `act` starts again after a refused
    merge. Only a plain file name; anything else is empty."""

    def test_workflow_file(self):
        for ref, want in (("O/repo/.github/workflows/dependabot-auto-merge.yml@refs/heads/main", "dependabot-auto-merge.yml"),
                          ("O/repo/.github/workflows/am.yaml@refs/pull/7/merge", "am.yaml"),
                          ("O/repo/.github/workflows/a_b-c.1.yml@0123", "a_b-c.1.yml"),
                          ("", ""), ("O/repo/.github/workflows/x.sh@refs/heads/main", ""),
                          ("O/repo/.github/workflows/x y.yml@refs/heads/main", ""),
                          ("O/repo/.github/workflows/$(id).yml@refs/heads/main", ""),
                          ("O/repo/.github/workflows/@refs/heads/main", "")):
            with self.subTest(ref):
                r = self.bash('workflow_file "$1"', args=(ref,))
                self.assertEqual((r.returncode, r.stdout), (0, want + "\n" if want else ""), r.stderr)


class RedActionTest(HelperCase):
    def test_red_action(self):
        for behind, app, want in (("3", "true", "update"), ("0", "true", "comment"), ("3", "false", "by_hand"),
                                  ("", "true", "comment"), ("null", "true", "comment"), ("3", "", "by_hand"),
                                  ("12", "true", "update"), ("-1", "true", "comment"), ("1x", "true", "comment")):
            r = self.bash('red_action "$1" "$2"', args=(behind, app))
            self.assertEqual((r.returncode, r.stdout.strip()), (0, want), (behind, app, r.stderr))


    def test_red_action_waits_after_a_young_catchup(self):
        # A red head that is the app's own catch-up of the last 3 h waits (one catch-up per red head and 3 h), whatever
        # else holds: no catch-up without the app, nothing behind the base, and a head that is no young catch-up goes on.
        for behind, app, young, want in (("3", "true", "1", "wait"), ("3", "true", "0", "update"),
                                         ("3", "true", "", "update"), ("0", "true", "1", "comment"),
                                         ("3", "false", "1", "by_hand"), ("3", "true", "x", "update")):
            r = self.bash('red_action "$1" "$2" "$3"', args=(behind, app, young))
            self.assertEqual((r.returncode, r.stdout.strip()), (0, want), (behind, app, young, r.stderr))

    def test_young_catchup(self):
        import json
        import time
        now = int(time.time())

        def commit(author=APP, parents=2, message="Merge main into dependabot/x [dependabot skip]", age=600):
            stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - age))
            return json.dumps({"author": {"login": author} if author else None, "parents": [{}] * parents,
                               "commit": {"message": message, "committer": {"date": stamp}}})

        for name, doc, want in (("young catch-up of the app", commit(), "1"),
                                ("just inside the window", commit(age=10799), "1"),
                                ("older than three hours", commit(age=10801), "0"),
                                ("mark in capitals", commit(message="Merge main [DEPENDABOT SKIP]"), "1"),
                                ("no mark", commit(message="Merge main into x"), "0"),
                                ("one parent (a rebase or a plain commit)", commit(parents=1), "0"),
                                ("another author", commit(author="someone"), "0"),
                                ("no author (a commit of nobody on GitHub)", commit(author=None), "0"),
                                ("unreadable", "not json", "0"), ("empty", "", "0")):
            r = self.bash('young_catchup "$1" "$2"', stdin=doc, args=(APP, str(now)))
            self.assertEqual((r.returncode, r.stdout.strip()), (0, want), (name, r.stderr))


class BranchNameTest(HelperCase):
    def test_ecosystem_branch(self):
        for eco, want in (("npm", "npm_and_yarn"), ("github-actions", "github_actions"), ("gomod", "go_modules"),
                          ("docker-compose", "docker_compose"), ("pip", "pip"), ("some-thing", "some_thing")):
            self.assertEqual(self.bash('ecosystem_branch "$1"', args=(eco,)).stdout.strip(), want, eco)

    def test_directory_branch(self):
        for d, want in (("/", ""), ("", ""), ("/app", "app"), ("app", "app"), ("/.github/audit", "dot-github/audit"),
                        ("/a/b/", "a/b"), ("/a//b", "a/b")):
            self.assertEqual(self.bash('directory_branch "$1"', args=(d,)).stdout.strip(), want, d)


class OrphanedTest(HelperCase):
    """`orphaned`: exit 0 only if NO entry of dependabot.yml can have created the branch."""

    def orphaned(self, branch: str, entries: str) -> bool:
        r = self.bash('orphaned "$1"', entries, args=(branch,))
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return r.returncode == 0

    def test_orphaned_when_the_entry_is_missing(self):
        entries = ("github-actions directory /\npip directories /.github/packaging\n"
                   "pip directories /.github/audit\nuv directory /deploy/gateway\n")
        self.assertTrue(self.orphaned("dependabot/pip/deploy/gateway/certifi-2026.10.19", entries))
        self.assertFalse(self.orphaned("dependabot/uv/deploy/gateway/all-e5db2ccf70", entries))
        self.assertFalse(self.orphaned("dependabot/pip/dot-github/audit/all-1da0f6ee65", entries))
        # A root entry: pip branches name no folder there -- pip/app/... does not come from it.
        root = "pip directory /\nuv directory /app\npip directory /.github/audit\n"
        self.assertTrue(self.orphaned("dependabot/pip/app/certifi-2026.10.19", root))
        self.assertFalse(self.orphaned("dependabot/pip/small-8355d1b92b", root))
        # An ecosystem removed altogether (pip -> uv).
        self.assertTrue(self.orphaned("dependabot/pip/images/web/setuptools-84.1.0", "uv directory /images/web\n"))

    def test_in_doubt_not_orphaned(self):
        php = "composer directory /\nnpm directory /\ndocker directory /docker/lego\ndocker directory /\n"
        self.assertFalse(self.orphaned("dependabot/docker/docker/lego/acme/lego-v5.6.0", php))
        self.assertFalse(self.orphaned("dependabot/composer/composer-minor-cc6dd1663b", php))
        # Package names with "/" under the root (npm scope, actions, images): no statement.
        self.assertFalse(self.orphaned("dependabot/npm_and_yarn/types/node-24.1.0", php))
        self.assertFalse(self.orphaned("dependabot/github_actions/actions/checkout-7.0.1", "github-actions directory /\n"))
        # A group over several directories names none.
        self.assertFalse(self.orphaned("dependabot/uv/small-89ddec4580",
                                       "uv directories /runner\nuv directories /images/ansible\n"))
        # A pattern in the directory, an unknown ecosystem.
        self.assertFalse(self.orphaned("dependabot/pip/apps/x/certifi-1", "pip directory /apps/*\n"))
        self.assertFalse(self.orphaned("dependabot/elm/anything-1", "pip directory /\n"))


class DependabotGaveUpTest(HelperCase):
    def test_gave_up(self):
        real = ("The dependabot.yml entry that created this PR has been deleted so this PR can't be rebased. "
                "Please close the PR so Dependabot can create a new one with the current dependabot.yml.\n")
        self.assertEqual(self.bash("dependabot_gave_up", real).returncode, 0)
        self.assertEqual(self.bash("dependabot_gave_up", "Looks like these dependencies are updatable in another way, "
                                   "so this is no longer needed.\n").returncode, 0)
        self.assertEqual(self.bash("dependabot_gave_up", "OK, I won't notify you again about this release.\n").returncode, 1)
        self.assertEqual(self.bash("dependabot_gave_up", "").returncode, 1)


class PrKindTest(HelperCase):
    """`pr_kind` $1 = author, $2 = branch, $3 = APP_PR, $4 = DOCS_PR."""

    def kind(self, author: str, branch: str, app_pr: str = "", docs_pr: str = "") -> str:
        r = self.bash('pr_kind "$1" "$2" "$3" "$4"', args=(author, branch, app_pr, docs_pr))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_dependabot_and_app_prs(self):
        self.assertEqual(self.kind("dependabot[bot]", "dependabot/pip/x-1"), "dependabot")
        self.assertEqual(self.kind(APP, "release/v1.2.3", "release"), "release")
        self.assertEqual(self.kind(APP, "release/v2026.11.15", "release"), "release")
        self.assertEqual(self.kind(APP, "release/v2026.11.15.2", "release"), "release")
        self.assertEqual(self.kind(APP, "pin/widget-v0.1.4", "pin"), "pin")

    def test_no_case_for_everything_else(self):
        # The repository does not take the kind, wrong branch, wrong author, a human.
        for author, branch, app_pr in ((APP, "release/v1.2.3", "pin"), (APP, "pin/x", "release"),
                                       (APP, "release/v1.2", "release"), (APP, "release/v1.2.3;rm", "release"),
                                       (APP, "pin/a/b", "pin"), (APP, "release/v1.2.3", ""),
                                       ("octo", "release/v1.2.3", "release"), ("evil[bot]", "pin/x", "pin")):
            self.assertEqual(self.kind(author, branch, app_pr), "", (author, branch, app_pr))

    def test_docs_fast_lane(self):
        self.assertEqual(self.kind("octo", "doku/readme-fix"), "docs")
        self.assertEqual(self.kind("octo", "docs/readme-fix"), "docs")
        self.assertEqual(self.kind("octo", "doku/a/b.c_d-e"), "docs")
        self.assertEqual(self.kind("octo", "backlog"), "docs")
        self.assertEqual(self.kind("octo", "backlog", docs_pr="off"), "")
        self.assertEqual(self.kind("octo", "doku/x", docs_pr="off"), "")
        self.assertEqual(self.kind("octo", "docs/x", docs_pr="off"), "")
        for branch in ("doku/", "doku", "docs/", "docs", "backlog/x", "backlog2", "feat/doku/x", "feat/docs/x",
                       "doku/x;rm", "doku/x y", "doku/x$y"):
            self.assertEqual(self.kind("octo", branch), "", branch)
        # Dependabot stays Dependabot; the app gets no docs kind.
        self.assertEqual(self.kind("dependabot[bot]", "doku/x"), "dependabot")
        self.assertEqual(self.kind(APP, "backlog"), "")
        self.assertEqual(self.kind(APP, "docs/x"), "")


class TouchesImageTest(HelperCase):
    def test_touches_image(self):
        paths = ("Dockerfile", "requirements*.txt", "app/", "go.mod")
        for files, want in (("Dockerfile\n", 0), ("app/requirements.txt\n", 0), ("requirements-dev.txt\n", 0),
                            ("README.md\ngo.mod\n", 0), (".github/workflows/ci.yml\n", 1), ("", 1),
                            ("docs/Dockerfile.md\n", 1), ("application/x\n", 1)):
            r = self.bash('touches_image "$@"', files, args=paths)
            self.assertEqual(r.returncode, want, (files, r.stderr))


class OnlyFilesTest(HelperCase):
    def test_only_files(self):
        for files, want in (("pyproject.toml\nCHANGELOG.md\n", 0), ("CHANGELOG.md\n", 0),
                            ("CHANGELOG.md\nDockerfile\n", 1), ("", 1), ("pyproject.toml.bak\n", 1)):
            r = self.bash("only_files pyproject.toml CHANGELOG.md", files)
            self.assertEqual(r.returncode, want, (files, r.stderr))


class RepinFileTest(HelperCase):
    """A conflicting pin PR is set up again: its pin lines replace the same lines of the base's file, nothing else."""
    D1, D2, D3 = "1" * 64, "2" * 64, "3" * 64
    IMG = "registry.example/org/widget"

    def repin(self, patch: str, base: str) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "patch"), "w", encoding="utf-8") as fh:
                fh.write(patch)
            with open(os.path.join(td, "base"), "w", encoding="utf-8") as fh:
                fh.write(base)
            return self.bash('repin_file "$1/patch" "$1/base"', args=(td,))

    def patch(self, old="v0.1.0", new="v0.2.0") -> str:
        return (f"@@ -3,3 +3,3 @@ services:\n   app:\n-    image: {self.IMG}:{old}@sha256:{self.D1}\n"
                f"+    image: {self.IMG}:{new}@sha256:{self.D2}\n     restart: always\n")

    def test_the_pin_line_is_replaced_and_every_other_line_of_the_base_stays(self):
        # The base moved: another service was added and the old pin line was bumped to a third state meanwhile.
        base = (f"services:\n  app:\n    image: {self.IMG}:v0.1.5@sha256:{self.D3}\n    restart: always\n"
                f"  other:\n    image: registry.example/org/other:v1.0.0@sha256:{self.D1}\n    ports: [1]\n")
        out = self.repin(self.patch(), base)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, base.replace(f"{self.IMG}:v0.1.5@sha256:{self.D3}", f"{self.IMG}:v0.2.0@sha256:{self.D2}"))
        # A file without a final newline keeps it that way.
        out = self.repin(self.patch(), base.rstrip("\n"))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse(out.stdout.endswith("\n"))
        self.assertTrue(out.stdout.endswith("ports: [1]"))
        # An inventory pin line (`key: <40 hex>`) is set up the same way.
        inv = "@@ -1,2 +1,2 @@\n-widget_commit: " + "a" * 40 + "\n+widget_commit: " + "b" * 40 + "\n"
        out = self.repin(inv, "x: 1\nwidget_commit: " + "c" * 40 + "\n")
        self.assertEqual((out.returncode, out.stdout), (0, "x: 1\nwidget_commit: " + "b" * 40 + "\n"), out.stderr)

    def test_everything_else_stays_by_hand(self):
        base = f"services:\n  app:\n    image: {self.IMG}:v0.1.5@sha256:{self.D3}\n"
        red = {
            "another line in the patch": self.patch() + "+    privileged: true\n",
            "only added": f"@@ -1 +1,2 @@\n+    image: {self.IMG}:v0.2.0@sha256:{self.D2}\n",
            "only removed": f"@@ -1 +1,2 @@\n-    image: {self.IMG}:v0.1.0@sha256:{self.D1}\n",
            "another image removed than added": self.patch().replace(f"+    image: {self.IMG}", "+    image: registry.example/org/x"),
            "no digest": self.patch().replace(f"@sha256:{self.D2}", ""),
            "empty": "",
        }
        for name, patch in red.items():
            out = self.repin(patch, base)
            self.assertEqual(out.returncode, 1, name)
            self.assertEqual(out.stdout, "", f"{name}: nothing on stdout when it fails")
            self.assertNotEqual(out.stderr, "", name)
        # The base has no line of that image any more (another file, another state): by hand.
        out = self.repin(self.patch(), "services:\n  app:\n    image: registry.example/org/other:v1@sha256:" + self.D1 + "\n")
        self.assertEqual(out.returncode, 1)
        self.assertIn("no line of the base", out.stderr)
        self.assertEqual(self.repin(self.patch(), "").returncode, 1)


class OnlyPinLinesTest(HelperCase):
    PREFIX = "registry.example/org/"

    def only_pin_lines(self, patch: str, prefix: str = PREFIX) -> int:
        return self.bash('only_pin_lines "$1"', patch, args=(prefix,)).returncode

    def test_only_pin_lines(self):
        d1, d2 = "a" * 64, "b" * 64
        old = f"image: {self.PREFIX}widget-agg:v0.1.3@sha256:{d1}"
        new = f"image: {self.PREFIX}widget-agg:v0.1.4@sha256:{d2}"
        good = f"@@ -5,7 +5,7 @@ services:\n   aggregator:\n-    {old}\n+    {new}\n     container_name: x\n"
        self.assertEqual(self.only_pin_lines(good), 0)
        # Two files, patches one after the other, with the end-of-line hint.
        two = good + good.replace("widget-agg", "gadget") + "\\ No newline at end of file\n"
        self.assertEqual(self.only_pin_lines(two), 0)
        red = {
            "foreign image": good.replace(f"{self.PREFIX}widget-agg:v0.1.4", "registry.example/evil/widget-agg:v0.1.4"),
            "another image instead of the old one": good.replace(f"+    image: {self.PREFIX}widget-agg",
                                                                 f"+    image: {self.PREFIX}other"),
            "an additional line": good + "+    privileged: true\n",
            "no digest": good.replace(f"v0.1.4@sha256:{d2}", "v0.1.4"),
            "only added": f"@@ -1 +1,2 @@\n+    {new}\n",
            "patch missing": "PATCH MISSING\n",
            "empty": "",
            # both lines distorted alike, else the case would fall at the removed/added comparison already
            "a dot in the prefix is no wildcard": good.replace(self.PREFIX, "registryXexample/org/"),
        }
        for name, patch in red.items():
            self.assertEqual(self.only_pin_lines(patch), 1, name)
        self.assertEqual(self.only_pin_lines(good, prefix=""), 1, "without a prefix")


class AttachmentSourceTest(HelperCase):
    ENTRIES = ("Example/widget=stacks/p/release:* Example/widget=stacks/p/config/knobs:k.js Other/tool=stacks/t:x")

    def source(self, branch: str, entries: str = ENTRIES) -> subprocess.CompletedProcess:
        return self.bash('attachment_source "$@"', args=(branch, *entries.split()))

    def test_source_and_tag(self):
        r = self.source("pin/widget-v0.12.1")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "Example/widget v0.12.1"), r.stderr)
        self.assertEqual(self.source("pin/tool-v2.0.0").stdout.strip(), "Other/tool v2.0.0")

    def test_no_entry_fits_is_no_source_and_no_error(self):
        # Another repository, a main tag without a release, no tag, a longer name.
        for branch in ("pin/gadget-v0.5.9", "pin/widget-main-0123456789ab", "pin/widget-", "pin/widgetx-v1"):
            r = self.source(branch)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, ""), branch)
        self.assertEqual(self.source("pin/widget-v1", "").stdout.strip(), "")

    def test_two_repositories_with_one_name_make_no_statement(self):
        self.assertEqual(self.source("pin/widget-v1", "A/widget=a:* B/widget=b:*").returncode, 1)
        self.assertEqual(self.source("pin/widget-v1", "broken=a:*").returncode, 1)


class AttachmentsTest(HelperCase):
    """`attachment_expected` (from SHA256SUMS) and `attachments_ok` (changed files against the actual hashes)."""

    ENTRIES = "Example/widget=stacks/p/release:* Example/widget=stacks/p/config/knobs:k.js Other/tool=stacks/t:x"

    def attachments(self, td: str, sums: str, entries: str, actual: dict[str, str] | None, changed: str):
        """Expected state from the SHA256SUMS, actual = hash per file at the head; as the workflow chains them."""
        with open(os.path.join(td, "sums"), "w", encoding="utf-8") as fh:
            fh.write(sums)
        r = self.bash(f'attachment_expected "{td}/sums" Example/widget {entries} > "{td}/expected"')
        if r.returncode != 0 or actual is None:
            return r
        with open(os.path.join(td, "actual"), "w", encoding="utf-8") as fh:
            fh.write("".join(f"{p} {h}\n" for p, h in actual.items()))
        return self.bash(f'attachments_ok "{td}/expected" "{td}/actual"', changed)

    def test_attachments(self):
        h = {n: hashlib.sha256(n.encode()).hexdigest() for n in ("classify.py", "k.js", "init.sh")}
        sums = "".join(f"{h[n]}  {n}\n" for n in ("classify.py", "init.sh", "k.js"))
        hs = hashlib.sha256(sums.encode()).hexdigest()
        e = self.ENTRIES
        full = {"stacks/p/release/classify.py": h["classify.py"], "stacks/p/release/init.sh": h["init.sh"],
                "stacks/p/release/k.js": h["k.js"], "stacks/p/release/SHA256SUMS": hs,
                "stacks/p/config/knobs/k.js": h["k.js"]}
        with tempfile.TemporaryDirectory(prefix="attach-") as td:
            r = self.attachments(td, sums, e, None, "")
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(td, "expected"), encoding="utf-8") as fh:
                self.assertEqual(dict(z.split() for z in fh.read().splitlines()), full)
            good = ("modified stacks/p/release/classify.py\nadded stacks/p/config/knobs/k.js\n"
                    "modified stacks/p/release/SHA256SUMS\n")
            r = self.attachments(td, sums, e, full, good)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("3 attachments changed, 5 checked", r.stdout)
            # Nothing changed, the state is right (a release without new attachments): accepted.
            self.assertEqual(self.attachments(td, sums, e, full, "").returncode, 0)
            red = {
                "wrong hash": (dict(full, **{"stacks/p/release/classify.py": "0" * 64}), good),
                "an untouched file is outdated": (dict(full, **{"stacks/p/config/knobs/k.js": h["init.sh"]}), ""),
                "an expected file is missing at the head": (
                    {k: v for k, v in full.items() if not k.endswith("knobs/k.js")}, ""),
                "file outside the target folder": (full, good + "added stacks/p/other/classify.py\n"),
                "subfolder in the target folder": (full, "added stacks/p/release/sub/classify.py\n"),
                "folder of a foreign repository": (full, "modified stacks/t/x\n"),
                "file not in the list of the folder": (full, "modified stacks/p/config/knobs/init.sh\n"),
                "removed": (full, "removed stacks/p/release/k.js\n"),
                "renamed": (full, "renamed stacks/p/release/k.js\n"),
            }
            for name, (actual, changed) in red.items():
                r = self.attachments(td, sums, e, actual, changed)
                self.assertEqual(r.returncode, 1, name)
                self.assertTrue(r.stdout.strip(), name)
            # No expected state: a named file is missing in SHA256SUMS, broken SHA256SUMS, broken entry, "..".
            for name, (s, entry) in {
                "file missing in SHA256SUMS": (sums, "Example/widget=stacks/p:missing.py"),
                "SHA256SUMS with a path": (sums + f"{h['k.js']}  ../k.js\n", e),
                "SHA256SUMS twice": (sums + f"{h['k.js']}  k.js\n", e),
                "SHA256SUMS names itself": (sums + f"{hs}  SHA256SUMS\n", e),
                "SHA256SUMS empty": ("", e),
                "entry without a file": (sums, "Example/widget=stacks/p"),
                "entry with ..": (sums, "Example/widget=stacks/../etc:*"),
                "entry absolute": (sums, "Example/widget=/etc:*"),
            }.items():
                self.assertEqual(self.attachments(td, s, entry, None, "").returncode, 1, name)

    def test_attachments_ok_without_an_expected_state(self):
        with tempfile.TemporaryDirectory(prefix="attach-") as td:
            for name in ("expected", "actual"):
                open(os.path.join(td, name), "w").close()
            r = self.bash(f'attachments_ok "{td}/expected" "{td}/actual"', "added x\n")
            self.assertEqual(r.returncode, 1)
            self.assertIn("no expected state", r.stdout)


class StackedTest(HelperCase):
    """Stacked pin PRs: `stacked_below` finds the open PR below, `stacked_verdict` decides whether to wait for it."""

    def test_stacked_below(self):
        u, h, b = "u" * 40, "h" * 40, "b" * 40
        open_prs = f"9 {u} false\n12 {h} false\n11 {b} true\n"

        def below(*commits: str, nr: str = "12") -> str:
            return self.bash('stacked_below "$@"', open_prs, args=(nr, *commits)).stdout.strip()
        self.assertEqual(below(u, h), f"9 {u} false")
        self.assertEqual(below("x" * 40, u, h), f"9 {u} false", "deeper in the stack")
        self.assertEqual(below(b, h), f"11 {b} true")
        self.assertEqual(below(h), "", "one commit: nothing below")
        self.assertEqual(below("x" * 40, h), "", "commit of no open PR")
        self.assertEqual(below("x" * 40, u), "", "only the head itself matches: never")
        self.assertEqual(below(u, h, nr="9"), "", "the own PR is never the one below")

    def test_stacked_verdict(self):
        def verdict(draft: str, age: str, state: str) -> str:
            return self.bash('stacked_verdict "$1" "$2" "$3"', args=(draft, age, state)).stdout.strip()
        self.assertEqual(verdict("false", "1800", "running"), "wait")
        self.assertEqual(verdict("false", "21599", "green"), "wait", "green, not merged yet: still its turn")
        self.assertEqual(verdict("false", "0", "running"), "wait")
        for name, args in {"draft": ("true", "60", "running"), "draft unreadable": ("", "60", "running"),
                           "6 h": ("false", "21600", "running"), "age unreadable": ("false", "", "running"),
                           "age negative": ("false", "-5", "running"), "red": ("false", "60", "red")}.items():
            self.assertTrue(verdict(*args).startswith("over "), name)


class DocsHelpersTest(HelperCase):
    """Docs fast lane: `only_docs`, `is_german`, `is_translation`, `language_free`."""

    US = "\x1f"

    def test_only_docs(self):
        us = self.US
        good = ["README.md", "README.de.md", "CHANGELOG.md", "CHANGELOG.de.md", "docs/a.md", "docs/de/b/c.md",
                "backlog/T-1-x.md", "backlog/README.md", "i18n/README.de.md", "i18n/CODE_OF_CONDUCT.de.md",
                "i18n/de/CONTRIBUTING.md"]
        for f in good:
            r = self.bash("only_docs", f"modified{us}{f}{us}\n")
            self.assertEqual(r.returncode, 0, (f, r.stdout, r.stderr))
        bad = ["SKILL.md", "CLAUDE.md", "SECURITY.md", "templates/x.md", "roles/r/README.md", ".github/README.md",
               "docs/x.py", "docs/x.md.j2", "docs/a b.md", "backlog/x.txt", "tests/fixtures/README.md",
               "scripts/check.sh", "README.md.bak", "readme.md", "README.DE.md", "docs/.md/x.sh", "changelog.d/1.md",
               "i18n/x.json", "i18n/a b.md", "xi18n/README.de.md", "src/i18n/README.md"]
        for f in bad:
            r = self.bash("only_docs", f"modified{us}README.md{us}\nmodified{us}{f}{us}\n")
            self.assertEqual(r.returncode, 1, f)
            self.assertIn(f, r.stdout)
        # Renamed: the old name counts too.
        r = self.bash("only_docs", f"renamed{us}docs/a.md{us}scripts/a.md\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("scripts/a.md (renamed to docs/a.md)", r.stdout)
        self.assertEqual(self.bash("only_docs", f"renamed{us}docs/a.md{us}docs/b.md\n").returncode, 0)
        r = self.bash("only_docs", "")
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "no changed file"))

    def test_is_german(self):
        self.assertEqual(self.bash("is_german", GERMAN).returncode, 0)
        self.assertEqual(self.bash("is_german", ENGLISH).returncode, 1)
        # Removed lines, inline code and link targets do not count; a few German words in English text neither.
        self.assertEqual(self.bash("is_german", GERMAN.replace("\n+", "\n-")).returncode, 1)
        self.assertEqual(self.bash("is_german", _wf.patch("`der die das und ist nicht mit für ein eine`")).returncode, 1)
        self.assertEqual(self.bash("is_german", _wf.patch("See [the page](der/die/das/und/ist/nicht.md) for it.")).returncode, 1)
        self.assertEqual(self.bash("is_german", ENGLISH + _wf.patch("Die Doku ist nicht mit der App.")).returncode, 1)

    def test_is_german_with_every_awk_on_the_host(self):
        # Like the runner: mawk and gawk, if present, give the same result.
        for awk in ("mawk", "gawk"):
            path = shutil.which(awk)
            if not path:
                continue
            with tempfile.TemporaryDirectory(prefix="awk-") as td:
                os.symlink(path, os.path.join(td, "awk"))
                env = {"PATH": td + os.pathsep + os.environ["PATH"]}
                for patch, want in ((GERMAN, 0), (ENGLISH, 1)):
                    r = self.bash("is_german", patch, env=env)
                    self.assertEqual(r.returncode, want, (awk, r.stderr))

    def test_is_translation(self):
        for f, want in (("README.de.md", 0), ("docs/de/a.md", 0), ("de/x.md", 0), ("docs/a.md", 1), ("README.md", 1),
                        ("docs/dev/a.md", 1), ("docs/code.md", 1)):
            self.assertEqual(self.bash('is_translation "$1"', args=(f,)).returncode, want, f)

    def test_language_free(self):
        """DOCS_LANGUAGE "de" frees the docs of the repository from the language rule -- never the backlog."""
        for f, lang, want in (
                ("README.de.md", "", 0), ("docs/de/a.md", "", 0),          # a translation always
                ("README.md", "", 1), ("docs/a.md", "", 1), ("CHANGELOG.md", "", 1),
                ("README.md", "de", 0), ("CHANGELOG.md", "de", 0), ("docs/a.md", "de", 0), ("docs/x/y.md", "de", 0),
                ("backlog/T-1-x.md", "de", 1), ("backlog/README.md", "de", 1),
                ("README.md", "DE", 1), ("docs/a.md", "en", 1), ("docs/a.md", "deutsch", 1), ("docs/a.md", "de ", 1),
                ("sub/README.md", "de", 1), ("xdocs/a.md", "de", 1)):
            self.assertEqual(self.bash('language_free "$1" "$2"', args=(f, lang)).returncode, want, (f, lang))


class MergeWayTest(HelperCase):
    """`merge_way` $1 = WITH_APP, $2 = checked head, $3 = PR author, $4 = repository private, $5 = compare line; stdin =
    commit message. Output "ff" or "squash: <reason>"; any doubt is squash."""

    HEAD = _wf.HEAD

    def way(self, *, app="true", head=HEAD, author="octo", private="false", line=None, text="fix: x\n") -> str:
        if line is None:
            line = f"ahead 1 0 {self.HEAD} octo {NOREPLY} noreply@github.com"
        r = self.bash('merge_way "$@"', text, args=(app, head, author, private, line))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout.strip()

    def test_ff_only_one_commit_on_top_of_the_base(self):
        self.assertEqual(self.way(), "ff")
        # Dependabot after a catch-up by the app: author the bot, committer GitHub or the app.
        self.assertEqual(self.way(author="dependabot[bot]", line=(
            f"ahead 1 0 {self.HEAD} dependabot[bot] 49699333+dependabot[bot]@users.noreply.github.com "
            "341139441+example-merge-app[bot]@users.noreply.github.com")), "ff")

    def test_squash_in_every_other_case(self):
        good = f"ahead 1 0 {self.HEAD} octo {NOREPLY} noreply@github.com"
        for kw, part in (
                (dict(app="false"), "no app token"),
                (dict(app=""), "no app token"),
                (dict(line=""), "not readable"),                                  # API error: nothing read
                (dict(line="null null null - - - -"), "not readable"),
                (dict(line=good.replace("ahead 1 0", "diverged 1 2")), "2 commits behind"),
                (dict(line=good.replace("ahead 1 0", "ahead 1 3")), "3 commits behind"),
                (dict(line=good.replace("ahead 1 0", "ahead 2 0")), "2 commits ahead"),
                (dict(line=good.replace("ahead 1 0", "identical 0 0")), "0 commits ahead"),
                (dict(line=good.replace("ahead 1 0", "diverged 1 0")), "compare status diverged"),
                (dict(head="b" * 40), "not the checked head"),
                (dict(author="dependabot[bot]"), "not the PR author"),
                (dict(line=good.replace(NOREPLY, "dev@example.org")), "author mail"),
                (dict(line=good.replace("noreply@github.com", "dev@example.org")), "committer mail"),
                (dict(text="chore: x [skip ci]\n"), "switches CI off"),
                (dict(text="chore: x\n\nskip-checks: true\n"), "switches CI off"),
                (dict(text="fix: x\n\nClaude-Session: https://example.invalid/s\n"), "Claude-Session")):
            with self.subTest(**{k: v for k, v in kw.items() if k != "line"}, part=part):
                verdict = self.way(**kw)
                self.assertTrue(verdict.startswith("squash: "), verdict)
                self.assertIn(part, verdict)
        # A session line is a reason only in a public repository (the rule is about published history).
        self.assertEqual(self.way(private="true", text="fix: x\n\nClaude-Session: https://example.invalid/s\n"), "ff")
        self.assertTrue(self.way(private="null", text="fix: x\n\nClaude-Session: x\n").startswith("squash"))


class BreakHelpersTest(HelperCase):
    """Breaking releases in pin PRs: tag forms, semver step, tags of the pin lines, source name, changelog."""

    def test_tag_kind(self):
        for tag, want in (("v0.31.0", "semver"), ("v1.2.3", "semver"), ("v2026.11.21", "date"), ("v2026.11.21.1", "date"),
                          ("main-a5372f009378", "main"), ("0.31.0", "unknown"), ("v1.2.3-rc1", "unknown"),
                          ("v1.2", "unknown"), ("main-xyz", "unknown"), ("latest", "unknown"), ("", "unknown")):
            self.assertEqual(self.bash('tag_kind "$1"', args=(tag,)).stdout.strip(), want, tag)

    def test_semver_break(self):
        # Only the major step breaks; a 0.x minor needs the changelog to declare a break.
        for old, new, breaks in (("v0.30.0", "v0.31.0", False), ("v0.26.2", "v0.26.3", False),
                                 ("v0.14.0", "v0.14.1", False), ("v0.1.3", "v0.1.4", False),
                                 ("v0.29.1", "v0.30.0", False), ("v0.31.0", "v0.30.0", False),
                                 ("v1.2.3", "v2.0.0", True), ("v1.9.9", "v1.10.0", False), ("v1.2.3", "v1.2.4", False),
                                 ("v0.17.2", "v0.18.0", False), ("v0.17.0", "v0.17.1", False),
                                 ("v0.9.0", "v1.0.0", True), ("v1.0.0", "v0.9.0", True), ("v2.0.0", "v10.0.0", True),
                                 ("v0.08.0", "v0.09.0", False), ("v0.08.1", "v0.08.2", False),
                                 ("v09.1.0", "v10.0.0", True)):
            r = self.bash('semver_break "$1" "$2"', args=(old, new))
            self.assertEqual(r.returncode, 0 if breaks else 1, (old, new, r.stderr))
            self.assertEqual(bool(r.stdout.strip()), breaks, (old, new))

    def test_pin_tags(self):
        r = self.bash("pin_tags", _wf.pin_patch("registry.example/org/widget", "v0.30.0", "v0.31.0"))
        self.assertEqual((r.returncode, r.stdout), (0, "v0.30.0 v0.31.0\n"), r.stderr)
        # Two stacks, one image at two old tags; a second image of the same release: pairs, no duplicates.
        two = (_wf.pin_patch("r/o/a", "v0.29.1", "v0.31.0") + "\n" + _wf.pin_patch("r/o/a", "v0.30.0", "v0.31.0") + "\n"
               + _wf.pin_patch("r/o/b", "v0.30.0", "v0.31.0"))
        self.assertEqual(self.bash("pin_tags", two).stdout, "v0.29.1 v0.31.0\nv0.30.0 v0.31.0\n")
        self.assertEqual(self.bash("pin_tags", "").stdout, "")
        self.assertEqual(self.bash("pin_tags", "@@ -1 +1 @@\n context\n").stdout, "")

    def test_pin_source(self):
        for branch, tag, want in (("pin/widget", "v0.31.0", "widget"), ("pin/gadget-v0.15.0", "v0.15.0", "gadget"),
                                  ("pin/tool", "main-a5372f009378", "tool"),
                                  ("pin/tool-main-67b3c0f41402", "main-67b3c0f41402", "tool"),
                                  ("pin/my-site-v2026.11.21", "v2026.11.21", "my-site"),
                                  ("pin/app-agg", "v1.0.0", "app-agg"),
                                  ("pin/gadget-v0.15.0", "v0.15.1", "gadget-v0.15.0")):   # no guess
            self.assertEqual(self.bash('pin_source "$1" "$2"', args=(branch, tag)).stdout.strip(), want, branch)

    def added_lines(self, td: str, old: str, new: str) -> subprocess.CompletedProcess:
        for name, content in (("old", old), ("new", new)):
            with open(os.path.join(td, name), "w", encoding="utf-8") as fh:
                fh.write(content)
        return self.bash(f'added_lines "{td}/old" "{td}/new"')

    def test_changelog_break_from_real_looking_changelogs(self):
        cl = _wf.changelog
        with tempfile.TemporaryDirectory(prefix="break-cl-") as td:
            # 0.31.0 marks the break, 0.26.3 does not.
            z = self.added_lines(td, cl(_wf.CL_030), cl(_wf.CL_031, _wf.CL_030)).stdout
            self.assertNotIn("## [0.30.0]", z)             # only what the new release adds
            r = self.bash("changelog_break", z)
            self.assertEqual(r.returncode, 0)
            self.assertIn('A breaking release: read "Upgrading from 0.30.x"', r.stdout)
            z = self.added_lines(td, cl(_wf.CL_0262), cl(_wf.CL_0263, _wf.CL_0262)).stdout
            self.assertIn("## [0.26.3]", z)
            self.assertEqual(self.bash("changelog_break", z).returncode, 1)
            # Only "### Fixed" is added; an older section quotes an upgrade note, which is no added line.
            z = self.added_lines(td, cl(_wf.CL_0170), cl(_wf.CL_0180, _wf.CL_0170)).stdout
            self.assertIn("## [0.18.0] — 2026-12-07", z)
            self.assertNotIn("Upgrading from", z)
            self.assertEqual(self.bash("changelog_break", z).returncode, 1, z)
            # A "### Removed" section is a break; "breaking into a second row" is none.
            z = self.added_lines(td, cl(_wf.CL_UI_020), cl(_wf.CL_UI_030, _wf.CL_UI_020)).stdout
            r = self.bash("changelog_break", z)
            self.assertEqual((r.returncode, r.stdout), (0, "### Removed\n"), z)
            self.assertEqual(self.bash("changelog_break", z.replace("### Removed", "### Fixed")).returncode, 1)
            # A heading that an older release already used counts again (`diff`, not "any line the old file has").
            old = cl(_wf.CL_UI_030, _wf.CL_UI_020)
            self.assertIn("\n### Removed\n", old)
            new = old.replace("## [0.3.0]", "## [0.4.0] - 2026-12-08\n\n### Removed\n\n- `legacy` is gone.\n\n## [0.3.0]", 1)
            r = self.added_lines(td, old, new)
            self.assertEqual(self.bash("changelog_break", r.stdout).stdout, "### Removed\n")
            # Equal files: no lines, exit 0; a missing file: an error.
            r = self.added_lines(td, old, old)
            self.assertEqual((r.returncode, r.stdout), (0, ""))
            self.assertNotEqual(self.bash(f'added_lines "{td}/missing" "{td}/old"').returncode, 0)

    def test_changelog_break_marks(self):
        # A heading whose category declares a break, or a migration mark in any line.
        for text, breaks in (("### Removed — Upgrading from 0.30.x\n", True), ("### BREAKING\n", True),
                             ("### Removed\n", True), ("### Entfernt\n", True), ("## Removed\n", True),
                             ("#### Entfernt — zwei Notbehelfe\n", True), ("### **Removed**\n", True),
                             ("### Breaking changes\n", True), ("### Incompatible changes\n", True),
                             ("### Inkompatible Änderungen\n", True), ("### Migration\n", True),
                             ("#### Upgrading from 0.31.x\n", True), ("### Upgrade notes\n", True),
                             ("### Migrationshinweis\n", True), ("### Upgrade-Hinweise\n", True),
                             ("### Geändert — Upgrade-Hinweise\n", True), ("- Upgrade-Hinweis (bricht …)\n", True),
                             ("- see the migration guide\n", True), ("- **Breaking:** the token format\n", True),
                             ("- This is a breaking change.\n", True), ("- Migrationshinweis: Schema neu\n", True),
                             ("## 2026-11-21 — BREAKING: new paths\n", True), ("- BREAKING CHANGE: x\n", True),
                             ("### Fixed\n- a typo\n", False), ("No break of the API\n", False), ("", False),
                             # the word alone or a category word in the wrong place is no declaration
                             ("- the page editor's bar breaking into a second row\n", False),
                             ("### Fixed — Removed dead code\n", False), ("### Behoben — entfernte Dateien\n", False),
                             ("- Removed the old button\n", False), ("Removed\n", False), ("#Removed\n", False),
                             ("####### Removed\n", False), ("### Deprecated\n", False), ("### Upgraded\n", False),
                             ("### Hinzugefügt — Upgrade-Test für die Auth-Datenbank\n", False),
                             ("- database migration of the cache fixed\n", False), ("### Upgradeability\n", False)):
            self.assertEqual(self.bash("changelog_break", text).returncode, 0 if breaks else 1, text)
        # The line goes into a comment: printable, no @mention, at most 160 characters.
        r = self.bash("changelog_break", "**breaking for @someone \x07" + "x" * 300 + "\n")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("@", r.stdout)
        self.assertNotIn("\x07", r.stdout)
        self.assertLessEqual(len(r.stdout.strip()), 160)


class WaitingPeriodHelpersTest(HelperCase):
    """Waiting period without a registry date: `without_date`, `wait_left`, `first_sighting`."""

    def test_without_date_finds_only_foreign_registries(self):
        patch = DISTROLESS_PATCH + HUB_PATCH + (
            "+++ b/compose.yaml\n"
            "+    image: registry.test/x/app:1.2@sha256:" + "3" * 64 + "\n"
            "+  - image: \"localhost:5000/probe/y:1\"\n"
            "+    image: postgres:18.6@sha256:" + "4" * 64 + "\n"
            "+    image: valkey/valkey:9@sha256:" + "6" * 64 + "\n"
            "+FROM ${BASE}\n"
            "-    image: quay.invalid/old/z:1\n")
        r = self.bash("without_date", patch)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split("\n")[:-1], sorted([
            DISTROLESS_IMAGE, "registry.test/x/app:1.2@sha256:" + "3" * 64, "localhost:5000/probe/y:1"]))
        self.assertEqual(self.bash("without_date", HUB_PATCH).stdout, "")

    def test_wait_left(self):
        now = 1795000000
        for seen, days, want in ((now - 86400, "3", str(2 * 86400)), (now - 5 * 86400, "3", "0"),
                                 (now - 3 * 86400, "3", "0"), (now, "0", "0"), (now - 86400, "7", str(6 * 86400))):
            iso = subprocess.run(["date", "-u", "-d", f"@{seen}", "+%Y-%m-%dT%H:%M:%SZ"], capture_output=True,
                                 text=True).stdout.strip()
            r = self.bash('wait_left "$1" "$2" "$3"', args=(iso, days, str(now)))
            self.assertEqual((r.returncode, r.stdout.strip()), (0, want), (iso, days))
        for seen, days in (("", "3"), ("broken", "3"), ("2026-11-23T20:27:21Z", ""), ("2026-11-23T20:27:21Z", "x"),
                           ("2026-13-45T99:00:00Z", "3")):
            self.assertEqual(self.bash('wait_left "$1" "$2" "$3"', args=(seen, days, str(now))).returncode, 1, (seen, days))

    def test_first_sighting(self):
        a, b = "registry.test/valkey/valkey:9.2.1-alpine@sha256:" + "3" * 64, "registry.test/x/app:1.2"
        lines = ("2026-12-01T05:26:30Z " + a + "\n2026-11-29T13:38:01Z " + a + "\n2026-11-30T20:56:54Z " + a + "\n"
                 "2026-11-30T20:56:54Z " + b + "\n2026-12-01T05:26:30Z " + b + "\n")
        for images, want in (((a,), "2026-11-29T13:38:01Z"), ((b,), "2026-11-30T20:56:54Z"),
                             ((a, b), "2026-11-30T20:56:54Z")):    # the image seen last sets the clock
            r = self.bash('first_sighting "$@"', lines, args=images)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, want), (images, r.stderr))
        # Another digest or tag is another image; a line without the UTC form does not count.
        r = self.bash('first_sighting "$@"', "2026-11-01T00:00:00Z " + a.replace("3" * 64, "4" * 64) + "\n"
                      "2026-11-02T00:00:00Z registry.test/valkey/valkey:9.2.0-alpine@sha256:" + "3" * 64 + "\n"
                      "2026-11-03T00:00:00+01:00 " + a + "\nbroken " + a + "\n2026-11-30T20:56:54Z " + a + "\n", args=(a,))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "2026-11-30T20:56:54Z"), r.stderr)
        for images, stdin in (((a,), ""), ((a, b), "2026-11-30T20:56:54Z " + a + "\n"), ((), "2026-11-30T20:56:54Z " + a)):
            self.assertEqual(self.bash('first_sighting "$@"', stdin, args=images).returncode, 1, images)


if __name__ == "__main__":
    unittest.main()
