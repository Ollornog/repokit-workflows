#!/usr/bin/env python3
"""The decision of .github/workflows/auto-merge.yml, end to end, and the shape of its jobs.

The `check` step of job `decide` is cut out of the workflow file and runs in real bash against a `gh` stand-in that
serves fixtures (no network). The write job `act`, `confirm-merged` and `delete-branch` are tested as text (rights,
conditions, the exact commands) and, where they hold a script, in bash. The values the wrapper passes as inputs are set
as the environment variables of the step (REQUIRED_WORKFLOWS, AUTO_ECOSYSTEMS, ..., WORKFLOWS_REPO, APP_LOGIN).
Time enters only through parameters or with margins of hours.

Run from the repository root: `python3 tests/test_decide.py`.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _wf  # noqa: E402
from _wf import APP, ENGLISH, GERMAN, HEAD, NOREPLY, Sandbox  # noqa: E402

TEXT = _wf.text()
SCRIPT = _wf.check_script(TEXT)
HELPERS = _wf.helpers(TEXT)
JOBS = _wf.jobs(TEXT)
REPO = "O/repo"
DBY = "version: 2\nupdates:\n  - package-ecosystem: pip\n    directory: /\n"
LOOP_FROM = "for wf in $REQUIRED_WORKFLOWS; do\n  L="     # first lines of the loop over the required workflows


def b64(s: str) -> str:
    return base64.b64encode(s.encode()).decode()


def good_compare(author: str, head: str = HEAD) -> dict:
    return {"status": "ahead", "ahead_by": 1, "behind_by": 0, "commits": [
        {"sha": head, "author": {"login": author}, "commit": {
            "author": {"email": NOREPLY}, "committer": {"email": "noreply@github.com"}, "message": "x: y\n\nbody"}}]}


def run_check(*, author="octo", branch="doku/x", base="main", private=True, draft=False, assoc="OWNER", files=None,
              commits=None, comments=None, ci="success", ci_status="completed", merge="CLEAN", compare=None, dby=DBY,
              open_prs=None, fixtures=None, env=None, yq=None, expect_rc=0, repo=REPO, pr=7, head=HEAD,
              script=None, state="open") -> dict:
    """One run of the `check` step. compare: None = a clean one-commit compare, False = the API fails, else a dict.
    Returns the step outputs plus `log` (stdout and stderr), `summary` and `calls` (every gh call)."""
    sb = Sandbox("check-")
    try:
        sb.fixture(f"repos/{repo}/commits/{head}/pulls", [{"number": pr}])
        sb.fixture(f"repos/{repo}/pulls/{pr}", {
            "user": {"login": author}, "head": {"ref": branch, "sha": head, "repo": {"full_name": repo}},
            "base": {"ref": base, "repo": {"full_name": repo, "private": private}}, "state": state, "draft": draft,
            "author_association": assoc})
        if files is None:
            files = [{"status": "modified", "filename": "README.md", "patch": ENGLISH}]
        sb.fixture(f"repos/{repo}/pulls/{pr}/files", files)
        sb.fixture(f"repos/{repo}/pulls/{pr}/commits", commits if commits is not None else [{"author": {"login": author}}])
        sb.fixture(f"repos/{repo}/issues/{pr}/comments", comments or [])
        sb.fixture(f"repos/{repo}/pulls?state=open&per_page=100", open_prs or [])
        sb.fixture(f"repos/{repo}/contents/.github/dependabot.yml", {"content": b64(dby)})
        if compare is None:
            compare = good_compare(author, head)
        if compare is not False:
            sb.fixture(f"repos/{repo}/compare/{base}...{head}", compare)
        sb.fixture(f"repos/{repo}/actions/runs", {"workflow_runs": [
            {"path": f".github/workflows/{wf}", "created_at": "2026-11-25T00:00:00Z", "status": ci_status,
             "conclusion": ci} for wf in ("ci.yml", "release.yml")]})
        with open(os.path.join(sb.fx, "prview.json"), "w", encoding="utf-8") as fh:
            json.dump({"state": "OPEN", "headRefOid": head, "mergeStateStatus": merge, "statusCheckRollup": []}, fh)
        for path, data in (fixtures or {}).items():
            sb.fixture(path, data)
        if yq is not None:
            sb.yq(yq)
        run_env = sb.env(**{"REPO": repo, "HEAD_SHA": head, **(env or {})})
        p = sb.run(script or SCRIPT, run_env)
        if p.returncode != expect_rc:
            raise AssertionError(f"exit {p.returncode}, wanted {expect_rc}\n{p.stdout}{p.stderr}")
        out = sb.outputs()
        out["log"] = p.stdout + p.stderr
        out["summary"] = sb.read("summary")
        out["calls"] = sb.read("calls")
        out["rc"] = str(p.returncode)
        return out
    finally:
        sb.cleanup()


class CheckCase(unittest.TestCase):
    def assertAction(self, out: dict, action: str, reason: str | None = None):
        self.assertEqual(out.get("action", ""), action, out["log"])
        if reason is not None:
            self.assertEqual(out.get("reason", ""), reason, out["log"])


# ---------------------------------------------------------------------------------------------------------------
# docs fast lane
# ---------------------------------------------------------------------------------------------------------------
class DocsFastLaneTest(CheckCase):
    """Docs PRs: author with write access, only docs, language rule, drafts and the switch `docs_pr: off`."""

    def test_pure_docs_pr_merges(self):
        self.assertAction(run_check(), "merge")
        self.assertAction(run_check(branch="docs/x"), "merge")
        self.assertAction(run_check(branch="backlog", files=[
            {"status": "added", "filename": "backlog/T-9-x.md", "patch": ENGLISH},
            {"status": "modified", "filename": "docs/a.md", "patch": ENGLISH},
            {"status": "removed", "filename": "docs/old.md"}]), "merge")
        # The German translation may be German.
        self.assertAction(run_check(files=[{"status": "modified", "filename": "README.de.md", "patch": GERMAN},
                                           {"status": "modified", "filename": "README.md", "patch": ENGLISH}]), "merge")

    def test_code_in_a_docs_pr_does_not_merge(self):
        for f in ("scripts/check.sh", ".github/workflows/ci.yml", "SKILL.md", "templates/x.md", "tests/x/README.md"):
            out = run_check(files=[{"status": "modified", "filename": "README.md", "patch": ENGLISH},
                                   {"status": "modified", "filename": f, "patch": ENGLISH}])
            self.assertAction(out, "comment")
            self.assertIn(f"docs branch doku/x changes more than docs ({f})", out["reason"], f)
        out = run_check(files=[{"status": "renamed", "filename": "docs/a.md", "previous_filename": "roles/x/a.md",
                                "patch": ENGLISH}])
        self.assertAction(out, "comment")
        self.assertIn("roles/x/a.md", out["reason"])

    def test_language_rule(self):
        out = run_check(files=[{"status": "modified", "filename": "docs/a.md", "patch": GERMAN}])
        self.assertAction(out, "comment")
        self.assertIn("language rule: docs/a.md", out["reason"])
        # No readable diff (too large for the API): no auto-merge.
        out = run_check(files=[{"status": "modified", "filename": "docs/a.md"}])
        self.assertAction(out, "comment")
        self.assertIn("not readable", out["reason"])

    def test_german_docs_with_the_switch(self):
        """`docs_language: de` lets a German docs PR merge; without it, or with another value, it does not."""
        german = [{"status": "modified", "filename": "README.md", "patch": GERMAN},
                  {"status": "added", "filename": "docs/new.md", "patch": GERMAN},
                  {"status": "modified", "filename": "CHANGELOG.md", "patch": GERMAN}]
        self.assertAction(run_check(files=german, env={"DOCS_LANGUAGE": "de"}), "merge")
        out = run_check(files=german)
        self.assertAction(out, "comment")
        self.assertIn("language rule: README.md", out["reason"])
        # "en" is no valid value of the input: the wrapper is wrong, the step stops.
        out = run_check(files=german, env={"DOCS_LANGUAGE": "en"}, expect_rc=1)
        self.assertIn("docs_language: only de", out["log"])
        # The backlog stays English even with the switch.
        out = run_check(branch="backlog", env={"DOCS_LANGUAGE": "de"}, files=[
            {"status": "modified", "filename": "docs/a.md", "patch": GERMAN},
            {"status": "added", "filename": "backlog/T-9-x.md", "patch": GERMAN}])
        self.assertAction(out, "comment")
        self.assertIn("language rule: backlog/T-9-x.md", out["reason"])
        # The switch frees the language only: code in the PR still blocks, an unreadable backlog diff too.
        out = run_check(env={"DOCS_LANGUAGE": "de"}, files=[
            {"status": "modified", "filename": "docs/a.md", "patch": GERMAN},
            {"status": "modified", "filename": "scripts/check.sh", "patch": ENGLISH}])
        self.assertAction(out, "comment")
        self.assertIn("changes more than docs (scripts/check.sh)", out["reason"])
        out = run_check(env={"DOCS_LANGUAGE": "de"}, files=[{"status": "modified", "filename": "backlog/T-1.md"}])
        self.assertAction(out, "comment")
        self.assertIn("not readable", out["reason"])

    def test_draft_foreign_author_and_switched_off(self):
        self.assertAction(run_check(draft=True), "nothing", "draft, no auto-merge")
        # A draft is a hold by a human, for every kind of PR: a Dependabot PR stands in for all of them.
        self.assertAction(run_check(draft=True, author="dependabot[bot]", branch="dependabot/pip/x"), "nothing",
                          "draft, no auto-merge")
        out = run_check(assoc="CONTRIBUTOR")
        self.assertAction(out, "comment")
        self.assertIn("without write access", out["reason"])
        self.assertAction(run_check(env={"DOCS_PR": "off"}), "nothing")
        self.assertAction(run_check(branch="feat/x"), "nothing")

    def test_docs_pr_waits_for_green(self):
        self.assertAction(run_check(ci_status="in_progress"), "nothing", "waits for ci.yml")
        out = run_check(ci="failure")
        self.assertAction(out, "comment")
        self.assertIn("required workflow ci.yml is red", out["reason"])
        self.assertAction(run_check(merge="DIRTY"), "nothing", "conflict — bring the branch up to main")


# ---------------------------------------------------------------------------------------------------------------
# input checks and origin
# ---------------------------------------------------------------------------------------------------------------
class OriginAndInputsTest(CheckCase):
    def test_a_wrong_wrapper_stops_the_step_before_any_api_call(self):
        for env, text in (({"REQUIRED_WORKFLOWS": "ci.yml; rm"}, "required_workflows: ci.yml;"),
                          ({"REQUIRED_WORKFLOWS": ""}, "required_workflows is empty"),
                          ({"DOCS_PR": "on"}, "docs_pr: only off"), ({"APP_PR": "all"}, "app_pr: only release or pin")):
            out = run_check(env=env, expect_rc=1)
            self.assertIn("wrong input of the wrapper", out["log"])
            self.assertIn(text, out["log"])
            self.assertEqual(out["calls"], "", "no gh call before the inputs are checked")
            self.assertNotIn("action", out)

    def test_no_valid_head_ends_quietly(self):
        out = run_check(env={"HEAD_SHA": "main"}, head=HEAD)
        self.assertAction(out, "nothing", "no valid head")
        self.assertEqual(out["calls"], "")

    def test_state_and_head_checks(self):
        self.assertAction(run_check(state="closed"), "nothing", "PR not open")
        out = run_check(env={"HEAD_SHA": "b" * 40}, head="b" * 40, fixtures={
            f"repos/{REPO}/pulls/7": {"user": {"login": "octo"}, "head": {"ref": "doku/x", "sha": HEAD,
                                                                           "repo": {"full_name": REPO}},
                                      "base": {"ref": "main", "repo": {"full_name": REPO, "private": True}},
                                      "state": "open", "draft": False, "author_association": "OWNER"}})
        self.assertAction(out, "nothing", "head moved since the run")

    def test_fork_stops_with_an_error(self):
        out = run_check(expect_rc=1, fixtures={
            f"repos/{REPO}/pulls/7": {"user": {"login": "octo"}, "head": {"ref": "doku/x", "sha": HEAD,
                                                                           "repo": {"full_name": "fork/repo"}},
                                      "base": {"ref": "main", "repo": {"full_name": REPO, "private": True}},
                                      "state": "open", "draft": False, "author_association": "OWNER"}})
        self.assertIn("fork, stop", out["log"])

    def test_foreign_author_is_no_case(self):
        out = run_check(author="stranger", branch="fix/x")
        self.assertAction(out, "nothing")
        self.assertIn("author is not Dependabot", out["reason"])


# ---------------------------------------------------------------------------------------------------------------
# bump of the shared workflows
# ---------------------------------------------------------------------------------------------------------------
BUMP_NAME = "Ollornog/repokit-workflows/.github/workflows/auto-merge.yml"


def dependabot_commit(*names: str, update_type: str = "version-update:semver-patch") -> list[dict]:
    body = "".join(f"- dependency-name: {n}\n  dependency-version: 2.0.0\n  update-type: {update_type}\n" for n in names)
    return [{"author": {"login": "dependabot[bot]"}, "commit": {"message": f"Bump x\n\n---\nupdated-dependencies:\n{body}"}}]


class BumpOfTheSharedWorkflowsTest(CheckCase):
    ENV = {"WORKFLOWS_REPO": "Ollornog/repokit-workflows", "AUTO_ECOSYSTEMS": "github_actions pip"}
    GA_YQ = {"updates": [{"package-ecosystem": "github-actions", "directory": "/"}]}
    GA_DBY = "version: 2\nupdates:\n  - package-ecosystem: github-actions\n    directory: /\n"

    def bump(self, names=(BUMP_NAME,), env=None, comments=None):
        return run_check(author="dependabot[bot]", branch="dependabot/github_actions/x-2.0.0", commits=dependabot_commit(*names),
                         env={**self.ENV, **(env or {})}, comments=comments, yq=self.GA_YQ, dby=self.GA_DBY)

    def test_a_bump_of_the_workflow_file_is_accompanied_not_merged(self):
        out = self.bump()
        self.assertAction(out, "comment")
        self.assertIn("bump of the shared workflows", out["reason"])
        self.assertIn("Ollornog/repokit-workflows", out["reason"])
        self.assertEqual(out["merge_way"], "squash")
        self.assertNotIn("merge way:", out["log"], "no merge way is decided for a PR that is never merged")

    def test_a_bump_of_the_repository_itself_counts_too(self):
        self.assertAction(self.bump(names=("Ollornog/repokit-workflows",)), "comment")
        self.assertAction(self.bump(names=("actions/checkout", BUMP_NAME)), "comment")

    def test_said_once(self):
        reason = self.bump()["reason"]
        said = [{"user": {"login": "github-actions[bot]"},
                 "body": f"⚠️ Not merged automatically: {reason}. Please review and merge by hand."}]
        out = self.bump(comments=said)
        self.assertAction(out, "nothing")
        self.assertIn("already commented", out["reason"])
        # A comment by someone else is no answer.
        other = [{"user": {"login": "octo"}, "body": said[0]["body"]}]
        self.assertAction(self.bump(comments=other), "comment")

    def test_the_bump_is_found_before_the_ecosystem_check(self):
        out = self.bump(env={"AUTO_ECOSYSTEMS": "pip"})
        self.assertAction(out, "comment")
        self.assertIn("bump of the shared workflows", out["reason"])

    def test_other_names_and_a_longer_name_are_no_bump(self):
        for names in (("actions/checkout",), ("Ollornog/repokit-workflows-other/.github/workflows/auto-merge.yml",),
                      ("someone/repokit-workflows/.github/workflows/auto-merge.yml",)):
            out = run_check(author="dependabot[bot]", branch="dependabot/pip/requests-2.0.0",
                            commits=dependabot_commit(*names), env=self.ENV)
            self.assertAction(out, "merge", None)
            self.assertNotIn("bump of the shared workflows", out.get("reason", ""), names)

    def test_without_workflows_repo_nothing_counts_as_a_bump(self):
        out = run_check(author="dependabot[bot]", branch="dependabot/pip/requests-2.0.0",
                        commits=dependabot_commit(BUMP_NAME), env={**self.ENV, "WORKFLOWS_REPO": ""})
        self.assertAction(out, "merge")


OLD_PIN = "1" * 40
NEW_PIN = "2" * 40
WF_REPO = "Ollornog/repokit-workflows"


def pin_patch(old: str = "v1.4.0", new: str = "v1.5.0", old_sha: str = OLD_PIN, new_sha: str = NEW_PIN,
              files=("auto-merge.yml", "repeat-gate.yml")) -> str:
    """A Dependabot diff of the shared-workflow pins, the exact form it writes (`@<sha>  # vX.Y.Z`)."""
    out = "@@ -40,7 +40,7 @@ jobs:\n       pull-requests: write\n"
    for f in files:
        out += (f"-    uses: {WF_REPO}/.github/workflows/{f}@{old_sha}  # {old}\n"
                f"+    uses: {WF_REPO}/.github/workflows/{f}@{new_sha}  # {new}\n")
    return out + "     with:\n"


class MinorBumpOfTheSharedWorkflowsTest(CheckCase):
    """PO 2026-12-14: a minor or patch step of the shared workflows merges like any green bump; a major step and
    anything unclear (no update type, no version comment, a commit that is not the tag) stay accompanied."""

    ENV = {"WORKFLOWS_REPO": WF_REPO, "AUTO_ECOSYSTEMS": "github_actions pip"}
    GA_YQ = {"updates": [{"package-ecosystem": "github-actions", "directory": "/"}]}
    GA_DBY = "version: 2\nupdates:\n  - package-ecosystem: github-actions\n    directory: /\n"
    NAMES = (BUMP_NAME, f"{WF_REPO}/.github/workflows/repeat-gate.yml")

    def bump(self, update_type="version-update:semver-minor", patch=None, tag="v1.5.0", tag_sha=NEW_PIN,
             names=NAMES, commits=None, files=None, env=None):
        fixtures = {f"repos/{REPO}/contents/.github/workflows/ci.yml?ref={HEAD}": {"content": b64("x: 1\n")},
                    f"repos/{REPO}/contents/.github/workflows/release.yml?ref={HEAD}": {"content": b64("x: 1\n")}}
        if tag is not None:
            fixtures[f"repos/{WF_REPO}/commits/refs/tags/{tag}"] = {"sha": tag_sha}
        if files is None:
            files = [{"status": "modified", "filename": ".github/workflows/dependabot-auto-merge.yml",
                      "patch": pin_patch() if patch is None else patch}]
        return run_check(author="dependabot[bot]", branch="dependabot/github_actions/repokit-workflows-abc",
                         commits=commits if commits is not None else dependabot_commit(*names, update_type=update_type),
                         files=files, env={**self.ENV, **(env or {})}, yq=self.GA_YQ, dby=self.GA_DBY,
                         fixtures=fixtures)

    def assertAccompanied(self, out: dict, why: str):
        self.assertAction(out, "comment")
        self.assertIn(f"bump of the shared workflows ({WF_REPO}): accompanied (", out["reason"])
        self.assertIn(why, out["reason"])

    def test_a_minor_step_merges(self):
        out = self.bump()
        self.assertAction(out, "merge")
        self.assertIn(f"bump of the shared workflows ({WF_REPO}): v1.4.0 → v1.5.0 (tag = {NEW_PIN}), minor or patch",
                      out["log"])
        self.assertIn(f'action "{BUMP_NAME}": the shared workflows, a minor or patch step', out["log"])
        self.assertIn(f"repos/{WF_REPO}/commits/refs/tags/v1.5.0", out["calls"])

    def test_a_patch_step_merges(self):
        out = self.bump(update_type="version-update:semver-patch", patch=pin_patch(new="v1.4.1"), tag="v1.4.1")
        self.assertAction(out, "merge")
        self.assertIn("v1.4.0 → v1.4.1", out["log"])
        # Several old versions (one wrapper lagged behind) raised to one new minor: still a minor step.
        patch = pin_patch(files=("auto-merge.yml",)) + pin_patch(old="v1.2.0", files=("repeat-gate.yml",))
        out = self.bump(patch=patch)
        self.assertAction(out, "merge")
        self.assertIn("v1.2.0 v1.4.0 → v1.5.0", out["log"])

    def test_a_major_step_is_accompanied(self):
        out = self.bump(update_type="version-update:semver-major", patch=pin_patch(new="v2.0.0"), tag="v2.0.0")
        self.assertAccompanied(out, "update type version-update:semver-major")
        # Dependabot's metadata can be stale (it kept "1.2.0" after a recreate to 1.4.0): the diff decides too.
        out = self.bump(update_type="version-update:semver-minor", patch=pin_patch(new="v2.0.0"), tag="v2.0.0")
        self.assertAccompanied(out, "major step v1.4.0 → v2.0.0")
        # One major entry among minor ones holds the whole PR.
        commits = dependabot_commit(BUMP_NAME, update_type="version-update:semver-minor")
        commits += dependabot_commit(f"{WF_REPO}/.github/workflows/repeat-gate.yml",
                                     update_type="version-update:semver-major")
        self.assertAccompanied(self.bump(commits=commits), "update type version-update:semver-major")

    def test_an_unclear_version_is_accompanied(self):
        # No update type in Dependabot's metadata.
        commits = [{"author": {"login": "dependabot[bot]"}, "commit": {"message": f"Bump x\n\n---\nupdated-dependencies:\n"
                    f"- dependency-name: {BUMP_NAME}\n  dependency-version: 1.5.0\n...\n"}}]
        self.assertAccompanied(self.bump(commits=commits), "update type unknown")
        # A pin without version comment.
        patch = pin_patch().replace("  # v1.5.0", "")
        self.assertAccompanied(self.bump(patch=patch), "pin line without commit and version")
        # A commit without that tag (the API answers 422), and a tag that points elsewhere.
        self.assertAccompanied(self.bump(tag=None), f"the new pin {NEW_PIN} is not the commit of the tag v1.5.0")
        self.assertAccompanied(self.bump(tag_sha="3" * 40), f"the new pin {NEW_PIN} is not the commit of the tag v1.5.0")
        # Not readable from the diff at all (no pin lines, a file without patch).
        self.assertAccompanied(self.bump(patch="@@ -1 +1 @@\n-a\n+b\n"), "no new pin in the diff")
        files = [{"status": "modified", "filename": ".github/workflows/dependabot-auto-merge.yml"}]
        self.assertAccompanied(self.bump(files=files), "no patch: .github/workflows/dependabot-auto-merge.yml")

    def test_no_step_up_or_a_split_is_accompanied(self):
        self.assertAccompanied(self.bump(patch=pin_patch(old="v1.5.0")), "no step up (v1.5.0 → v1.5.0)")
        self.assertAccompanied(self.bump(patch=pin_patch(old="v1.6.0")), "no step up (v1.6.0 → v1.5.0)")
        split = pin_patch(files=("auto-merge.yml",)) + pin_patch(new="v1.4.1", new_sha="4" * 40, files=("repeat-gate.yml",))
        self.assertAccompanied(self.bump(patch=split), "the new pins differ")
        zero = pin_patch(old="v0.4.0", new="v0.5.0")
        self.assertAccompanied(self.bump(patch=zero, tag="v0.5.0"), "v0.5.0 is a 0.x version")

    def test_other_actions_in_the_same_pr_follow_their_own_rule(self):
        names = (*self.NAMES, "actions/checkout")
        out = self.bump(names=names)
        self.assertAction(out, "comment", 'action "actions/checkout" runs in no required workflow on the PR')
        out = self.bump(names=names, env={"POST_MERGE_VERIFIED": "actions/checkout"})
        self.assertAction(out, "merge")

    def test_the_minor_rule_does_not_lift_the_other_checks(self):
        # Ecosystem not verified by a required check: held as for any bump.
        out = self.bump(env={"AUTO_ECOSYSTEMS": "pip"})
        self.assertAction(out, "comment", 'no required check verifies "github_actions"')
        # A foreign commit on the branch: held as for any bump.
        commits = dependabot_commit(*self.NAMES, update_type="version-update:semver-minor")
        commits.append({"author": {"login": "octo"}, "commit": {"message": "sneak"}})
        out = self.bump(commits=commits)
        self.assertAction(out, "comment", "commits that do not come from Dependabot")


# ---------------------------------------------------------------------------------------------------------------
# Dependabot PRs
# ---------------------------------------------------------------------------------------------------------------
DB_COMMIT = {"sha": "d" * 40, "author": {"login": "dependabot[bot]"}, "parents": [{"sha": "c" * 40}],
             "commit": {"message": "Bump requests from 2.32.5 to 2.32.6\n\n---\nupdated-dependencies:\n"
                        "- dependency-name: requests\n  update-type: version-update:semver-patch\n"}}
BASE_SHA = "b" * 40


def catch_up(**change) -> dict:
    c = {"sha": "e" * 40, "author": {"login": APP}, "parents": [{"sha": "d" * 40}, {"sha": BASE_SHA}],
         "commit": {"message": "Merge main into dependabot/pip/requests-2.32.6 [dependabot skip]"}}
    c.update(change)
    return c


class DependabotTest(CheckCase):
    BRANCH = "dependabot/pip/requests-2.32.6"

    def run_db(self, commits, status="ahead", **kw):
        fixtures = {f"repos/{REPO}/compare/{BASE_SHA}...main": {"status": status}}
        fixtures.update(kw.pop("fixtures", {}))
        kw.setdefault("branch", self.BRANCH)
        return run_check(author="dependabot[bot]", commits=commits, fixtures=fixtures, **kw)

    def test_a_major_merges_as_before(self):
        """The break check is only for pin PRs of the app; a Dependabot major merges (the update type only goes to the log)."""
        out = self.run_db(dependabot_commit("requests", update_type="version-update:semver-major"),
                          branch="dependabot/pip/requests-3.0.0")
        self.assertAction(out, "merge", "")
        self.assertIn("update-type: version-update:semver-major", out["log"])
        self.assertIn('if [ "$KIND" = pin ] && [ -n "${PATCHES:-}" ]; then\n  BREAK="$(check_break)"', SCRIPT)

    def test_the_catch_up_of_the_app_is_no_foreign_commit(self):
        """The app's merge commit of the base (author the app, two parents, `[dependabot skip]`, second parent on the
        base) passes the check for foreign commits; everything else that is not Dependabot's still holds the PR."""
        out = self.run_db([DB_COMMIT, catch_up()])
        self.assertAction(out, "merge", "")
        for status in ("identical", "ahead"):
            self.assertAction(self.run_db([DB_COMMIT, catch_up()], status=status), "merge")
        # The case of the mark does not matter.
        self.assertAction(self.run_db([DB_COMMIT, catch_up(commit={"message": "Merge main [Dependabot Skip]"})]), "merge")
        foreign = "commits that do not come from Dependabot"
        cases = {
            "human merge commit": catch_up(author={"login": "octo"}),
            "app commit without the mark": catch_up(commit={"message": "Merge main into x"}),
            "app commit with one parent": catch_up(parents=[{"sha": "d" * 40}]),
            "app commit with three parents": catch_up(parents=[{"sha": "d" * 40}, {"sha": BASE_SHA}, {"sha": "f" * 40}]),
            "mark of another bot": catch_up(commit={"message": "Merge main [skip ci]"}),
            "no author": catch_up(author=None),
        }
        for name, c in cases.items():
            with self.subTest(name):
                self.assertAction(self.run_db([DB_COMMIT, c]), "comment", foreign)
        # The second parent is not on the base: the merge brings in more than the base.
        for status in ("behind", "diverged"):
            out = self.run_db([DB_COMMIT, catch_up()], status=status)
            self.assertAction(out, "comment")
            self.assertIn("the app's catch-up brings more than main", out["reason"], status)
        # An unreadable compare (no fixture, an API error): never through.
        out = run_check(author="dependabot[bot]", branch=self.BRANCH, commits=[DB_COMMIT, catch_up()])
        self.assertAction(out, "comment")
        # A second parent that is no SHA.
        out = self.run_db([DB_COMMIT, catch_up(parents=[{"sha": "d" * 40}, {"sha": "main"}])])
        self.assertAction(out, "comment", foreign)

    def test_bring_up_names_base_and_branch(self):
        """BEHIND with the app: `act` gets base and head branch for the merge commit."""
        out = self.run_db([DB_COMMIT], merge="BEHIND")
        self.assertEqual((out["action"], out["reason"], out["base"], out["branch"]),
                         ("update", "branch outdated", "main", self.BRANCH), out["log"])
        out = self.run_db([DB_COMMIT], merge="BEHIND", env={"WITH_APP": "false"})
        self.assertEqual((out["action"], out["base"], out["branch"]), ("nothing", "", ""), out["log"])
        self.assertIn("without the app nobody brings it up", out["reason"])

    def test_red_on_an_outdated_base_is_brought_up_with_the_app(self):
        behind = good_compare("dependabot[bot]")
        behind["behind_by"] = 3
        out = self.run_db([DB_COMMIT], ci="failure", compare=behind)
        self.assertEqual((out["action"], out["base"], out["branch"]), ("update", "main", self.BRANCH), out["log"])
        self.assertIn("required workflow ci.yml is red (failure) on an outdated base (3 commits behind main)", out["reason"])
        out = self.run_db([DB_COMMIT], ci="failure", compare=behind, env={"WITH_APP": "false"})
        self.assertAction(out, "comment")
        self.assertIn("@dependabot rebase", out["reason"])
        out = self.run_db([DB_COMMIT], ci="failure")
        self.assertAction(out, "comment")
        self.assertNotIn("outdated base", out["reason"])

    def test_a_red_head_that_is_a_young_catch_up_waits_for_the_next_one(self):
        """TinySesam #667: seven catch-ups in three hours, each a full CI run, while the base moved faster than the CI.
        A red head that is the app's own catch-up of the last 3 h is not brought up again; the six-hourly run does."""
        behind = good_compare("dependabot[bot]")
        behind["behind_by"] = 3

        def head_commit(age_s: int, author: str = APP, parents: int = 2) -> dict:
            when = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=age_s)
            return {f"repos/{REPO}/commits/{HEAD}": {
                "author": {"login": author}, "parents": [{"sha": "d" * 40}, {"sha": BASE_SHA}][:parents],
                "commit": {"message": "Merge main into dependabot/pip/requests-2.32.6 [dependabot skip]",
                           "committer": {"date": when.strftime("%Y-%m-%dT%H:%M:%SZ")}}}}

        out = self.run_db([DB_COMMIT, catch_up()], ci="failure", compare=behind, fixtures=head_commit(1800))
        self.assertAction(out, "nothing")
        self.assertIn("the head is the app's catch-up of the last 3 h", out["reason"])
        self.assertEqual((out.get("base", ""), out.get("branch", "")), ("", ""), out["log"])
        # The window is three hours: an older catch-up, a Dependabot head, another author and a commit that is no
        # merge are brought up as before.
        for name, fixture in (("older than 3 h", head_commit(3 * 3600 + 600)), ("not a merge", head_commit(600, parents=1)),
                              ("another author", head_commit(600, author="dependabot[bot]")), ("unreadable", {})):
            with self.subTest(name):
                out = self.run_db([DB_COMMIT, catch_up()], ci="failure", compare=behind, fixtures=fixture)
                self.assertEqual((out["action"], out["base"], out["branch"]), ("update", "main", self.BRANCH), out["log"])
        # Only red: a green head that is behind is brought up as before, young catch-up or not.
        out = self.run_db([DB_COMMIT, catch_up()], merge="BEHIND", fixtures=head_commit(60))
        self.assertEqual((out["action"], out["reason"]), ("update", "branch outdated"), out["log"])

    def test_a_green_head_behind_the_base_is_brought_up_not_squashed(self):
        """2026-12-14: without strict branch protection GitHub shows a head behind the base as CLEAN, and the squash put a
        tree on the base that no PR run checked (each bot merge ran the whole CI on the default branch). With the app a
        Dependabot head is brought up first; the app's young catch-up waits for the six-hourly run instead."""
        behind = good_compare("dependabot[bot]")
        behind["behind_by"] = 2
        out = self.run_db([DB_COMMIT], compare=behind)
        self.assertEqual((out["action"], out["base"], out["branch"]), ("update", "main", self.BRANCH), out["log"])
        self.assertIn("green, but 2 commits behind main — brought up", out["reason"])
        self.assertIn("merge way: squash: 2 commits behind the base", out["log"])
        # The app's own catch-up of the last 3 h: no second catch-up, no squash.
        when = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        young = {f"repos/{REPO}/commits/{HEAD}": {
            "author": {"login": APP}, "parents": [{"sha": "d" * 40}, {"sha": BASE_SHA}],
            "commit": {"message": "Merge main into x [dependabot skip]", "committer": {"date": when}}}}
        out = self.run_db([DB_COMMIT, catch_up()], compare=behind, fixtures=young)
        self.assertAction(out, "nothing")
        self.assertIn("green, but 2 commits behind main, and the head is the app's catch-up of the last 3 h", out["reason"])
        self.assertEqual((out.get("base", ""), out.get("branch", "")), ("", ""), out["log"])
        # An unreadable head commit is no young catch-up: brought up.
        out = self.run_db([DB_COMMIT, catch_up()], compare=behind)
        self.assertAction(out, "update")
        # Squash as before: without the app, no number of commits behind, not behind (a catch-up head two commits ahead,
        # whose squash carries exactly the checked tree), another kind of PR.
        out = self.run_db([DB_COMMIT], compare=behind, env={"WITH_APP": "false"})
        self.assertEqual((out["action"], out["merge_way"]), ("merge", "squash"), out["log"])
        out = self.run_db([DB_COMMIT], compare=False)
        self.assertEqual((out["action"], out["merge_way"]), ("merge", "squash"), out["log"])
        ahead2 = good_compare("dependabot[bot]")
        ahead2["ahead_by"] = 2
        out = self.run_db([DB_COMMIT, catch_up()], compare=ahead2, fixtures=young)
        self.assertEqual((out["action"], out["merge_way"]), ("merge", "squash"), out["log"])
        self.assertIn("2 commits ahead of the base", out["log"])
        out = run_check(compare={**behind, "commits": good_compare("octo")["commits"]})
        self.assertEqual((out["action"], out["merge_way"]), ("merge", "squash"), out["log"])
        self.assertIn('if [ "$MERGE_WAY" != ff ] && green_behind; then on_green_behind; exit 0; fi', SCRIPT)

    def test_the_ecosystem_must_be_verified_by_a_required_check(self):
        out = self.run_db(dependabot_commit("requests"), env={"AUTO_ECOSYSTEMS": "github_actions"})
        self.assertAction(out, "comment", 'no required check verifies "pip"')

    def test_the_image_dispatches_the_release_automation(self):
        files = [{"status": "modified", "filename": "requirements.txt"}]
        out = self.run_db(dependabot_commit("requests"), files=files, env={"IMAGE_PATHS": "Dockerfile requirements*.txt"})
        self.assertEqual((out["action"], out["follow_up"]), ("merge", "vorbereiten"), out["log"])
        out = self.run_db(dependabot_commit("requests"), files=[{"status": "modified", "filename": "docs/a.md"}],
                          env={"IMAGE_PATHS": "Dockerfile requirements*.txt"})
        self.assertEqual((out["action"], out["follow_up"]), ("merge", ""), out["log"])

    def test_orphaned_branches_are_not_merged(self):
        gave_up = [{"user": {"login": "dependabot[bot]"}, "body": "The dependabot.yml entry that created this PR has been "
                    "deleted so this PR can't be rebased. Please close the PR."}]
        out = self.run_db(dependabot_commit("requests"), comments=gave_up)
        self.assertAction(out, "comment")
        self.assertIn("orphaned: Dependabot no longer maintains this PR", out["reason"])
        out = self.run_db(dependabot_commit("requests"), yq={"updates": [{"package-ecosystem": "uv", "directory": "/"}]},
                          dby="version: 2\nupdates:\n  - package-ecosystem: uv\n    directory: /\n")
        self.assertAction(out, "comment")
        self.assertIn("orphaned: no entry in .github/dependabot.yml on main creates the branch", out["reason"])

    def test_actions_only_with_every_updated_action_in_a_required_workflow(self):
        ga_dby = "version: 2\nupdates:\n  - package-ecosystem: github-actions\n    directory: /\n"
        # yq is a stand-in that prints one JSON document: the dependabot.yml; the workflows are then read with the same
        # document and no `uses`, so no updated action is found in a required workflow.
        out = run_check(author="dependabot[bot]", branch="dependabot/github_actions/actions/checkout-7.0.1",
                        commits=dependabot_commit("actions/checkout"), dby=ga_dby,
                        yq={"updates": [{"package-ecosystem": "github-actions", "directory": "/"}]},
                        fixtures={f"repos/{REPO}/contents/.github/workflows/ci.yml?ref={HEAD}": {"content": b64("x: 1\n")},
                                  f"repos/{REPO}/contents/.github/workflows/release.yml?ref={HEAD}": {"content": b64("x: 1\n")}})
        self.assertAction(out, "comment", 'action "actions/checkout" runs in no required workflow on the PR')
        # An action that is only verified after the merge is let through when the wrapper says so.
        out = run_check(author="dependabot[bot]", branch="dependabot/github_actions/actions/checkout-7.0.1",
                        commits=dependabot_commit("actions/checkout"), dby=ga_dby, env={"POST_MERGE_VERIFIED": "actions/checkout"},
                        yq={"updates": [{"package-ecosystem": "github-actions", "directory": "/"}]},
                        fixtures={f"repos/{REPO}/contents/.github/workflows/ci.yml?ref={HEAD}": {"content": b64("x: 1\n")},
                                  f"repos/{REPO}/contents/.github/workflows/release.yml?ref={HEAD}": {"content": b64("x: 1\n")}})
        self.assertAction(out, "merge")
        self.assertIn('action "actions/checkout": verified after the merge', out["log"])

    def test_an_action_the_shared_workflows_pin_at_the_new_commit_is_verified(self):
        """actions/create-github-app-token runs in this repository only in scheduled and tag workflows (renovate,
        release): no required workflow on the PR verifies it, and no PR can mint an app token (Dependabot gets no
        secrets). The shared auto-merge.yml runs it with this repository's app on every merge (job `act`): a bump to
        exactly the commit the running file pins merges; another commit, an unreadable file or an unreadable diff holds."""
        app_token = "actions/create-github-app-token"
        wr, sha, new, other = "Ollornog/repokit-workflows", "9" * 40, "a" * 40, "c" * 40
        ga_dby = "version: 2\nupdates:\n  - package-ecosystem: github-actions\n    directory: /\n"
        shared = f"jobs:\n  act:\n    steps:\n      - uses: {app_token}@{new}  # v3.5.0\n"
        empty = {f"repos/{REPO}/contents/.github/workflows/ci.yml?ref={HEAD}": {"content": b64("x: 1\n")}}

        def files(pin):
            return [{"status": "modified", "filename": ".github/workflows/renovate.yml",
                     "patch": f"@@ -1 +1 @@\n-        uses: {app_token}@{'b' * 40}  # v3.4.0\n"
                              f"+        uses: {app_token}@{pin}  # v3.5.0\n"}]

        def run(pin=new, shared_text=shared, repo=REPO, ref=sha, env=None, patch=True, extra=(),
                update_type="version-update:semver-minor"):
            fx = dict(empty) if repo == REPO else {f"repos/{repo}/contents/.github/workflows/ci.yml?ref={HEAD}":
                                                   {"content": b64("x: 1\n")}}
            if shared_text is not None:
                fx[f"repos/{wr}/contents/.github/workflows/auto-merge.yml?ref={ref}"] = {"content": b64(shared_text)}
            f = files(pin)
            if not patch:
                f[0].pop("patch")
            f += list(extra)
            return run_check(author="dependabot[bot]", branch="dependabot/github_actions/klein-4c611ed624",
                             commits=dependabot_commit(app_token, update_type=update_type), dby=ga_dby, files=f,
                             repo=repo,
                             yq={"updates": [{"package-ecosystem": "github-actions", "directory": "/"}]}, fixtures=fx,
                             env={"WORKFLOWS_REPO": wr, "WORKFLOWS_SHA": sha, "REQUIRED_WORKFLOWS": "ci.yml",
                                  **(env or {})})

        held = f'action "{app_token}" runs in no required workflow on the PR'
        out = run()
        self.assertAction(out, "merge", "")
        self.assertIn(f'action "{app_token}": the shared workflows ({wr} at {sha[:12]}) run it at the same commit',
                      out["log"])
        self.assertAction(run(pin=other), "comment", held)
        self.assertAction(run(shared_text=None), "comment", held)
        self.assertAction(run(patch=False), "comment", held)
        self.assertAction(run(env={"WORKFLOWS_SHA": ""}), "comment", held)
        # A second file without a patch (too large) could pin another commit: held.
        self.assertAction(run(extra=[{"status": "modified", "filename": ".github/workflows/release.yml"}]), "comment", held)
        # Outside the workflow repository the running file decides, a major too (it already runs there).
        self.assertAction(run(update_type="version-update:semver-major"), "merge", "")
        # In the workflow repository itself the wrapper calls the file locally: the PR head's file runs after the merge.
        out = run(repo=wr, ref=HEAD, env={"WORKFLOWS_SHA": sha})
        self.assertAction(out, "merge", "")
        self.assertIn(f"run it at the same commit", out["log"])
        self.assertAction(run(repo=wr, ref=sha, env={"WORKFLOWS_SHA": sha}), "comment", held)
        # There the PR would vouch for itself: only a minor or patch step of exactly this dependency counts.
        for t in ("version-update:semver-major", "unknown"):
            with self.subTest(t):
                self.assertAction(run(repo=wr, ref=HEAD, update_type=t), "comment", held)
        self.assertAction(run(repo=wr, ref=HEAD, update_type="version-update:semver-patch"), "merge", "")


    def pin_bump(self, jobs, name="Ollornog/TinySesam", env=None, runs=None, expect_rc=0):
        """A Dependabot bump of an action pin without action.yml (it runs in no workflow), ci.yml run 11 with `jobs`."""
        ga_dby = "version: 2\nupdates:\n  - package-ecosystem: github-actions\n    directory: /pin\n"
        if runs is None:
            runs = [{"id": i, "path": f".github/workflows/{wf}", "created_at": "2026-11-25T00:00:00Z",
                     "status": "completed", "conclusion": "success"} for i, wf in ((11, "ci.yml"), (12, "release.yml"))]
        fixtures = {f"repos/{REPO}/contents/.github/workflows/ci.yml?ref={HEAD}": {"content": b64("x: 1\n")},
                    f"repos/{REPO}/contents/.github/workflows/release.yml?ref={HEAD}": {"content": b64("x: 1\n")},
                    f"repos/{REPO}/actions/runs": {"workflow_runs": runs}}
        if jobs is not None:
            fixtures[f"repos/{REPO}/actions/runs/11/jobs?per_page=100"] = {
                "jobs": [{"name": n, "conclusion": c} for n, c in jobs]}
        return run_check(author="dependabot[bot]", branch="dependabot/github_actions/pin/ollornog/tinysesam-0.38.0",
                         commits=dependabot_commit(name), dby=ga_dby,
                         env={"ACTION_PIN_JOBS": "Ollornog/TinySesam=ci.yml:abbild", **(env or {})},
                         yq={"updates": [{"package-ecosystem": "github-actions", "directory": "/pin"}]},
                         fixtures=fixtures, expect_rc=expect_rc)

    def test_an_action_pin_is_verified_by_the_named_required_job(self):
        """`action_pin_jobs`: a pin without action.yml merges when the named job of the green required run is green."""
        out = self.pin_bump([("lint", "success"), ("abbild", "success")])
        self.assertAction(out, "merge")
        self.assertIn('action "Ollornog/TinySesam": verified by the required job abbild of ci.yml', out["log"])
        self.assertIn('action "Ollornog/TinySesam": required job abbild of ci.yml is green', out["log"])
        self.assertIn("actions/runs/11/jobs", out["calls"])

    def test_an_action_pin_without_a_green_job_stays(self):
        """Fail-safe: a skipped, red or missing job, an unreadable run, or no entry for the action holds the PR."""
        held = 'action "Ollornog/TinySesam" is verified only by the required job abbild of ci.yml, and that did not verify it'
        for jobs, why in (([("abbild", "skipped")], "job abbild: skipped"),
                          ([("abbild", "failure"), ("lint", "success")], "job abbild: failure"),
                          ([("lint", "success"), ("abbild-linien", "success")], "job abbild did not run"),
                          ([], "job abbild did not run")):
            with self.subTest(why=why):
                out = self.pin_bump(jobs)
                self.assertAction(out, "comment", f"{held} ({why})")
        # The jobs of the run cannot be read (API error): the step fails, nothing merges.
        out = self.pin_bump(None, expect_rc=1)
        self.assertNotIn("action=merge", out["log"])
        self.assertEqual(out.get("action", ""), "")
        # The run has no readable id.
        runs = [{"path": ".github/workflows/ci.yml", "created_at": "2026-11-25T00:00:00Z", "status": "completed",
                 "conclusion": "success"},
                {"path": ".github/workflows/release.yml", "created_at": "2026-11-25T00:00:00Z", "status": "completed",
                 "conclusion": "success"}]
        out = self.pin_bump([("abbild", "success")], runs=runs)
        self.assertAction(out, "comment", 'action "Ollornog/TinySesam": the run of ci.yml is not readable')
        # Another action than the one of the entry: as before, it runs in no required workflow.
        out = self.pin_bump([("abbild", "success")], name="Ollornog/Other")
        self.assertAction(out, "comment", 'action "Ollornog/Other" runs in no required workflow on the PR')
        # Without the entry: as before.
        out = self.pin_bump([("abbild", "success")], env={"ACTION_PIN_JOBS": ""})
        self.assertAction(out, "comment", 'action "Ollornog/TinySesam" runs in no required workflow on the PR')
        # The job is green, but a required workflow is red: red wins, the job is not even asked.
        runs = [{"id": 11, "path": ".github/workflows/ci.yml", "created_at": "2026-11-25T00:00:00Z",
                 "status": "completed", "conclusion": "failure"},
                {"id": 12, "path": ".github/workflows/release.yml", "created_at": "2026-11-25T00:00:00Z",
                 "status": "completed", "conclusion": "success"}]
        out = self.pin_bump([("abbild", "success")], runs=runs)
        self.assertAction(out, "comment")
        self.assertIn("required workflow ci.yml is red", out["reason"])
        self.assertNotIn("actions/runs/11/jobs", out["calls"])


# ---------------------------------------------------------------------------------------------------------------
# fast-forward
# ---------------------------------------------------------------------------------------------------------------
class MergeWayStepTest(CheckCase):
    """The merge way (fast-forward or squash) decided by the whole step."""

    def test_flow_ff(self):
        out = run_check()
        self.assertEqual((out["action"], out["merge_way"], out["base"], out["branch"]), ("merge", "ff", "main", "doku/x"))
        self.assertIn("merge way: fast-forward of main to aaaaaaa", out["log"])
        self.assertIn("merge way: ff", out["summary"])

    def test_flow_squash_with_a_reason(self):
        behind = {"status": "behind", "ahead_by": 1, "behind_by": 2, "commits": []}
        for kw, part in ((dict(compare=False), "not readable"),                       # API error
                         (dict(env={"WITH_APP": "false"}), "no app token"),
                         (dict(compare=behind), "2 commits behind"),
                         (dict(branch="backlog", base="main/../x"), "plain ref form"),
                         (dict(branch="doku/a..b"), "plain ref form"),                 # ".." inside a name
                         (dict(base="doku/x"), "plain ref form"),                      # base = head branch
                         (dict(private=False), "ff")):
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                out = run_check(**kw)
                self.assertEqual(out["action"], "merge")
                if part == "ff":
                    self.assertEqual(out["merge_way"], "ff")        # a public repository without a session line
                    continue
                self.assertEqual((out["merge_way"], out["base"], out["branch"]), ("squash", "", ""))
                self.assertIn("merge way: squash: ", out["log"])
                self.assertIn(part, out["log"])
                self.assertIn(part, out["summary"])
        # Red stays red: no merge way is decided for a head that is not mergeable.
        out = run_check(ci="failure")
        self.assertEqual((out["action"], out["merge_way"]), ("comment", "squash"))


# ---------------------------------------------------------------------------------------------------------------
# release PRs of the app
# ---------------------------------------------------------------------------------------------------------------
class ReleasePrTest(CheckCase):
    ENV = {"APP_PR": "release", "RELEASE_FILES": "pyproject.toml CHANGELOG.md"}

    def release(self, files, branch="release/v1.2.3", commits=None, env=None):
        return run_check(author=APP, branch=branch, env={**self.ENV, **(env or {})}, commits=commits, files=[
            {"status": "modified", "filename": f, "patch": "@@ -1 +1 @@\n-a\n+b"} for f in files])

    def test_release_pr_merges_and_asks_for_the_tag(self):
        out = self.release(["pyproject.toml", "CHANGELOG.md"])
        self.assertEqual((out["action"], out["follow_up"], out["version"]), ("merge", "taggen", "1.2.3"), out["log"])
        out = self.release(["CHANGELOG.md"], branch="release/v2026.11.15.2")
        self.assertEqual((out["action"], out["version"]), ("merge", "2026.11.15.2"), out["log"])

    def test_release_pr_that_changes_more_is_commented(self):
        out = self.release(["pyproject.toml", "Dockerfile"])
        self.assertAction(out, "comment")
        self.assertIn("release PR changes more than RELEASE_FILES (pyproject.toml CHANGELOG.md)", out["reason"])

    def test_foreign_commit_in_a_release_pr(self):
        out = self.release(["CHANGELOG.md"], commits=[{"author": {"login": APP}}, {"author": {"login": "octo"}}])
        self.assertAction(out, "comment", f"commits that do not come from {APP}")

    def test_not_taken_without_the_switch(self):
        self.assertAction(run_check(author=APP, branch="release/v1.2.3", files=[]), "nothing")


# ---------------------------------------------------------------------------------------------------------------
# pin PRs of the app: pin lines, inventory pins, breaking releases
# ---------------------------------------------------------------------------------------------------------------
PIN_PREFIX = "registry.example/org/"
COMPOSE = "stacks/widget-gateway/compose.yaml"
CFG_REAL = {"schema": "semver", "changelog": {"datei": "CHANGELOG.md", "form": "keepachangelog", "sprache": "en"},
            "abbilder": [PIN_PREFIX + "widget"]}


def cl(*sections: str) -> str:
    return _wf.changelog(*sections)


def pin_run(*, branch="pin/widget", old="v0.30.0", new="v0.31.0", image=PIN_PREFIX + "widget", patch=None,
            changelog=None, config="real", comments=None, commits=None, files=None, env=None, merge="CLEAN",
            fixtures=None):
    """One run for a pin PR. changelog: {ref: text}; a ref without an entry is an API error.
    config: "real", a dict (JSON), a str (raw text) or None (API error)."""
    name = re.sub(r"-(v[0-9][A-Za-z0-9._-]*|main-[0-9a-f]+)$", "", branch.removeprefix("pin/"))
    src = f"repos/O/{name}/contents"
    fx: dict = {}
    if config == "real":
        config = CFG_REAL
    ref_new = new.removeprefix("main-")
    if config is not None:
        fx[f"{src}/.github/release-automatik.json?ref={ref_new}"] = config if isinstance(config, str) else json.dumps(config)
    for ref, text in (changelog or {}).items():
        fx[f"{src}/CHANGELOG.md?ref={ref}"] = text
    fx.update(fixtures or {})
    if files is None:
        files = [{"status": "modified", "filename": COMPOSE, "patch": patch or _wf.pin_patch(image, old, new)}]
    return run_check(author=APP, branch=branch, files=files, commits=commits, comments=comments, merge=merge,
                     fixtures=fx, env={"APP_PR": "pin", "PIN_PREFIX": PIN_PREFIX, **(env or {})}, repo="O/fleet",
                     private=True, assoc="NONE")


class PinPrTest(CheckCase):
    GOOD = {"v0.26.2": cl(_wf.CL_0262), "v0.26.3": cl(_wf.CL_0263, _wf.CL_0262)}

    def test_compose_path_pattern_is_neutral_and_strict(self):
        """The workflow names no folder: `<folder>/<name>/compose.yaml`, two levels, exactly that file name."""
        self.assertNotIn("stacks", TEXT)
        patch = _wf.pin_patch(PIN_PREFIX + "widget", "v0.26.2", "v0.26.3")
        for path in ("stacks/widget-gateway/compose.yaml", "stacks/a.b_c-1/compose.yaml", "other/x/compose.yaml"):
            out = pin_run(old="v0.26.2", new="v0.26.3", changelog=self.GOOD,
                          files=[{"status": "modified", "filename": path, "patch": patch}])
            self.assertAction(out, "merge")
        for path in ("compose.yaml", "x/compose.yaml", "stacks/a/b/compose.yaml", "stacks/x/docker-compose.yaml",
                     "stacks/x/compose.yaml.bak", "stacks/x/composeXyaml", "stacks//compose.yaml",
                     "stacks/../compose.yaml", "./x/compose.yaml", ".hidden/x/compose.yaml", "stacks/x/compose.yaml/y",
                     "../x/compose.yaml"):
            out = pin_run(old="v0.26.2", new="v0.26.3", changelog=self.GOOD,
                          files=[{"status": "modified", "filename": path, "patch": patch}])
            self.assertAction(out, "comment", "pin PR changes more than <folder>/<name>/compose.yaml")

    def test_foreign_pin_line_is_commented(self):
        patch = _wf.pin_patch("registry.invalid/library/widget", "v0.30.0", "v0.31.0")
        out = pin_run(patch=patch)
        self.assertAction(out, "comment")
        self.assertIn(f"pin PR changes more than pin lines of {PIN_PREFIX}", out["reason"])

    def test_pin_prefix_missing(self):
        out = pin_run(env={"PIN_PREFIX": ""})
        self.assertAction(out, "comment")
        self.assertIn("(PIN_PREFIX missing)", out["reason"])

    def test_commit_of_another_author_in_a_pin_pr(self):
        out = pin_run(commits=[{"author": {"login": APP}}, {"author": {"login": "octo"}}])
        self.assertAction(out, "comment", f"commits that do not come from {APP}")

    # --- breaking releases
    def test_a_breaking_release_is_held(self):
        new_doc = cl(_wf.CL_031, _wf.CL_030)
        out = pin_run(changelog={"v0.30.0": cl(_wf.CL_030), "v0.31.0": new_doc})
        self.assertAction(out, "hold")
        line = "**A breaking release: read \"Upgrading from 0.30.x\" under \"Removed\" before you update.** It starts from a"
        nr = _wf.first_line_with(new_doc, line)
        self.assertEqual(out["reason"], f'breaking release: O/widget v0.30.0 → v0.31.0: CHANGELOG.md:{nr} declares a break ("{line}")')
        self.assertEqual(out["pr"], "7")

    def test_the_break_comes_from_the_changelog_not_from_semver_alone(self):
        out = pin_run(old="v1.30.0", new="v1.31.0", changelog={"v1.30.0": cl(_wf.CL_030), "v1.31.0": cl(_wf.CL_031, _wf.CL_030)})
        self.assertAction(out, "hold")
        self.assertIn('CHANGELOG.md:', out["reason"])
        self.assertIn('declares a break ("**A breaking release: read "Upgrading from 0.30.x"', out["reason"])

    def test_a_0x_minor_is_held_only_with_a_declared_break(self):
        lib = dict(branch="pin/gadget", image=PIN_PREFIX + "gadget", old="v0.17.0", new="v0.18.0")
        docs = {"v0.17.0": cl(_wf.CL_0170), "v0.18.0": cl(_wf.CL_0180, _wf.CL_0170)}
        out = pin_run(changelog=docs, **lib)
        self.assertEqual((out["action"], out["reason"]), ("merge", ""), out["log"])
        self.assertIn("O/gadget v0.17.0 → v0.18.0: no break (semver and CHANGELOG.md)", out["log"])
        # A release with a "### Removed" section: held, the comment names the place.
        ui = {"v0.2.0": cl(_wf.CL_UI_020), "v0.3.0": cl(_wf.CL_UI_030, _wf.CL_UI_020)}
        out = pin_run(old="v0.2.0", new="v0.3.0", changelog=ui)
        self.assertAction(out, "hold")
        nr = _wf.first_line_with(ui["v0.3.0"], "### Removed")
        self.assertEqual(out["reason"], f'breaking release: O/widget v0.2.0 → v0.3.0: CHANGELOG.md:{nr} declares a break ("### Removed")')
        # A German category holds as well.
        entfernt = docs["v0.18.0"].replace("### Fixed", "### Entfernt\n\n- `old.py`\n\n### Fixed", 1)
        out = pin_run(changelog={"v0.17.0": docs["v0.17.0"], "v0.18.0": entfernt}, **lib)
        self.assertAction(out, "hold")
        self.assertIn(f'CHANGELOG.md:{_wf.first_line_with(entfernt, "### Entfernt")} declares a break ("### Entfernt")', out["reason"])
        # The major step holds without any mark; so does an unreadable changelog.
        for old, new in (("v0.9.0", "v1.0.0"), ("v1.2.3", "v2.0.0")):
            out = pin_run(old=old, new=new, changelog={old: docs["v0.17.0"], new: docs["v0.18.0"]})
            self.assertAction(out, "hold")
            self.assertIn("major step", out["reason"])
        out = pin_run(changelog={}, **lib)
        self.assertAction(out, "hold")
        self.assertIn("CHANGELOG.md not readable", out["reason"])
        self.assertAction(pin_run(changelog={"v0.18.0": docs["v0.18.0"]}, **lib), "hold")

    def test_a_patch_pin_merges_as_before(self):
        out = pin_run(old="v0.26.2", new="v0.26.3", changelog=self.GOOD)
        self.assertEqual((out["action"], out["reason"]), ("merge", ""), out["log"])
        self.assertIn("O/widget v0.26.2 → v0.26.3: no break (semver and CHANGELOG.md)", out["log"])

    def test_without_a_changelog_semver_decides(self):
        none = {"schema": "semver", "changelog": None, "abbilder": [PIN_PREFIX + "widget"]}
        out = pin_run(old="v0.1.3", new="v0.1.4", config=none)
        self.assertAction(out, "merge")
        self.assertIn("no changelog", out["log"])
        # A 0.x minor alone holds nothing: without a changelog no release can declare a break.
        self.assertAction(pin_run(old="v0.1.4", new="v0.2.0", config=none), "merge")
        out = pin_run(old="v0.9.4", new="v1.0.0", config=none)
        self.assertAction(out, "hold")
        self.assertIn("major step", out["reason"])

    def test_date_and_main_tags_are_judged_by_the_changelog_only(self):
        old = "# Changelog\n\n## 2026-11-15 — old\n"
        new = "# Changelog\n\n## 2026-11-21 — deps\n\n## 2026-11-15 — old\n"
        out = pin_run(branch="pin/my-site", old="v2026.11.15", new="v2026.11.21",
                      changelog={"v2026.11.15": old, "v2026.11.21": new})
        self.assertAction(out, "merge")
        out = pin_run(branch="pin/my-site", old="v2026.11.15", new="v2026.11.21",
                      changelog={"v2026.11.15": old, "v2026.11.21": new.replace("deps", "BREAKING: new paths")})
        self.assertAction(out, "hold")
        # main-<sha>: the changelog is read at the commit of each tag.
        out = pin_run(branch="pin/tool", old="main-366522297562", new="main-a5372f009378",
                      changelog={"366522297562": old, "a5372f009378": new})
        self.assertAction(out, "merge")

    def test_whatever_cannot_be_read_holds(self):
        """Fail safe: a merge only after a complete pass."""
        two = (_wf.pin_patch(PIN_PREFIX + "widget", "v0.26.2", "v0.26.3") + "\n"
               + _wf.pin_patch(PIN_PREFIX + "other", "v0.26.2", "v0.26.4"))
        for name, kw, part in (
                ("private repository, API error", dict(changelog={}), "CHANGELOG.md not readable"),
                ("old ref missing", dict(changelog={"v0.26.3": self.GOOD["v0.26.3"]}), "CHANGELOG.md not readable"),
                ("config missing", dict(config=None), "release-automatik.json not readable"),
                ("config broken", dict(config="{broken"), "changelog file not readable"),
                ("path out", dict(config={"changelog": {"datei": "../x"}}), "changelog file not readable"),
                ("no file named", dict(config={"changelog": {}}), "changelog file not readable"),
                ("tag forms differ", dict(new="main-a5372f009378"), "tag forms differ"),
                ("unknown form", dict(old="latest", new="stable"), "unknown tag form"),
                ("two new tags", dict(patch=two), "more than one new tag")):
            with self.subTest(name):
                out = pin_run(**{"old": "v0.26.2", "new": "v0.26.3", "changelog": self.GOOD, **kw})
                self.assertAction(out, "hold")
                self.assertIn(part, out["reason"])

    def test_one_hold_then_the_human_decides(self):
        """The same reason already said: nothing, never a merge -- the human releases by hand."""
        docs = {"v0.30.0": cl(_wf.CL_030), "v0.31.0": cl(_wf.CL_031, _wf.CL_030)}
        reason = pin_run(changelog=docs)["reason"]
        said = [{"user": {"login": "github-actions[bot]"}, "body": f"⏸️ No auto-merge, held as a draft: {reason}. …"}]
        out = pin_run(changelog=docs, comments=said)
        self.assertAction(out, "nothing")
        self.assertIn("already held", out["reason"])
        # A new release in the rolling PR is a new reason; a comment by someone else is no hold.
        docs2 = {"v0.30.0": cl(_wf.CL_030), "v0.32.0": cl(_wf.CL_031.replace("0.31.0", "0.32.0"), _wf.CL_030)}
        self.assertAction(pin_run(new="v0.32.0", changelog=docs2, comments=said), "hold")
        stranger = [{"user": {"login": "octo"}, "body": reason}]
        self.assertAction(pin_run(changelog=docs, comments=stranger), "hold")

    def test_the_hold_comes_before_the_wait_for_the_checks(self):
        self.assertLess(SCRIPT.index('BREAK="$(check_break)"'), SCRIPT.index(LOOP_FROM))
        self.assertLess(SCRIPT.index('BREAK="$(check_break)"'), SCRIPT.index("emit merge"))
        # Only "free" lets on: an empty or broken result holds.
        self.assertIn('if [ "$BREAK" != free ]; then hold_once', SCRIPT)

    # --- inventory pin lines
    INV_A = "inventory/group_vars/alpha.yml"
    INV_B = "inventory/group_vars/beta.yml"
    INV_ENV = {"PIN_LINES": f"{INV_A}=alpha_pin_tool {INV_B}=beta_source_sha", "PIN_FRAGMENTS": "changelog.d"}
    FRAGMENT = {"status": "added", "filename": "changelog.d/2026-12-01-alpha-pin.md",
                "patch": "@@ -0,0 +1,2 @@\n+### Changed\n+- Alpha: tool payload pin `6a3b8d46` -> `d0fa145c`"}

    @staticmethod
    def inv_patch(key: str, old: str = "6a3b8d46c95ab81b5b6b20e555f3162ce9fff7e2",
                  new: str = "d0fa145c7810a0f45ffb0f4f9a7a9a0095d1b71e", extra: str = "") -> str:
        """The patch of one pin line of an inventory file (key exchangeable)."""
        return ("@@ -171,7 +171,7 @@ alpha_pin_other: 6e435bbea1fd7d4395e2409ace4bd58ad7eb5892\n"
                " # the tool since 2026-11-30 on 6a3b8d46: closes \"main red\" of release.yml\n"
                f"-{key}: {old}\n+{key}: {new}\n{extra}"
                " alpha_pin_third: c1b15bc061f5de5ef29df49f8f62cfbdeab30b33\n"
                " # something since 2026-10-15")

    def inv(self, files, env=None, branch="pin/tool-alpha"):
        return pin_run(branch=branch, files=files, env=self.INV_ENV if env is None else env,
                       config=None)

    def inv_file(self, path, key, **kw) -> dict:
        return {"status": "modified", "filename": path, "patch": self.inv_patch(key, **kw)}

    def test_inventory_pin_with_its_fragment_merges(self):
        out = self.inv([self.inv_file(self.INV_A, "alpha_pin_tool"), self.FRAGMENT])
        self.assertEqual((out["action"], out["reason"]), ("merge", ""), out["log"])
        self.assertNotIn("breaking release", out["log"])
        out = self.inv([self.inv_file(self.INV_B, "beta_source_sha", old="686f3d1447d940d4a687b3b0660326f297354dba"),
                        self.FRAGMENT], branch="pin/tool-beta")
        self.assertEqual((out["action"], out["reason"]), ("merge", ""), out["log"])

    def test_inventory_without_an_entry_stays_by_hand(self):
        out = self.inv([self.inv_file(self.INV_A, "alpha_pin_tool"), self.FRAGMENT], env={})
        self.assertEqual(out["reason"], "pin PR changes more than <folder>/<name>/compose.yaml", out["log"])

    def test_inventory_only_exactly_these_lines(self):
        a = self.INV_A
        cases = {
            "other key in the listed file": [self.inv_file(a, "alpha_pin_other")],
            "key listed for the other file": [self.inv_file(a, "beta_source_sha")],
            "extra line beside the pin": [{"status": "modified", "filename": a, "patch": self.inv_patch(
                "alpha_pin_tool", extra="+alpha_switch: true\n")}],
            "comment changed beside the pin": [{"status": "modified", "filename": a, "patch": self.inv_patch(
                "alpha_pin_tool", extra="-# old\n+# new\n")}],
            "value is no 40-hex SHA": [self.inv_file(a, "alpha_pin_tool", new="main")],
            "short SHA": [self.inv_file(a, "alpha_pin_tool", new="d0fa145c")],
            "indented (not the top-level key)": [self.inv_file(a, "  alpha_pin_tool")],
            "key only added (no pair)": [{"status": "modified", "filename": a,
                                          "patch": "@@ -1,1 +1,2 @@\n x: 1\n+alpha_pin_tool: " + "a" * 40}],
            "key twice added": [{"status": "modified", "filename": a, "patch": self.inv_patch(
                "alpha_pin_tool", extra="+alpha_pin_tool: " + "b" * 40 + "\n")}],
            "file added instead of modified": [{"status": "added", "filename": a,
                                                "patch": self.inv_patch("alpha_pin_tool")}],
            "fragment alone": [self.FRAGMENT],
            "fragment in a subfolder": [self.inv_file(a, "alpha_pin_tool"), {**self.FRAGMENT, "filename": "changelog.d/x/a.md"}],
            "fragment modified instead of added": [self.inv_file(a, "alpha_pin_tool"), {**self.FRAGMENT, "status": "modified"}],
            "fragment in a look-alike folder": [self.inv_file(a, "alpha_pin_tool"), {**self.FRAGMENT, "filename": "changelogXd/a.md"}],
            "a third file": [self.inv_file(a, "alpha_pin_tool"),
                             {"status": "modified", "filename": "inventory/hosts.yml", "patch": "@@\n-a\n+b"}],
            "no patch": [{"status": "modified", "filename": a}],
        }
        for name, files in cases.items():
            with self.subTest(name):
                out = self.inv(files)
                self.assertAction(out, "comment", "pin PR changes more than <folder>/<name>/compose.yaml")

    def test_inventory_entry_broken(self):
        out = self.inv([self.inv_file(self.INV_A, "alpha_pin_tool")], env={"PIN_LINES": "only-a-word"})
        self.assertIn("PIN_LINES: an entry is not <file>=<key>", out["reason"], out["log"])

    def test_inventory_and_compose_together(self):
        """Both kinds in one PR: the compose lines still go through only_pin_lines and the break check."""
        compose = {"status": "modified", "filename": COMPOSE, "patch": _wf.pin_patch(PIN_PREFIX + "widget", "v0.30.0", "v0.31.0")}
        out = pin_run(files=[compose, self.inv_file(self.INV_A, "alpha_pin_tool")], env=self.INV_ENV,
                      changelog={"v0.30.0": cl(_wf.CL_030), "v0.31.0": cl(_wf.CL_031, _wf.CL_030)})
        self.assertAction(out, "hold")
        foreign = {**compose, "patch": compose["patch"].replace(PIN_PREFIX, "registry.invalid/library/")}
        out = pin_run(files=[foreign, self.inv_file(self.INV_A, "alpha_pin_tool")], env=self.INV_ENV)
        self.assertIn("pin PR changes more than pin lines of", out["reason"], out["log"])

    # --- copies of the source (pin_copies)
    NEW_PIN = "d0fa145c7810a0f45ffb0f4f9a7a9a0095d1b71e"
    COPY_ENV = {**INV_ENV, "PIN_COPIES": f"tests/tool/core.py=O/tool:src/core.py@alpha_pin_tool tests/tool/ORIGIN=@alpha_pin_tool"}
    COPY = {"status": "modified", "filename": "tests/tool/core.py", "patch": "@@ -1 +1 @@\n-old = 1\n+new = 2\n"}
    ORIGIN = {"status": "modified", "filename": "tests/tool/ORIGIN", "patch": (
        "@@ -1,6 +1,6 @@\n core.py — a copy of the tool, never edited here.\n \n"
        "-Commit:  6a3b8d46c95ab81b5b6b20e555f3162ce9fff7e2\n+Commit:  d0fa145c7810a0f45ffb0f4f9a7a9a0095d1b71e\n"
        f"-sha256:  {'1' * 64}\n+sha256:  {'2' * 64}\n"
        "-Fetched: 2026-12-08 by scripts/vendor.sh\n+Fetched: 2026-12-09 by the pin PR of the tool\n")}

    def copy_run(self, files=None, blob_src="b" * 40, blob_head="b" * 40, env=None):
        fx = {}
        if blob_src is not None:
            fx[f"repos/O/tool/contents/src/core.py?ref={self.NEW_PIN}"] = {"sha": blob_src}
        if blob_head is not None:
            fx[f"repos/O/fleet/contents/tests/tool/core.py?ref={HEAD}"] = {"sha": blob_head}
        if files is None:
            files = [self.inv_file(self.INV_A, "alpha_pin_tool"), self.FRAGMENT, self.COPY, self.ORIGIN]
        return pin_run(branch="pin/tool-alpha", files=files, env=self.COPY_ENV if env is None else env, config=None,
                       fixtures=fx)

    def test_a_copy_equal_to_its_source_at_the_new_pin_merges(self):
        """FC #1450: the pin bot raised the pin and the test copy of the pinned file with it (and its provenance note);
        the PR was held as "changes more than …". With pin_copies the copy merges when its blob is the source's blob
        at the new pin."""
        out = self.copy_run()
        self.assertEqual((out["action"], out["reason"]), ("merge", ""), out["log"])
        self.assertIn(f"copy tests/tool/core.py = O/tool:src/core.py at {self.NEW_PIN[:12]}", out["log"])
        self.assertIn(f"api repos/O/tool/contents/src/core.py?ref={self.NEW_PIN} -q .sha", out["calls"])
        self.assertIn(f"api repos/O/fleet/contents/tests/tool/core.py?ref={HEAD} -q .sha", out["calls"])
        # The companion may stay out; the copy alone merges too.
        out = self.copy_run(files=[self.inv_file(self.INV_A, "alpha_pin_tool"), self.COPY])
        self.assertEqual((out["action"], out["reason"]), ("merge", ""), out["log"])

    def test_a_copy_that_differs_or_cannot_be_read_holds(self):
        out = self.copy_run(blob_head="c" * 40)
        self.assertAction(out, "comment", f"pin copies: tests/tool/core.py is not O/tool:src/core.py at the new pin {self.NEW_PIN[:12]}")
        out = self.copy_run(blob_src="main")
        self.assertAction(out, "comment", f"pin copies: tests/tool/core.py is not O/tool:src/core.py at the new pin {self.NEW_PIN[:12]}")
        out = self.copy_run(blob_src=None)
        self.assertAction(out, "comment", f"pin copies: src/core.py of O/tool at {self.NEW_PIN[:12]} is not readable")
        out = self.copy_run(blob_head=None)
        self.assertAction(out, "comment", "pin copies: tests/tool/core.py is not readable at the head")

    def test_a_copy_without_its_pin_or_entry_stays_by_hand(self):
        generic = "pin PR changes more than <folder>/<name>/compose.yaml"
        cases = {
            "no pin_copies": dict(env=self.INV_ENV),
            "the pin of another key": dict(files=[self.inv_file(self.INV_B, "beta_source_sha"), self.COPY]),
            "no pin line at all": dict(files=[self.FRAGMENT, self.COPY]),
            "the copy removed": dict(files=[self.inv_file(self.INV_A, "alpha_pin_tool"), {**self.COPY, "status": "removed"}]),
            "the companion without the copy": dict(files=[self.inv_file(self.INV_A, "alpha_pin_tool"), self.ORIGIN]),
            "a third file beside the copy": dict(files=[self.inv_file(self.INV_A, "alpha_pin_tool"), self.COPY,
                                                        {"status": "modified", "filename": "tests/tool/other.py", "patch": "@@\n+x\n"}]),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                self.assertAction(self.copy_run(**kw), "comment", generic)

    def test_the_companion_only_with_field_lines_that_name_the_pin(self):
        reason = ("pin copies: tests/tool/ORIGIN (companion of a copy) changes more than <Field>: <value> lines or does not "
                  f"name the new pin {self.NEW_PIN[:12]}")
        for name, patch in (("free line", self.ORIGIN["patch"] + "+rm -rf /\n"),
                            ("old pin", self.ORIGIN["patch"].replace(f"+Commit:  {self.NEW_PIN}", "+Commit:  " + "e" * 40)),
                            ("no patch", "")):
            with self.subTest(name):
                files = [self.inv_file(self.INV_A, "alpha_pin_tool"), self.COPY, {**self.ORIGIN, "patch": patch}]
                self.assertAction(self.copy_run(files=files), "comment", reason)

    def test_pin_copies_input_is_checked(self):
        """A wrong entry is a wrong wrapper: the step fails (exit 1), it does not guess."""
        with self.assertRaisesRegex(AssertionError, r"exit 1, wanted 0\nwrong input of the wrapper: pin_copies: "
                                                    r"no_such_key is no key of pin_lines"):
            self.copy_run(env={**self.INV_ENV, "PIN_COPIES": "tests/tool/core.py=O/tool:src/core.py@no_such_key"})

    def test_copies_are_read_with_the_apps_read_token_of_their_source(self):
        self.assertIn('want="$(GH_TOKEN="${COPY_TOKEN:-$GH_TOKEN}" gh api "repos/$src/contents/$path?ref=$sha" -q .sha', SCRIPT)
        self.assertIn('have="$(gh api "repos/$REPO/contents/$f?ref=$HEAD_SHA" -q .sha', SCRIPT)
        decide = JOBS["decide"]
        self.assertIn("COPY_TOKEN: ${{ steps.copy-token.outputs.token }}", decide)
        self.assertIn("PIN_COPIES: ${{ inputs.pin_copies }}", _wf.step(decide, "Check origin, verification and required workflows"))
        token = _wf.step(decide, "App token to read the sources of pin_copies")
        for line in ("if: steps.copies.outputs.names != ''", "continue-on-error: true",
                     "repositories: ${{ steps.copies.outputs.names }}", "permission-contents: read"):
            self.assertIn(line, token)
        self.assertNotIn(": write", token)
        self.assertLess(decide.index("id: copies\n"), decide.index("id: copy-token"))
        self.assertLess(decide.index("id: copy-token"), decide.index("id: check"))

    def test_the_names_for_the_read_token(self):
        script = _wf.run_block(_wf.step(JOBS["decide"], "Source repositories of pin_copies"))
        for copies, want in (("a.py=O/tool:a.py@k b.py=O/tool:b.py@k c=@k d.py=O/LinuxTools:x/d.py@j", "tool,LinuxTools"),
                             ("a.py=P/tool:a.py@k", ""), ("a.py=O/$(id):a.py@k", ""), ("*", ""), ("", "")):
            sb = Sandbox("copies-")
            try:
                p = sb.run(script, sb.env(PIN_COPIES=copies, OWNER="O"))
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertEqual(sb.read("out"), f"names={want}\n", copies)
            finally:
                sb.cleanup()
        cond = _wf.step(JOBS["decide"], "Source repositories of pin_copies").split("env:", 1)[0]
        self.assertIn("env.WITH_APP == 'true' && inputs.pin_copies != ''", cond)

    # --- release attachments in the whole step
    def test_attachments_in_the_whole_step(self):
        sums_files = {"c.py": b"new\n", "k.js": b"k\n"}
        sums = "".join(f"{__import__('hashlib').sha256(v).hexdigest()}  {n}\n" for n, v in sums_files.items())
        entries = "O/widget=stacks/p/release:* O/widget=stacks/p/config:k.js"
        head = f"?ref={HEAD}"
        base = {f"repos/O/widget/releases/tags/v0.31.0": {"assets": [{"name": "SHA256SUMS", "id": 7}]},
                "repos/O/widget/releases/assets/7": sums,
                f"repos/O/fleet/contents/stacks/p/release/c.py{head}": "new\n",
                f"repos/O/fleet/contents/stacks/p/release/k.js{head}": "k\n",
                f"repos/O/fleet/contents/stacks/p/config/k.js{head}": "k\n",
                f"repos/O/fleet/contents/stacks/p/release/SHA256SUMS{head}": sums}
        docs = {"v0.30.0": cl(_wf.CL_030), "v0.31.0": cl(_wf.CL_0263.replace("0.26.3", "0.31.0"), _wf.CL_030)}
        compose = {"status": "modified", "filename": COMPOSE, "patch": _wf.pin_patch(PIN_PREFIX + "widget", "v0.30.0", "v0.31.0")}
        files = [compose, {"status": "modified", "filename": "stacks/p/release/c.py", "patch": "x"},
                 {"status": "added", "filename": "stacks/p/release/SHA256SUMS", "patch": "x"}]
        env = {"PIN_ATTACHMENTS": entries}
        out = pin_run(branch="pin/widget-v0.31.0", files=files, env=env, changelog=docs, fixtures=base)
        self.assertEqual((out["action"], out["reason"]), ("merge", ""), out["log"])
        # A file at the head that does not match the release: commented.
        bad = dict(base, **{f"repos/O/fleet/contents/stacks/p/config/k.js{head}": "tampered\n"})
        out = pin_run(branch="pin/widget-v0.31.0", files=files, env=env, changelog=docs, fixtures=bad)
        self.assertAction(out, "comment")
        self.assertIn("release attachments: stacks/p/config/k.js does not match the SHA256SUMS of the release", out["reason"])
        # Two source repositories for one branch: no statement.
        out = pin_run(branch="pin/widget-v0.31.0", files=files, changelog=docs, fixtures=base,
                      env={"PIN_ATTACHMENTS": entries + " P/widget=a:*"})
        self.assertAction(out, "comment", "PIN_ATTACHMENTS: two source repositories fit the branch pin/widget-v0.31.0")
        # Without PIN_ATTACHMENTS every file besides the compose file stays by hand.
        out = pin_run(branch="pin/widget-v0.31.0", files=files, changelog=docs, fixtures=base)
        self.assertAction(out, "comment", "pin PR changes more than <folder>/<name>/compose.yaml")


class RepinConflictingPinPrTest(CheckCase):
    """A pin PR of the app in conflict with the base is set up again on the base head, not left lying."""
    BASE_SHA = "b" * 40
    D3 = "3" * 64
    BASE_TEXT = ("services:\n  app:\n    image: " + PIN_PREFIX + "widget:v0.26.1@sha256:" + "3" * 64
                 + "\n    container_name: app\n    restart: always\n")

    def run_repin(self, *, base_text=None, files=None, env=None, merge="DIRTY", with_app="true", **fx):
        fixtures = {"repos/O/fleet/git/ref/heads/main": {"object": {"sha": self.BASE_SHA}},
                    f"repos/O/fleet/contents/{COMPOSE}?ref={self.BASE_SHA}": base_text or self.BASE_TEXT,
                    f"repos/O/fleet/git/commits/{self.BASE_SHA}": {"tree": {"sha": "c" * 40}}}
        fixtures.update(fx)
        return pin_run(old="v0.26.2", new="v0.26.3", changelog=PinPrTest.GOOD, merge=merge, files=files,
                       fixtures=fixtures, env={"WITH_APP": with_app, **(env or {})})

    def test_the_pin_is_set_up_again_on_the_base_head(self):
        out = self.run_repin()
        self.assertAction(out, "repin")
        self.assertEqual((out["repin_base"], out["base"], out["branch"]), (self.BASE_SHA, "main", "pin/widget"))
        body = json.loads(out["repin"])
        self.assertEqual(body["base_tree"], "c" * 40)
        self.assertEqual([(e["path"], e["mode"], e["type"]) for e in body["tree"]], [(COMPOSE, "100644", "blob")])
        # What the base changed stays; only the pin line carries the new state of the PR.
        self.assertEqual(body["tree"][0]["content"], self.BASE_TEXT.replace(
            "widget:v0.26.1@sha256:" + "3" * 64, "widget:v0.26.3@sha256:" + "2" * 64))

    def test_no_conflict_no_set_up(self):
        out = self.run_repin(merge="CLEAN")
        self.assertNotEqual(out["action"], "repin")
        self.assertEqual(out.get("repin", ""), "")

    def test_what_cannot_be_set_up_again_is_said_once_and_stays_by_hand(self):
        patch = _wf.pin_patch(PIN_PREFIX + "widget", "v0.26.2", "v0.26.3")
        for name, kw, why in (
                ("the base has no line of the image", {"base_text": "services: {}\n"}, "no line of the base"),
                ("the base already pins it", {"base_text": self.BASE_TEXT.replace("v0.26.1@sha256:" + "3" * 64, "v0.26.3@sha256:" + "2" * 64)},
                 "already has these pins"),
                ("a new file in the PR", {"files": [{"status": "modified", "filename": COMPOSE, "patch": patch},
                                                     {"status": "added", "filename": "stacks/x/y.md", "patch": ENGLISH}]},
                 "is added, not modified")):
            with self.subTest(name):
                out = self.run_repin(**kw)
                if name == "a new file in the PR":
                    # Such a PR is judged by its kind first (more than pin lines): no set-up either way.
                    self.assertNotEqual(out["action"], "repin")
                    continue
                self.assertAction(out, "comment")
                self.assertIn("conflict with main", out["reason"])
                self.assertIn(why, out["reason"])
                self.assertEqual(out.get("repin", ""), "")
        # A base head that cannot be read: by hand as well.
        sb_fx = {"repos/O/fleet/git/ref/heads/main": {"object": {"sha": "not a sha"}}}
        self.assertAction(self.run_repin(**sb_fx), "comment")

    def test_without_the_app_nobody_writes(self):
        out = self.run_repin(with_app="false")
        self.assertNotEqual(out["action"], "repin")

    def test_the_act_step_writes_one_commit_on_the_base_head_and_moves_the_branch(self):
        step = _wf.step(JOBS["act"], "Set a conflicting pin PR up again (app)")
        self.assertIn("if: needs.decide.outputs.action == 'repin' && env.WITH_APP == 'true'", step)
        for env in ("GH_TOKEN: ${{ steps.app.outputs.token }}", "BRANCH: ${{ needs.decide.outputs.branch }}",
                    "HEAD_SHA: ${{ needs.decide.outputs.sha }}", "BASE_SHA: ${{ needs.decide.outputs.repin_base }}",
                    "TREE_BODY: ${{ needs.decide.outputs.repin }}"):
            self.assertIn(env, step)
        run = _wf.run_block(step)
        # Lease: only while the branch stands at the checked head; the parent is the base head; one forced move.
        self.assertLess(run.index('[ "$NOW" = "$HEAD_SHA" ]'), run.index("git/trees"))
        self.assertIn('-f "parents[]=$BASE_SHA"', run)
        self.assertIn('gh api "repos/$REPO/git/refs/heads/$BRANCH" -X PATCH -f sha="$COMMIT" -F force=true', run)
        self.assertNotIn("${{", run)


class PinPrFlowTest(unittest.TestCase):
    """Order and wiring of the pin and app PR checks in the script (text)."""

    def test_pin_lines_come_from_the_compose_patches_and_attachments_are_checked_after_them(self):
        self.assertRegex(SCRIPT, r'elif \[ -z "\$SOURCE" \] && \[ -n "\$OTHERS" \]; then\s+REASON="pin PR changes more '
                                 r'than <folder>/<name>/compose\.yaml"')
        self.assertIn('select(.filename | test("^[A-Za-z0-9_-][A-Za-z0-9._-]*/[A-Za-z0-9_-][A-Za-z0-9._-]*/compose\\\\.yaml$")) | .patch',
                      SCRIPT)
        self.assertLess(SCRIPT.index('only_pin_lines "${PIN_PREFIX:-}" <<<"$PATCHES"'), SCRIPT.index('ATTACH="$(check_attachments'))
        self.assertLess(SCRIPT.index('ATTACH="$(check_attachments'), SCRIPT.index("emit merge"))
        self.assertIn('result="$(attachments_ok "$expected" "$actual" <<<"$OTHERS")"', SCRIPT)
        self.assertIn('releases/assets/$aid" -H "Accept: application/octet-stream"', SCRIPT)
        self.assertIn('contents/$p?ref=$HEAD_SHA" -H "Accept: application/vnd.github.raw"', SCRIPT)

    def test_app_prs_go_through_the_same_acceptance(self):
        # Origin per API, kind from author and branch, app commits only from the author, then the required workflows.
        self.assertIn('KIND="$(pr_kind "$AUTHOR" "$(jq -r \'.head.ref\' <<<"$J")" "${APP_PR:-}" "${DOCS_PR:-}")"', SCRIPT)
        self.assertIn("select(.author.login != $a)", SCRIPT)
        self.assertLess(SCRIPT.index('if [ "$KIND" = dependabot ]; then'), SCRIPT.index(LOOP_FROM))
        self.assertLess(SCRIPT.index('only_pin_lines "${PIN_PREFIX:-}"'), SCRIPT.index("emit merge"))

    def test_orphaned_check_comes_before_the_merge(self):
        self.assertLess(SCRIPT.index('if dependabot_gave_up <<<"$DB_SAYS"; then'), SCRIPT.index(LOOP_FROM))
        self.assertLess(SCRIPT.index('orphaned "$BRANCH" <<<"$ENTRIES"'), SCRIPT.index("emit merge"))
        # Without entries read there is no statement (empty input would mean "orphaned").
        self.assertIn('if [ -n "$ENTRIES" ] && orphaned', SCRIPT)

    def test_red_asks_for_the_base_first(self):
        self.assertIn('{ on_red "required workflow $wf is red ($RESULT)"; exit 0; }', SCRIPT)
        self.assertIn('{ on_red "check red ($RED)"; exit 0; }', SCRIPT)
        self.assertNotIn('comment_once "required workflow', SCRIPT)
        # Measured with the compare API -- BEHIND does not exist without branch protection.
        self.assertIn('gh api "repos/$REPO/compare/$BASE...$HEAD_SHA" -q .behind_by', SCRIPT)
        self.assertIn('update) bring_up "$1 on an outdated base', SCRIPT)
        self.assertIn('BASE_OK="$BASE"; BRANCH_OK="$BRANCH"\n  emit update "$1"', SCRIPT)

    def test_triggers_and_job_filters(self):
        self.assertIn("(github.event_name == 'workflow_dispatch' && !inputs.rebuild) || (", TEXT)
        self.assertIn("HEAD_SHA: ${{ github.event.workflow_run.head_sha || github.event.pull_request.head.sha || "
                      "inputs.head_sha }}", TEXT)
        self.assertIn('[[ "$HEAD_SHA" =~ ^[0-9a-f]{40}$ ]] || { emit nothing "no valid head"; exit 0; }', SCRIPT)
        self.assertIn("the scheduled run (every 6 h) checks again", SCRIPT)
        for branch in ("dependabot/", "release/", "pin/", "doku/", "docs/"):
            self.assertIn(f"startsWith(github.event.workflow_run.head_branch, '{branch}')", TEXT, branch)
        self.assertIn("startsWith(github.event.workflow_run.head_branch, 'docs/') ||\n"
                      "      github.event.workflow_run.head_branch == 'backlog'))", TEXT)

    def test_leaving_the_draft_checks_at_once(self):
        # `pull_request` of the same repository only (the trigger itself is in the wrapper); never pull_request_target.
        self.assertIn("      github.event_name == 'pull_request' &&\n"
                      "      github.event.pull_request.head.repo.full_name == github.repository) || (", TEXT)
        self.assertNotIn("pull_request_target", TEXT.replace("pull_request_target", "", 0).split("\njobs:\n", 1)[1])
        # No job checks out code.
        self.assertNotIn("actions/checkout", TEXT)


# ---------------------------------------------------------------------------------------------------------------
# stacked pin PRs and release attachments against gh stand-ins
# ---------------------------------------------------------------------------------------------------------------
class OrphanedPrTest(CheckCase):
    """An open PR whose head branch was deleted: the commit is on no branch, `commits/<sha>/pulls` is empty (a pin PR sat
    four days in a fleet repository). The scheduled run dispatches its head; `decide` finds it in the list of open PRs."""

    def orphan(self, *, branch="pin/app", author=APP, ref_exists=False, ref_error=False, draft=False, fork=False,
               listed=True, env=None):
        pr = {"number": 41, "head": {"ref": branch, "sha": HEAD, "repo": {"full_name": "O/fork" if fork else REPO}},
              "base": {"repo": {"full_name": REPO}}, "user": {"login": author}, "draft": draft}
        sb = Sandbox("orphan-")
        try:
            sb.fixture(f"repos/{REPO}/commits/{HEAD}/pulls", [])
            sb.fixture(f"repos/{REPO}/pulls?state=open&per_page=100", [pr] if listed else [])
            sb.fixture(f"repos/{REPO}/issues/41/comments", [])
            ref = f"repos/{REPO}/git/ref/heads/{branch}"
            if ref_exists:
                sb.fixture(ref, {"ref": f"refs/heads/{branch}"})
            elif not ref_error:
                sb.gone(ref)
            p = sb.run(SCRIPT, sb.env(REPO=REPO, **{"APP_PR": "pin", **(env or {})}))
            out = sb.outputs()
            out.update(log=p.stdout + p.stderr, rc=str(p.returncode), calls=sb.read("calls"))
            return out
        finally:
            sb.cleanup()

    def test_a_pin_pr_without_its_branch_is_closed(self):
        out = self.orphan()
        self.assertEqual((out["rc"], out["action"], out["pr"], out["sha"]), ("0", "close", "41", HEAD), out["log"])
        self.assertIn("pin/app is gone", out["reason"])

    def test_release_and_docs_prs_too(self):
        self.assertEqual(self.orphan(branch="release/v1.2.3", env={"APP_PR": "release"})["action"], "close")
        self.assertEqual(self.orphan(branch="docs/x", author="octo")["action"], "close")

    def test_a_dependabot_pr_is_only_reported_never_closed(self):
        out = self.orphan(branch="dependabot/pip/x-1", author="dependabot[bot]")
        self.assertEqual((out["action"], out["pr"]), ("comment", "41"), out["log"])
        # said once: the second run finds its own comment
        sb_comment = {"user": {"login": "github-actions[bot]"}, "body": "its head branch dependabot/pip/x-1 is gone, so it"
                                                                      " can never merge — close it, Dependabot opens a new PR"}
        sb = Sandbox("orphan-")
        try:
            pr = {"number": 41, "head": {"ref": "dependabot/pip/x-1", "sha": HEAD, "repo": {"full_name": REPO}},
                  "base": {"repo": {"full_name": REPO}}, "user": {"login": "dependabot[bot]"}, "draft": False}
            sb.fixture(f"repos/{REPO}/commits/{HEAD}/pulls", [])
            sb.fixture(f"repos/{REPO}/pulls?state=open&per_page=100", [pr])
            sb.fixture(f"repos/{REPO}/issues/41/comments", [sb_comment])
            sb.gone(f"repos/{REPO}/git/ref/heads/dependabot/pip/x-1")
            p = sb.run(SCRIPT, sb.env(REPO=REPO))
            again = sb.outputs()
        finally:
            sb.cleanup()
        self.assertEqual((p.returncode, again["action"]), (0, "nothing"), p.stdout + p.stderr)

    def test_nothing_is_closed_when_it_is_not_safe(self):
        # the branch exists (the lookup lags), a draft, a fork, a kind the workflow has no case for, no open PR at all
        for name, kw in {"branch exists": {"ref_exists": True}, "draft": {"draft": True}, "fork": {"fork": True},
                         "no PR listed": {"listed": False}, "stranger": {"author": "octo", "branch": "feature/x"},
                         "app PR kind switched off": {"env": {"APP_PR": ""}}}.items():
            out = self.orphan(**kw)
            self.assertEqual((out["rc"], out["action"]), ("0", "nothing"), f"{name}: {out['log']}")
            self.assertIn("no PR for", out["reason"], name)

    def test_an_unreadable_branch_is_an_error_not_a_close(self):
        out = self.orphan(ref_error=True)
        self.assertEqual(out["rc"], "1", out["log"])
        self.assertNotIn("action", out)

    def test_close_runs_in_the_write_job_with_the_workflow_token(self):
        step = _wf.step(JOBS["act"], "Close a PR whose head branch is gone")
        self.assertIn("if: needs.decide.outputs.action == 'close'", step)
        self.assertIn("GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}", step)
        self.assertEqual(len(_wf.run_lines(step)), 1)
        self.assertTrue(_wf.run_lines(step)[0].startswith('gh pr close "$PR" --repo "$REPO" --comment "Closed: the head branch'))
        self.assertNotIn("--delete-branch", step)


class StackedPinPrTest(unittest.TestCase):
    """The stacked-PR block of the step in real bash: wait for the PR below while it may still merge."""

    BLOCK = TEXT.split('          SUPERSEDED=""\n', 1)[1].split("          # Every required workflow must have run", 1)[0]
    BODY = _wf.dedent(_wf.function_source(TEXT, "required_state") + '          SUPERSEDED=""\n' + BLOCK)

    def stack(self, *, runs, below_date, open_prs, commits) -> subprocess.CompletedProcess:
        sb = Sandbox("stack-")
        try:
            sb.fixture("repos/O/fleet/actions/runs", {"workflow_runs": runs})
            sb.fixture("repos/O/fleet/pulls?state=open&per_page=100", open_prs)
            script = ("set -euo pipefail\nREPO=O/fleet; PR=12; KIND=pin; REQUIRED_WORKFLOWS='ci.yml'\n"
                      f"COMMITS={shlex.quote(json.dumps(commits))}\n"
                      'emit() { echo "action=$1 reason=$2"; }\n' + HELPERS + self.BODY + 'echo "superseded=$SUPERSEDED"\n')
            return sb.run(script, sb.env(REPO="O/fleet"))
        finally:
            sb.cleanup()

    def test_the_stacked_pr_waits_or_replaces_the_one_below(self):
        now = dt.datetime.now(dt.timezone.utc)

        def ago(hours: float) -> str:
            return (now - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        u, h = "u" * 40, "h" * 40

        def commits(date: str) -> list:
            return [{"sha": u, "commit": {"committer": {"date": date}}}, {"sha": h, "commit": {"committer": {"date": ago(0)}}}]

        def runs(status, conclusion):
            return [{"path": ".github/workflows/ci.yml", "status": status, "conclusion": conclusion, "created_at": "1"}]

        def prs(draft):
            return [{"number": 9, "head": {"sha": u}, "draft": draft}, {"number": 12, "head": {"sha": h}, "draft": False}]
        cases = {
            "below runs": (runs("in_progress", None), ago(0.5), False, "action=nothing reason=stacked on #9"),
            "below green, not merged": (runs("completed", "success"), ago(1), False, "action=nothing reason=stacked on #9"),
            "below without a run": ([], ago(1), False, "action=nothing reason=stacked on #9"),
            "below red": (runs("completed", "failure"), ago(1), False, "superseded=9"),
            "below 7 h old": (runs("in_progress", None), ago(7), False, "superseded=9"),
            "below a draft": (runs("in_progress", None), ago(1), True, "superseded=9"),
        }
        for name, (rs, date, draft, want) in cases.items():
            r = self.stack(runs=rs, below_date=date, open_prs=prs(draft), commits=commits(date))
            self.assertEqual(r.returncode, 0, f"{name}: {r.stdout}{r.stderr}")
            self.assertIn(want, r.stdout, name)
            if want.startswith("superseded"):
                self.assertNotIn("action=", r.stdout, name)
        # Not stacked (the PR below is merged and gone): no wait, nothing to close.
        r = self.stack(runs=runs("in_progress", None), below_date=ago(1), open_prs=[prs(False)[1]], commits=commits(ago(1)))
        self.assertEqual(r.stdout.strip(), "superseded=", r.stderr)

    def test_stacked_check_is_wired_into_the_flow(self):
        # After the hold check of breaking releases, before the required workflows of the own head.
        self.assertLess(SCRIPT.index('hold_once "breaking release: '), SCRIPT.index('BELOW="$(stacked_below "$PR"'))
        self.assertLess(SCRIPT.index('BELOW="$(stacked_below "$PR"'), SCRIPT.index(LOOP_FROM))
        self.assertIn("superseded: ${{ steps.check.outputs.superseded }}", TEXT)
        # Closing the PR below only after a merge, and after every merge step.
        self.assertIn("if: needs.decide.outputs.action == 'merge' && needs.decide.outputs.superseded != ''", TEXT)
        close = TEXT.index("- name: Close the pin PR below (stacked)")
        for name in ("- name: Merge (app)", "- name: Merge (without app)", "- name: Fast-forward (app)"):
            self.assertLess(TEXT.index(name), close, name)


class CheckAttachmentsTest(unittest.TestCase):
    """`check_attachments` (the API half) in real bash against a gh stand-in: SHA256SUMS of the release, actual at the head."""

    FN = _wf.function_source(TEXT, "check_attachments")

    def test_against_a_gh_stand_in(self):
        import hashlib
        files = {"stacks/p/release/c.py": b"new\n", "stacks/p/release/k.js": b"k\n", "stacks/p/config/k.js": b"k\n"}
        sums = "".join(f"{hashlib.sha256(v).hexdigest()}  {n}\n" for n, v in (("c.py", b"new\n"), ("k.js", b"k\n")))
        files["stacks/p/release/SHA256SUMS"] = sums.encode()
        pins = f"+    image: registry.example/o/app:v1.0.1@sha256:{'a' * 64}"
        entries = "O/app=stacks/p/release:* O/app=stacks/p/config:k.js"

        def run(changed: str, patches: str = pins, entry: str = entries, tamper: bool = False) -> subprocess.CompletedProcess:
            sb = Sandbox("attach-")
            try:
                sb.fixture("repos/O/app/releases/tags/v1.0.1", {"assets": [{"name": "SHA256SUMS", "id": 7}]})
                sb.fixture("repos/O/app/releases/assets/7", sums)
                for path, content in files.items():
                    text = "tampered\n" if tamper and path == "stacks/p/config/k.js" else content.decode()
                    sb.fixture(f"repos/O/fleet/contents/{path}?ref={'1' * 40}", text)
                script = (f"set -euo pipefail\nREPO=O/fleet; HEAD_SHA={'1' * 40}\n"
                          f"PIN_ATTACHMENTS={shlex.quote(entry)}\nPATCHES={shlex.quote(patches)}\nOTHERS={shlex.quote(changed)}\n"
                          + HELPERS + self.FN + "check_attachments O/app v1.0.1\n")
                return sb.run(script, sb.env(REPO="O/fleet"))
            finally:
                sb.cleanup()
        r = run("modified stacks/p/release/c.py\nadded stacks/p/release/SHA256SUMS")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("O/app v1.0.1: 2 attachments changed, 4 checked", r.stdout)
        # No pin to the tag, a file at the head tampered with, a file outside, an unknown release, a missing file.
        self.assertEqual(run("", patches=pins.replace("v1.0.1", "v1.0.0")).returncode, 1)
        r = run("", tamper=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("stacks/p/config/k.js does not match the SHA256SUMS of the release", r.stdout)
        self.assertEqual(run("added stacks/p/other.sh").returncode, 1)
        self.assertEqual(run("", entry="O/app=stacks/p/config:missing.js").returncode, 1)
        self.assertEqual(run("").returncode, 0)


class SourceRepositoryStepTest(unittest.TestCase):
    """Step `source`: the name of a pin PR's source repository, only its name (for the read token)."""

    SCRIPT = _wf.run_block(JOBS["decide"].split("- name: Source repository of a pin PR", 1)[1])

    def test_name_from_the_branch(self):
        for ref, want in (("pin/widget", "widget"), ("pin/gadget-v0.15.0", "gadget"), ("pin/tool-main-67b3c0f41402", "tool"),
                          ("pin/app-agg", "app-agg"), ("dependabot/pip/x", ""), ("pin/a;b", ""), ("pin/Tiny", "")):
            sb = Sandbox("source-")
            try:
                sb.fixture(f"repos/O/fleet/commits/{HEAD}/pulls", [{"number": 7, "head": {"ref": ref}}])
                p = sb.run(self.SCRIPT, sb.env(REPO="O/fleet", HEAD_SHA=HEAD))
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                with open(sb.output, encoding="utf-8") as fh:
                    self.assertEqual(fh.read(), f"name={want}\n", ref)
            finally:
                sb.cleanup()

    def test_a_head_that_is_no_sha_reads_nothing(self):
        sb = Sandbox("source-")
        try:
            p = sb.run(self.SCRIPT, sb.env(HEAD_SHA="main"))
            self.assertEqual(p.returncode, 0, p.stderr)
            with open(sb.output, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "name=\n")
            self.assertEqual(sb.read("calls"), "")
        finally:
            sb.cleanup()

    def test_read_token_for_the_source(self):
        """The source is read with the app's read token when there is one (private source repositories)."""
        self.assertIn('tok="${SOURCE_TOKEN:-$GH_TOKEN}"', SCRIPT)
        self.assertEqual(SCRIPT.count('GH_TOKEN="$tok" gh api "repos/$source/contents/'), 3)
        decide = JOBS["decide"]
        self.assertIn("SOURCE_TOKEN: ${{ steps.source-token.outputs.token }}", decide)
        token = _wf.step(decide, "App token to read the source repository")
        for line in ("if: steps.source.outputs.name != ''", "continue-on-error: true",
                     "repositories: ${{ steps.source.outputs.name }}", "permission-contents: read"):
            self.assertIn(line, token)
        self.assertNotIn(": write", token)
        self.assertLess(decide.index("id: source\n"), decide.index("id: source-token"))
        self.assertLess(decide.index("id: source-token"), decide.index("id: check"))


# ---------------------------------------------------------------------------------------------------------------
# waiting period without a registry date
# ---------------------------------------------------------------------------------------------------------------
def ago(days: float) -> str:
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def waiting_run(*, eco="docker", patch=None, seen_days_ago=1.0, cooldown=3,
                auto="github_actions go_modules docker", seen=None, predecessors=(), file="Dockerfile", hub_file=False,
                repo="O/app", calls=False, after=()) -> dict:
    """Dependabot PR #38 with a docker image of a registry without a date. predecessors: earlier Dependabot PRs for the
    search, each a dict with nr, days_ago (newest commit), patch (None: its files are an API error), optional branch,
    files, date; predecessors=None: the search is an API error."""
    patch = patch if patch is not None else _wf.DISTROLESS_PATCH
    branch = f"dependabot/{eco}/base/static-8ce6dd8"
    if seen is None:
        seen = ago(seen_days_ago)
    files = [{"status": "modified", "filename": file, "patch": patch}]
    if hub_file:        # a second file with a Docker Hub image only: no file of a sighting
        files.append({"status": "modified", "filename": "stacks/hub/compose.yaml",
                      "patch": "@@ -1 +1 @@\n-    image: postgres:18.6\n+    image: postgres:18.7\n"})
    fixtures = {f"repos/{repo}/pulls/38/files": files}
    if predecessors is not None:
        nodes = [{"number": 38, "headRefName": branch, "commits": {"nodes": [{"commit": {"committedDate": seen}}]},
                  "files": {"nodes": [{"path": file}]}}]
        for v in predecessors:
            nodes.append({"number": v["nr"], "headRefName": v.get("branch", f"dependabot/{eco}/group-{v['nr']}"),
                          "commits": {"nodes": [{"commit": {"committedDate": v.get("date") or ago(v["days_ago"])}}]},
                          "files": {"nodes": [{"path": p} for p in v.get("files", [file])]}})
            if v.get("patch") is not None:
                fixtures[f"repos/{repo}/pulls/{v['nr']}/files"] = [{"status": "modified", "filename": file, "patch": v["patch"]}]
        fixtures["graphql"] = {"data": {"search": {"nodes": nodes + [{}]}}}
    entry = {"package-ecosystem": eco.replace("_", "-"), "directory": "/"}
    if cooldown is not None:
        entry["cooldown"] = {"default-days": cooldown}
    commits = [{"author": {"login": "dependabot[bot]"}, "commit": {"message": "deps: bump base/static\n",
                                                                     "committer": {"date": seen}}}]
    commits += list(after)
    if after:       # the catch-up's second parent must be on the base
        fixtures[f"repos/{repo}/compare/{BASE_SHA}...main"] = {"status": "ahead"}
    return run_check(author="dependabot[bot]", branch=branch, repo=repo, pr=38, private=False, assoc="NONE", files=files,
                     commits=commits, fixtures=fixtures, yq={"updates": [entry]},
                     dby=f"version: 2\nupdates:\n  - package-ecosystem: {eco.replace('_', '-')}\n    directory: /\n",
                     env={"AUTO_ECOSYSTEMS": auto})


class WaitingPeriodTest(CheckCase):
    """Dependabot skips its cooldown for registries without a date and opens the PR at once; the auto-merge waits the
    cooldown from the first sighting (the newest commit)."""

    def test_waits_from_the_first_sighting(self):
        out = waiting_run(seen_days_ago=1)
        self.assertAction(out, "wait")
        self.assertIn(_wf.DISTROLESS_IMAGE[:80], out["reason"])
        self.assertIn("no registry date", out["reason"])
        self.assertIn("(3 days)", out["reason"])

    def test_merges_after_the_waiting_period(self):
        out = waiting_run(seen_days_ago=3.5)
        self.assertAction(out, "merge")
        self.assertIn("waiting period over", out["log"])

    def test_the_apps_catch_up_does_not_restart_the_wait(self):
        """A PR that waited three days is far behind the base; the app's catch-up merge becomes its newest commit. The
        wait counts from Dependabot's own commit, or the PR would wait forever."""
        def catch(days_ago):
            return catch_up(commit={"message": "Merge main into dependabot/docker/x [dependabot skip]",
                                    "committer": {"date": ago(days_ago)}})
        out = waiting_run(seen_days_ago=3.5, after=[catch(0.1)])
        self.assertAction(out, "merge")
        self.assertIn("waiting period over", out["log"])
        # Several catch-ups in a row: still Dependabot's commit counts.
        self.assertAction(waiting_run(seen_days_ago=7, after=[catch(4), catch(1)]), "merge")
        # Still young: waits, and counts from Dependabot's commit, not the catch-up.
        out = waiting_run(seen_days_ago=1, after=[catch(0.1)])
        self.assertAction(out, "wait")

    def test_a_dependabot_rebase_after_a_catch_up_restarts_the_wait(self):
        old = {"author": {"login": "dependabot[bot]"}, "commit": {"message": "deps: bump base/static\n",
                                                                   "committer": {"date": ago(0.5)}}}
        catch = catch_up(commit={"message": "Merge main into x [dependabot skip]", "committer": {"date": ago(3)}})
        self.assertAction(waiting_run(seen_days_ago=6, after=[catch, old]), "wait")

    def test_cooldown_from_the_dependabot_yml(self):
        self.assertAction(waiting_run(seen_days_ago=4, cooldown=7), "wait")
        self.assertAction(waiting_run(seen_days_ago=4, cooldown=None), "merge")      # Dependabot's default is 3

    def test_compose_waits_too(self):
        patch = ("@@ -1 +1 @@\n-    image: registry.test/x/app:1.1@sha256:" + "1" * 64 +
                 "\n+    image: registry.test/x/app:1.2@sha256:" + "2" * 64 + "\n")
        out = waiting_run(eco="docker_compose", patch=patch, seen_days_ago=0.5, auto="github_actions docker_compose")
        self.assertAction(out, "wait")

    def test_docker_hub_keeps_dependabots_cooldown(self):
        self.assertAction(waiting_run(patch=_wf.HUB_PATCH, seen_days_ago=0.1), "merge")

    def test_an_unreadable_sighting_means_by_hand(self):
        out = waiting_run(seen="")
        self.assertAction(out, "comment")
        self.assertIn("waiting period not checkable", out["reason"])

    def test_without_a_required_check_the_comment_stays(self):
        """docker is not in auto_ecosystems: by hand, the waiting period does not hide that."""
        out = waiting_run(auto="github_actions go_modules")
        self.assertAction(out, "comment")
        self.assertIn('no required check verifies "docker"', out["reason"])

    # --- first sighting across PRs: a group PR replaces earlier ones that carried the same digest
    def group(self, **kw) -> dict:
        kw.setdefault("seen_days_ago", 0.5)
        return waiting_run(eco="docker_compose", patch=_wf.VALKEY_NEW, file="stacks/app/compose.yaml",
                           auto="github_actions docker_compose", **kw)

    def test_a_replaced_group_pr_waits_from_the_first_sighting(self):
        """The digest was first seen in #1244 3.5 days ago: the wait is over, it merges."""
        other = "+    image: registry.test/x/gateway:9.10.2\n"
        out = self.group(predecessors=[{"nr": 1257, "days_ago": 1.5, "patch": _wf.VALKEY_NEW},
                                       {"nr": 1244, "days_ago": 3.5, "patch": _wf.VALKEY_NEW + other}])
        self.assertAction(out, "merge")
        self.assertIn("earlier sighting: #1244", out["log"])
        self.assertNotIn("registry.test/x/gateway", out["log"])        # only this PR's images
        self.assertIn("waiting period over: " + _wf.VALKEY_REF, out["log"])

    def test_the_search_covers_dependabot_prs_of_the_window(self):
        """One search: this repository, Dependabot's PRs, created in the last 14 days (twice a longer cooldown)."""
        for cooldown, days in ((3, 14), (10, 20)):
            before = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%d")
            out = self.group(cooldown=cooldown, predecessors=[])
            after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%d")
            search = [z for z in out["calls"].splitlines() if z.startswith("api graphql")]
            self.assertEqual(len(search), 1, out["calls"])
            self.assertTrue(any(f"q=repo:O/app is:pr author:app/dependabot created:>={d}" in search[0] for d in {before, after}),
                            search[0])
            self.assertIn("search(query: $q, type: ISSUE, first: 100)", search[0])

    def test_a_predecessor_shortens_the_wait_only_up_to_its_sighting(self):
        when = ago(1.5)
        out = self.group(predecessors=[{"nr": 1257, "date": when, "patch": _wf.VALKEY_NEW}])
        self.assertAction(out, "wait")
        self.assertIn(f"first seen {when},", out["reason"])          # the predecessor's commit, not the own one

    def test_a_new_digest_starts_a_new_clock(self):
        """The predecessor carried another digest of the same tag: the clock starts with this PR."""
        other, own = _wf.VALKEY_NEW.replace("3ad5a213", "0bad0bad"), ago(0.5)
        out = self.group(seen=own, predecessors=[{"nr": 1244, "days_ago": 3.5, "patch": other}])
        self.assertAction(out, "wait")
        self.assertIn(f"first seen {own},", out["reason"])

    def test_without_a_predecessor_as_before(self):
        out = self.group(predecessors=[])
        self.assertAction(out, "wait")
        self.assertIn("earlier Dependabot PRs with a file of " + _wf.VALKEY_REF + ": 0", out["log"])

    def test_predecessors_outside_the_sighting_do_not_count(self):
        """Not docker, another file (also one of this PR without such an image), a newer commit: no sighting, and no
        files read (no fixture -- a read would be an API error and `nothing`)."""
        out = self.group(hub_file=True, predecessors=[
            {"nr": 1230, "days_ago": 3.5, "patch": None, "files": ["stacks/hub/compose.yaml"]},
            {"nr": 1256, "days_ago": 3.5, "branch": "dependabot/pip/x-1.0", "patch": None},
            {"nr": 1226, "days_ago": 3.5, "files": ["stacks/other/compose.yaml"], "patch": None},
            {"nr": 1263, "days_ago": 0.1, "patch": None}])
        self.assertAction(out, "wait")

    def test_an_api_error_means_not_checkable(self):
        for predecessors in (None, [{"nr": 1244, "days_ago": 3.5, "patch": None}]):     # the search, the files
            out = self.group(predecessors=predecessors)
            self.assertAction(out, "nothing")
            self.assertIn("waiting period not checkable", out["reason"])

    def test_the_own_wait_over_needs_no_search(self):
        out = self.group(seen_days_ago=3.5, predecessors=None)
        self.assertAction(out, "merge")
        self.assertNotIn("graphql", out["calls"])


# ---------------------------------------------------------------------------------------------------------------
# jobs: rights, conditions, commands
# ---------------------------------------------------------------------------------------------------------------
# The one case pattern of `delete-branch`, exact line only.
VERDICT_LINE = '*"Reference does not exist (HTTP 422)"* | *"(HTTP 404)"*) echo "branch $BRANCH is already gone"; exit 0 ;;'
WRITE = re.compile(r"^      [a-z-]+: write\b", re.M)


def permissions(body: str) -> dict[str, str]:
    m = re.search(r"^    permissions:\n((?:      [a-z-]+: [a-z]+.*\n)+)", body, re.M)
    return {} if not m else {k: v.split()[0] for k, v in (z.strip().split(": ", 1) for z in m.group(1).splitlines())}


class JobRightsTest(unittest.TestCase):
    def test_workflow_level_permissions_are_empty(self):
        self.assertIn("\npermissions: {}\n", TEXT.split("\njobs:\n", 1)[0])

    def test_rights_per_job(self):
        want = {
            "collect": {"pull-requests": "read"},
            "dispatch": {"actions": "write"},
            "decide": {"contents": "read", "pull-requests": "read", "checks": "read", "actions": "read"},
            "act": {"contents": "write", "pull-requests": "write", "actions": "write"},
            "confirm-merged": {"pull-requests": "read"},
            "delete-branch": {"contents": "write"},
            "rebuild-check": {"contents": "read", "packages": "read", "pull-requests": "read"},
            "rebuild-dispatch": {"actions": "write"},
            "post-merge": {"actions": "write"},
        }
        self.assertEqual(sorted(JOBS), sorted(want))
        for name, rights in want.items():
            self.assertEqual(permissions(JOBS[name]), rights, name)

    def test_a_job_with_write_permission_holds_no_logic(self):
        """A write job calls only commands of an allow list (the rule in the header of the workflow). `dispatch` holds
        exactly `actions: write` and nothing else."""
        allowed = ("echo", "printf", "gh pr merge", "gh pr comment", "gh pr update-branch", "gh workflow run",
                   'gh pr ready "$PR" --repo "$REPO" --undo',
                   'gh api "repos/$REPO/issues/$PR/labels" -f "labels[]=waiting-period"',
                   'gh api "repos/$REPO/git/refs/heads/$BASE"', 'gh api "repos/$REPO/git/refs/heads/$BRANCH"',
                   'gh api "repos/$REPO/merges"',
                   # A conflicting pin PR set up again: read the branch, one tree request that `decide` made, one commit
                   # on the base head, the branch moved onto it (the `refs/heads/$BRANCH` entry above).
                   'gh api "repos/$REPO/git/ref/heads/$BRANCH" -q', 'gh api "repos/$REPO/git/trees"', 'gh api "repos/$REPO/git/commits"',
                   '{ echo "branch $BRANCH moved, nothing changed"',
                   # `delete-branch` reads the exact ref right before its DELETE: not at the merged head, it stays.
                   'gh api "repos/$REPO/git/ref/heads/$BRANCH" -q \'.object.sha\' 2>&1', '[ -n "$HEAD_SHA" ]',
                   '[ "$NOW" = "$HEAD_SHA" ]', '{ echo "branch $BRANCH is not at the merged head', '}',
                   'gh pr close "$BELOW" --repo "$REPO" --delete-branch --comment',
                   'gh pr close "$PR" --repo "$REPO" --comment',
                   # `delete-branch` judges the answer of its one DELETE: an already deleted branch is fine.
                   'case "$OUT" in', "esac", 'echo "$OUT"', "exit")
        with_write = {n: b for n, b in JOBS.items() if WRITE.search(b)}
        self.assertEqual(sorted(with_write), ["act", "delete-branch", "dispatch", "post-merge", "rebuild-dispatch"])
        for name, body in with_write.items():
            lines = _wf.run_lines(body)
            self.assertTrue(lines, name)
            violations = []
            for line in lines:
                if line == VERDICT_LINE:
                    continue
                for part in re.split(r"\$\(|`|&&|\|\||[;|(]", line):
                    words = part.split(")", 1)[0].split()
                    while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
                        words.pop(0)
                    if words and not any(" ".join(words).startswith(a) for a in allowed):
                        violations.append(f"{' '.join(words[:3])}   (in: {line[:70]})")
            with self.subTest(name):
                self.assertEqual(violations, [], f"job `{name}` holds write permission and calls more than the allow list")
        self.assertNotRegex(JOBS["collect"], WRITE)
        self.assertNotRegex(JOBS["decide"], WRITE)
        self.assertIn("    permissions:\n      actions: write\n    strategy:", JOBS["dispatch"])

    def test_no_job_checks_out_code_and_the_trigger_is_workflow_call_only(self):
        self.assertNotIn("actions/checkout", TEXT)
        head = TEXT.split("\njobs:\n", 1)[0]
        self.assertRegex(head, r"\non:\n  workflow_call:\n")
        for trigger in ("pull_request", "push:", "schedule:", "workflow_run:", "workflow_dispatch:"):
            self.assertNotRegex(head.split("\non:\n", 1)[1], rf"^  {re.escape(trigger)}", trigger)


class ActJobTest(unittest.TestCase):
    ACT = JOBS["act"]

    def test_fast_forward_then_squash_as_the_fallback(self):
        ff = _wf.step(self.ACT, "Fast-forward (app)")
        self.assertIn("if: needs.decide.outputs.action == 'merge' && env.WITH_APP == 'true' && "
                      "needs.decide.outputs.merge_way == 'ff'", ff)
        self.assertIn("continue-on-error: true", ff)
        self.assertIn("GH_TOKEN: ${{ steps.app.outputs.token }}", ff)
        self.assertIn('gh api "repos/$REPO/git/refs/heads/$BASE" -X PATCH -f sha="$HEAD_SHA" -F force=false', ff)
        # The only forced write of the workflow is the set-up of a conflicting pin PR (its own step, a pin branch).
        self.assertEqual(TEXT.count("force=true"), 1)
        self.assertIn("force=true", _wf.step(self.ACT, "Set a conflicting pin PR up again (app)"))
        squash = _wf.step(self.ACT, "Merge (app)")
        self.assertIn("(needs.decide.outputs.merge_way != 'ff' || steps.ff.outcome == 'failure')", squash)
        self.assertIn("--squash --delete-branch --match-head-commit", squash)
        self.assertLess(self.ACT.index("- name: Fast-forward (app)"), self.ACT.index("- name: Merge (app)"))
        self.assertIn("    outputs:\n      ff: ${{ steps.ff.outcome }}\n", self.ACT)
        # Without the app nothing changes: the plain squash and the follow-up.
        without = _wf.step(self.ACT, "Merge (without app)")
        self.assertIn("env.WITH_APP != 'true'", without)
        self.assertNotIn("merge_way", without)

    def test_the_merged_head_is_the_checked_head(self):
        # The merged head is the checked one from `decide` -- in a dispatched run there is no workflow_run.
        part = TEXT.split("\n  act:", 1)[1]
        self.assertNotIn("github.event.workflow_run.head_sha", part)
        # Fast-forward, squash with and without the app, the new check after a refused merge, and `confirm-merged`,
        # which compares the merged head.
        self.assertEqual(part.count("HEAD_SHA: ${{ needs.decide.outputs.sha }}"), 6)

    def test_a_refused_merge_checks_the_head_again_once(self):
        """TinySesam #667: two PRs merged in the same minute, the squash of the second was refused ("24 of 24 required
        status checks are expected", the PR BEHIND), and nothing checked the head again until the six-hour run 14 h
        later. A refused squash (with or without the app) starts one new check of exactly this head at once; a
        dispatched run does not start another (no loop)."""
        again = _wf.step(self.ACT, "Check the head again after a refused merge")
        for cond in ("failure()", "needs.decide.outputs.action == 'merge'", "github.event_name != 'workflow_dispatch'",
                     "needs.decide.outputs.workflow_file != ''",
                     "(steps.squash.outcome == 'failure' || steps.squash-plain.outcome == 'failure')"):
            self.assertIn(cond, again.split("env:", 1)[0])
        self.assertIn("        id: squash\n", _wf.step(self.ACT, "Merge (app)"))
        self.assertIn("        id: squash-plain\n", _wf.step(self.ACT, "Merge (without app)"))
        self.assertNotIn("steps.ff.outcome == 'failure' ||", again)       # a refused fast-forward squashes, no new check
        self.assertIn("GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}", again)
        self.assertIn("FILE: ${{ needs.decide.outputs.workflow_file }}", again)
        self.assertIn("    outputs:\n", JOBS["decide"])
        self.assertIn("workflow_file: ${{ steps.check.outputs.workflow_file }}", JOBS["decide"])
        self.assertIn("WORKFLOW_REF: ${{ github.workflow_ref }}", _wf.step(JOBS["decide"], "Check origin, verification and required workflows"))
        # After every merge step, before the follow-ups.
        self.assertLess(self.ACT.index("- name: Merge (without app)"), self.ACT.index("- name: Check the head again after a refused merge"))
        body = _wf.run_block(again)
        sb = Sandbox("again-")
        try:
            sb.stub("gh", '#!/bin/sh\necho "$*" >> "$GH_CALLS"\n')
            p = sb.run(body, sb.env(FILE="dependabot-auto-merge.yml", DEFAULT_BRANCH="main", HEAD_SHA=HEAD))
            calls = sb.read("calls").splitlines()
        finally:
            sb.cleanup()
        self.assertEqual((p.returncode, calls), (0, [
            f"workflow run dependabot-auto-merge.yml --repo O/repo --ref main -f head_sha={HEAD}"]))

    def test_decide_names_the_callers_workflow_file(self):
        ref = "O/repo/.github/workflows/dependabot-auto-merge.yml@refs/heads/main"
        out = run_check(env={"WORKFLOW_REF": ref})
        self.assertEqual((out["action"], out["workflow_file"]), ("merge", "dependabot-auto-merge.yml"), out["log"])
        # Also when nothing is done (every emit carries it), and empty for a ref of another form.
        out = run_check(env={"WORKFLOW_REF": ref}, ci_status="in_progress")
        self.assertEqual((out["action"], out["workflow_file"]), ("nothing", "dependabot-auto-merge.yml"), out["log"])
        out = run_check(env={"WORKFLOW_REF": "O/repo/.github/workflows/x;y.yml@refs/heads/main"})
        self.assertEqual((out["action"], out["workflow_file"]), ("merge", ""), out["log"])

    def test_which_actions_run_the_job(self):
        self.assertIn("""if: contains(fromJSON('["merge", "comment", "update", "repin", "hold", "wait", "close"]'), needs.decide.outputs.action)""",
                      self.ACT)
        token = _wf.step(self.ACT, "App token (only this repository, only the three permissions)")
        self.assertIn("needs.decide.outputs.action != 'comment' && needs.decide.outputs.action != 'wait' && "
                      "needs.decide.outputs.action != 'close'", token)
        for name in ("permission-contents: write", "permission-pull-requests: write", "permission-workflows: write"):
            self.assertIn(name, token)

    def test_the_app_prs_release_automation(self):
        self.assertIn('gh workflow run release.yml --repo "$REPO" --ref "$DEFAULT_BRANCH" -f automatik="$FOLLOW_UP" '
                      '-f version="$VERSION"', TEXT)
        self.assertIn("if: needs.decide.outputs.action == 'merge' && needs.decide.outputs.follow_up != ''", TEXT)

    def test_bring_a_dependabot_branch_up_by_merge_commit_never_by_rebase(self):
        rebase = _wf.step(self.ACT, "Bring an outdated branch up (app)")
        merge = _wf.step(self.ACT, "Bring a Dependabot branch up (app, merge commit)")
        self.assertIn("&& !startsWith(needs.decide.outputs.branch, 'dependabot/')", rebase)
        self.assertEqual(_wf.run_lines(rebase), ['gh pr update-branch "$PR" --repo "$REPO" --rebase'])
        self.assertIn("if: needs.decide.outputs.action == 'update' && env.WITH_APP == 'true' && "
                      "startsWith(needs.decide.outputs.branch, 'dependabot/')", merge)
        self.assertIn("GH_TOKEN: ${{ steps.app.outputs.token }}", merge)
        self.assertEqual(_wf.run_lines(merge), [
            'gh api "repos/$REPO/merges" -f base="$BRANCH" -f head="$BASE" '
            '-f commit_message="Merge $BASE into $BRANCH [dependabot skip]" > /dev/null'])
        self.assertNotIn("update-branch", merge)
        # The mark the commit carries is the one the check lets through.
        self.assertIn("[dependabot skip]", merge)

    def test_hold_explains_and_makes_a_draft(self):
        hold = _wf.step(self.ACT, "Hold a breaking release (draft)")
        self.assertIn("if: needs.decide.outputs.action == 'hold'", hold)
        self.assertIn("GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}", hold)
        lines = _wf.run_lines(hold)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith('gh pr comment "$PR" --repo "$REPO" --body "⏸️ No auto-merge, held as a draft: $REASON.'))
        self.assertEqual(lines[1], 'GH_TOKEN="${APP_TOKEN:-$GH_TOKEN}" gh pr ready "$PR" --repo "$REPO" --undo')
        # The comment comes from github-actions[bot] -- the account `already_said` looks for.
        self.assertIn('select(.user.login == "github-actions[bot]"', TEXT)

    def test_comment_and_label(self):
        say = _wf.step(self.ACT, "Say why by hand")
        self.assertIn("if: needs.decide.outputs.action == 'comment'", say)
        self.assertEqual(_wf.run_lines(say), [
            'gh pr comment "$PR" --repo "$REPO" --body "⚠️ Not merged automatically: $REASON. Please review and merge by hand."'])
        label = _wf.step(self.ACT, "Mark the waiting period (label)").split("\n\n", 1)[0]
        self.assertIn("if: needs.decide.outputs.action == 'wait'", label)
        self.assertIn('gh api "repos/$REPO/issues/$PR/labels" -f "labels[]=waiting-period"', label)
        self.assertNotIn("merge", label)

    def test_merge_without_app_in_bash(self):
        body = _wf.run_block(_wf.step(self.ACT, "Merge (without app)"))
        sb = Sandbox("merge-")
        try:
            sb.stub("gh", '#!/bin/sh\necho "$*" >> "$GH_CALLS"\n')
            p = sb.run(body, sb.env(PR="7", HEAD_SHA=HEAD))
            calls = sb.read("calls").splitlines()
        finally:
            sb.cleanup()
        self.assertEqual((p.returncode, calls), (0, [f"pr merge 7 --repo O/repo --squash --delete-branch --match-head-commit {HEAD}"]))

    def test_post_merge_job_dispatches_each_checked_workflow(self):
        job = JOBS["post-merge"]
        self.assertIn("    needs: [decide, act]\n", job)
        for cond in ("needs.act.result == 'success'", "needs.decide.outputs.action == 'merge'",
                     "needs.decide.outputs.with_app != 'true'", "needs.decide.outputs.post_merge != '[]'"):
            self.assertIn(cond, job)
        self.assertIn("workflow: ${{ fromJSON(needs.decide.outputs.post_merge) }}", job)
        self.assertEqual(_wf.run_lines(job), ['gh workflow run "$WORKFLOW" --repo "$REPO" --ref "$DEFAULT_BRANCH"'])
        # the list comes checked from decide (valid_inputs) as a JSON array
        self.assertIn("post_merge: ${{ steps.check.outputs.post_merge }}", TEXT)
        self.assertIn("with_app: ${{ steps.check.outputs.with_app }}", TEXT)


class ConfirmAndDeleteTest(unittest.TestCase):
    CONFIRM = JOBS["confirm-merged"]
    DELETE = JOBS["delete-branch"]

    def test_delete_only_after_the_shown_merge(self):
        self.assertIn("    if: needs.act.outputs.ff == 'success'\n", self.CONFIRM)
        self.assertIn("    permissions:\n      pull-requests: read\n    outputs:", self.CONFIRM)
        self.assertIn("    needs: confirm-merged\n    if: needs.confirm-merged.outputs.branch != ''\n", self.DELETE)
        self.assertIn("    permissions:\n      contents: write\n    steps:", self.DELETE)
        # One read of the exact ref, one DELETE plus the verdict on its answer (behaviour: the tests below).
        self.assertIn("      sha: ${{ steps.merged.outputs.sha }}\n", self.CONFIRM)
        self.assertIn("          HEAD_SHA: ${{ needs.confirm-merged.outputs.sha }}\n", self.DELETE)
        self.assertEqual(_wf.run_lines(self.DELETE), [
            'NOW="$(gh api "repos/$REPO/git/ref/heads/$BRANCH" -q \'.object.sha\' 2>&1)" || NOW=""',
            '[ -n "$HEAD_SHA" ] && [ "$NOW" = "$HEAD_SHA" ] || { echo "branch $BRANCH is not at the merged head '
            '${HEAD_SHA:-?}, now ${NOW:-gone or unreadable} — it stays"; exit 0; }',
            'OUT="$(gh api "repos/$REPO/git/refs/heads/$BRANCH" -X DELETE 2>&1)" && exit 0', 'case "$OUT" in',
            VERDICT_LINE, 'esac', 'echo "$OUT"', 'exit 1'])

    def delete(self, answer: str, rc: int, now: str | None = HEAD, now_rc: int = 0,
               head: str = HEAD) -> tuple[subprocess.CompletedProcess, list[str]]:
        """The step "Delete the head branch" in real bash with a gh stand-in. `now`: what the exact-ref read prints
        (stdout on success, the error text otherwise), `answer`/`rc`: the answer of the DELETE. Returns the run and the
        gh calls made."""
        body = "\n".join(_wf.run_lines(self.DELETE))
        with tempfile.TemporaryDirectory(prefix="delete-") as d:
            gh, calls = os.path.join(d, "gh"), os.path.join(d, "calls")
            with open(gh, "w", encoding="utf-8") as fh:
                fh.write('#!/bin/bash\nprintf "%s\\n" "$*" >> "$CALLS"\n'
                         'if [ "$*" = "api repos/o/r/git/ref/heads/dependabot/x -q .object.sha" ]; then\n'
                         f"  printf %s\\\\n {shlex.quote(now or '')}\n  exit {now_rc}\nfi\n"
                         '[ "$*" = "api repos/o/r/git/refs/heads/dependabot/x -X DELETE" ] || exit 99\n'
                         f"printf %s\\\\n {shlex.quote(answer)} >&2\nexit {rc}\n")
            os.chmod(gh, 0o755)
            r = subprocess.run(["bash", "-e", "-c", body], capture_output=True, text=True, timeout=30,
                               env={"PATH": d + ":" + os.environ["PATH"], "REPO": "o/r", "BRANCH": "dependabot/x",
                                    "HEAD_SHA": head, "CALLS": calls})
            with open(calls, encoding="utf-8") as fh:
                return r, fh.read().splitlines()

    def test_a_branch_taken_again_stays(self):
        # Moved on (a pin bot pushed a new head and opened a new PR before this job got a runner), gone, unreadable, or
        # no merged head from confirm-merged: no DELETE at all.
        for kw in (dict(now="b" * 40), dict(now="", now_rc=0), dict(now="gh: Not Found (HTTP 404)", now_rc=1),
                   dict(now="gh: Server Error (HTTP 500)", now_rc=1), dict(head="")):
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                r, calls = self.delete("", 0, **kw)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("it stays", r.stdout)
                self.assertEqual(calls, ["api repos/o/r/git/ref/heads/dependabot/x -q .object.sha"])
        r, calls = self.delete("", 0)
        self.assertEqual((r.returncode, len(calls)), (0, 2), r.stdout + r.stderr)
        self.assertEqual(calls[1], "api repos/o/r/git/refs/heads/dependabot/x -X DELETE")

    def test_an_already_deleted_branch_is_a_success(self):
        # Dependabot may delete its branch seconds after the merge: "Reference does not exist (HTTP 422)" is the result.
        self.assertEqual(self.delete("", 0)[0].returncode, 0)
        for answer in ("gh: Reference does not exist (HTTP 422)", "gh: Not Found (HTTP 404)"):
            r = self.delete(answer, 1)[0]
            self.assertEqual(r.returncode, 0, (answer, r.stdout, r.stderr))
            self.assertIn("already gone", r.stdout)

    def test_every_other_error_stays_red(self):
        # No blanket ignore: another 422 text, the right text with another status, 403, 500, an empty answer.
        for answer in ("gh: Validation Failed (HTTP 422)", "gh: Cannot delete the default branch (HTTP 422)",
                       "gh: Reference does not exist (HTTP 403)", "gh: Resource not accessible by integration (HTTP 403)",
                       "gh: Server Error (HTTP 500)", ""):
            r = self.delete(answer, 1)[0]
            self.assertEqual(r.returncode, 1, (answer, r.stdout, r.stderr))
            self.assertIn(answer, r.stdout)

    def confirm(self, *, merged=True, ref="doku/x", sha=HEAD, open_prs=0, branch="doku/x", pr_missing=False,
                open_heads=0):
        sb = Sandbox("confirm-")
        try:
            if not pr_missing:
                sb.fixture("repos/O/repo/pulls/7", {"merged": merged, "head": {"ref": ref, "sha": sha}})
            sb.fixture("repos/O/repo/pulls", [{"number": i} for i in range(open_prs)])
            # open PRs with the branch as head (the exact query, so the base query above does not answer it)
            sb.fixture(f"repos/O/repo/pulls?state=open&head=O:{branch}&per_page=100",
                       [{"number": i} for i in range(open_heads)])
            p = sb.run(_wf.run_block(_wf.step(self.CONFIRM, "PR shown as merged?")),
                       sb.env(PR="7", HEAD_SHA=HEAD, BRANCH=branch))
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            return sb.read("out"), p.stdout
        finally:
            sb.cleanup()

    def test_confirm_merged_in_bash(self):
        self.assertEqual(self.confirm()[0], f"branch=doku/x\nsha={HEAD}\n")
        for kw, part in ((dict(merged=False), "not shown as merged"),
                         (dict(sha="b" * 40), "not shown as merged"),            # the PR moved on: main got the old head
                         (dict(ref="doku/y"), "not shown as merged"),
                         (dict(pr_missing=True), "unreadable"),
                         (dict(open_prs=1), "open PRs on doku/x as base: 1"),
                         # taken again: a pin bot pushed a new head to the same name and opened a new PR
                         (dict(open_heads=1), "open PRs with doku/x as head: 1"),
                         (dict(branch=""), "no PR or branch")):
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                out, log = self.confirm(**kw)
                self.assertEqual(out, "")
                self.assertIn(part, log)


class StepShapeTest(unittest.TestCase):
    def test_collect_lets_only_shas_into_the_matrix(self):
        """The filter of `collect`, run with jq: junk and blank lines fall out, empty gives []."""
        command = re.search(r'JSON="\$\((printf .*)\)"\n', TEXT).group(1)
        a, b = "a" * 40, "0123456789abcdef0123456789abcdef01234567"
        for heads, want in ((f"{a}\n{b}", f'["{a}","{b}"]'), ("", "[]"),
                            (f"{a}\n$(rm)\n{a}x\n{a.upper()}", f'["{a}"]')):
            r = subprocess.run(["bash", "-c", command], env={"HEADS": heads, "PATH": os.environ["PATH"]},
                               capture_output=True, text=True, timeout=30)
            self.assertEqual((r.returncode, r.stdout.strip()), (0, want), (heads, r.stderr))

    def test_collect_takes_dependabot_app_and_docs_prs_that_are_no_draft(self):
        filt = re.search(r"-q '(\.\[\] \| select\(\.head\.repo.*?\.head\.sha)'", TEXT, re.S).group(1)

        def pr(login, ref, sha, draft=False):
            return {"user": {"login": login}, "draft": draft, "head": {"ref": ref, "sha": sha, "repo": {"full_name": "o/r"}},
                    "base": {"repo": {"full_name": "o/r"}}}
        prs = [pr("dependabot[bot]", "dependabot/pip/x", "1"), pr(APP, "pin/x-v1", "2"), pr(APP, "release/v1.0.1", "3"),
               pr(APP, "other", "4"), pr("octo", "pin/x", "5"),
               pr("octo", "doku/x", "6"), pr("octo", "docs/x", "7"), pr("octo", "backlog", "8"), pr("octo", "doku/y", "9", True),
               pr("octo", "feat/x", "10"), pr("octo", "backlog-old", "11"),
               pr("dependabot[bot]", "dependabot/pip/b", "12", True), pr(APP, "pin/x-1", "13", True)]
        # A PR from a fork (head repository differs) is never listed.
        fork = pr("dependabot[bot]", "dependabot/pip/f", "14")
        fork["head"]["repo"]["full_name"] = "fork/r"
        r = subprocess.run(["jq", "-r", filt], input=json.dumps(prs + [fork]), capture_output=True, text=True, timeout=30,
                           env=dict(os.environ, APP_LOGIN=APP))
        self.assertEqual((r.returncode, r.stdout.split()), (0, ["1", "2", "3", "6", "7", "8"]), r.stderr)
        self.assertIn('gh workflow run "$FILE" --repo "$REPO" --ref "$GITHUB_REF_NAME" -f head_sha="$SHA"', TEXT)
        self.assertIn("sha: ${{ fromJSON(needs.collect.outputs.heads) }}", TEXT)
        self.assertIn("if: needs.collect.outputs.heads != '' && needs.collect.outputs.heads != '[]'", TEXT)
        self.assertIn("github.event_name == 'schedule' &&\n      (github.event.schedule == '41 */6 * * *' || "
                      "github.event.schedule == '11 3,9,15,21 * * *')", TEXT)

    def test_shellcheck_over_every_step(self):
        self.assertIsNotNone(shutil.which("shellcheck"), "shellcheck is missing -- the CI needs it")
        blocks, lines = [], TEXT.split("\n")
        for i, z in enumerate(lines):
            if z.strip() == "run: |":
                indent = len(z) - len(z.lstrip()) + 2
                body = []
                for z2 in lines[i + 1:]:
                    if z2.strip() and len(z2) - len(z2.lstrip()) < indent:
                        break
                    body.append(z2[indent:])
                blocks.append("\n".join(body))
        self.assertGreaterEqual(len(blocks), 14)
        for block in blocks:
            r = subprocess.run(["shellcheck", "-s", "bash", "-"], input="#!/bin/bash\n" + block, capture_output=True,
                               text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout)


class LoadNoteTest(unittest.TestCase):
    """The step "Load at failure": only in jobs without write permission, last in its job, equal to scripts/load-note.sh."""

    def body_of_script(self) -> str:
        with open(_wf.LOAD_NOTE, encoding="utf-8") as fh:
            return fh.read().split("# >>> body\n", 1)[1].split("# <<< body", 1)[0]

    def test_only_in_jobs_without_write_permission(self):
        with_note = sorted(n for n, b in JOBS.items() if "load-at-failure" in b)
        self.assertEqual(with_note, ["collect", "confirm-merged", "decide", "rebuild-check"])
        for name in with_note:
            self.assertNotRegex(JOBS[name], WRITE, name)
            self.assertIn("      - name: Load at failure\n        if: failure()\n", JOBS[name])
            # the last step of the job
            self.assertNotIn("      - name:", JOBS[name].split("Load at failure", 1)[1])

    def test_every_copy_is_the_body_of_the_script(self):
        want = self.body_of_script()
        copies = 0
        for name, body in JOBS.items():
            if "# >>> load note" not in body:
                continue
            copy = body.split("# >>> load note\n", 1)[1].split("          # <<< load note", 1)[0]
            self.assertEqual(_wf.dedent(copy), want, name)
            copies += 1
        self.assertEqual(copies, 4)
        self.assertNotIn("${{", want)

    def test_the_note_never_fails_the_job_and_runs_in_bash(self):
        with tempfile.TemporaryDirectory(prefix="note-") as d:
            summary = os.path.join(d, "summary")
            p = subprocess.run(["bash", "-c", self.body_of_script()], capture_output=True, text=True, timeout=30,
                               env=dict(os.environ, GITHUB_STEP_SUMMARY=summary, RUNNER_NAME="r1"))
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertRegex(p.stdout, r"^load-at-failure: runner=r1 · host=")
            self.assertIn("::notice title=load-at-failure::", p.stdout)
            with open(summary, encoding="utf-8") as fh:
                self.assertIn("load-at-failure: runner=r1", fh.read())
            # An unwritable summary is no reason to fail.
            p = subprocess.run(["bash", "-c", self.body_of_script()], capture_output=True, text=True, timeout=30,
                               env=dict(os.environ, GITHUB_STEP_SUMMARY=os.path.join(d, "no", "such", "dir")))
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("job summary not writable", p.stdout)


if __name__ == "__main__":
    unittest.main()
