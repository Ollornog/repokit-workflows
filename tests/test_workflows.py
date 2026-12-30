"""Structure of the reusable workflows: what a caller relies on and what keeps them safe to call.

Plain text checks without a YAML parser (stdlib only): the files are read line by line.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows"
REUSABLE = ["auto-merge.yml", "repeat-gate.yml", "repeat-compare.yml"]
SHA_PIN = re.compile(r"^\s*(?:-\s+)?uses:\s*([\w.-]+/[\w./-]+)@([0-9a-f]{40})\s+#\s*v\d")
LOAD_NOTE = ROOT / "scripts" / "load-note.sh"


def text(name: str) -> str:
    return (WF / name).read_text(encoding="utf-8")


def jobs(t: str) -> dict[str, str]:
    """Job name -> body (up to the next job at two spaces of indentation)."""
    part = t.split("\njobs:\n", 1)[1]
    return {m.group(1): m.group(2)
            for m in re.finditer(r"^  ([a-z0-9_-]+):\n(.*?)(?=^  [a-z0-9_-]+:\n|\Z)", part, re.M | re.S)}


def run_blocks(body: str) -> list[str]:
    """The text of every `run: |` block of a job body."""
    lines, out = body.split("\n"), []
    for i, z in enumerate(lines):
        if z.strip() == "run: |":
            indent = len(z) - len(z.lstrip()) + 2
            block = []
            for z2 in lines[i + 1:]:
                if z2.strip() and len(z2) - len(z2.lstrip()) < indent:
                    break
                block.append(z2[indent:])
            out.append("\n".join(block))
    return out


def inputs_declared(t: str) -> list[str]:
    head = t.split("\n    inputs:\n", 1)
    if len(head) < 2:
        return []
    block = re.split(r"\n    (?:secrets|outputs):\n|\npermissions:", head[1], maxsplit=1)[0]
    return re.findall(r"^      ([a-z0-9_]+):\s*$", block, re.M)


class ReusableTest(unittest.TestCase):
    def test_only_workflow_call(self):
        for name in REUSABLE:
            t = text(name)
            on = t.split("\non:\n", 1)[1].split("\n\n", 1)[0]
            self.assertEqual(re.findall(r"^  ([a-z_]+):", on, re.M), ["workflow_call"], name)

    def test_no_concurrency_in_called_workflows(self):
        # A group in caller and callee alike deadlocks; the caller owns the group.
        for name in REUSABLE:
            self.assertNotRegex(text(name), r"(?m)^\s*concurrency:", name)

    def test_top_level_permissions_empty_and_every_job_sets_its_own(self):
        for name in REUSABLE:
            t = text(name)
            self.assertIn("\npermissions: {}\n", t, name)
            for job, body in jobs(t).items():
                self.assertRegex(body, r"(?m)^    permissions:", f"{name}: {job}")

    def test_actions_pinned_by_sha_with_version_comment(self):
        for path in sorted(WF.glob("*.yml")):
            for line in path.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^\s*(?:-\s+)?uses:\s*(\S+)", line)
                if not m or m.group(1).startswith("./"):
                    continue
                self.assertRegex(line, SHA_PIN, f"{path.name}: {line.strip()}")

    def test_no_secrets_inherit(self):
        for path in sorted(WF.glob("*.yml")):
            hits = re.findall(r"(?m)^\s*secrets:\s*inherit\b", path.read_text(encoding="utf-8"))
            self.assertEqual(hits, [], path.name)

    def test_no_expression_inside_run_scripts(self):
        # Inputs and event fields reach the shell only through env, never as text of the script (injection).
        for name in REUSABLE:
            for job, body in jobs(text(name)).items():
                for block in run_blocks(body):
                    self.assertNotIn("${{", block, f"{name}: {job}")

    def test_every_declared_input_is_read(self):
        for name in REUSABLE:
            t = text(name)
            for inp in inputs_declared(t):
                self.assertRegex(t, rf"inputs\.{inp}\b", f"{name}: input {inp} is never read")

    def test_every_read_input_is_declared(self):
        for name in REUSABLE:
            t = text(name)
            declared = set(inputs_declared(t))
            self.assertTrue(declared, name)
            for used in set(re.findall(r"inputs\.([a-z0-9_]+)", t)):
                self.assertIn(used, declared, f"{name}: inputs.{used} is not declared")

    def test_runner_comes_from_the_input(self):
        for name in REUSABLE:
            for job, body in jobs(text(name)).items():
                m = re.search(r"(?m)^    runs-on:\s*(.+)$", body)
                self.assertIsNotNone(m, f"{name}: {job}")
                self.assertEqual(m.group(1).strip(), "${{ inputs.runner }}", f"{name}: {job}")


class LoadNoteTest(unittest.TestCase):
    def test_every_copy_equals_the_script_body(self):
        src = LOAD_NOTE.read_text(encoding="utf-8")
        body = re.search(r"^# >>> body\n(.*?)^# <<< body$", src, re.S | re.M).group(1)
        n = 0
        for name in REUSABLE:
            for m in re.finditer(r"^( *)# >>> load note\n(.*?)^\1# <<< load note$", text(name), re.S | re.M):
                indent = len(m.group(1))
                copy = "".join((z[indent:] if z.strip() else "") + "\n" for z in m.group(2).split("\n")[:-1])
                self.assertEqual(copy, body, name)
                n += 1
        # collect, decide, confirm-merged, rebuild-check; gate; compare
        self.assertEqual(n, 6)

    def test_each_read_only_job_ends_with_the_load_note(self):
        expected = {"auto-merge.yml": ["collect", "decide", "confirm-merged", "rebuild-check"],
                    "repeat-gate.yml": ["gate"], "repeat-compare.yml": ["compare"]}
        for name, names in expected.items():
            js = jobs(text(name))
            for job in names:
                self.assertIn("- name: Load at failure\n        if: failure()", js[job], f"{name}: {job}")


class CallerContractTest(unittest.TestCase):
    """What the wrapper written by repokit relies on."""

    def test_six_hour_schedule_is_the_one_constant(self):
        t = text("auto-merge.yml")
        self.assertIn("github.event.schedule == '41 */6 * * *'", t)
        self.assertIn("github.event.schedule != '41 */6 * * *'", t)

    def test_the_net_schedule_counts_as_six_hour_run_not_as_weekly_rebuild(self):
        # A second cron in the wrapper (offset by three hours) is a net for a run that GitHub skips: it lists the heads like
        # the first one and must not start the weekly rebuild check.
        t = text("auto-merge.yml")
        self.assertIn("github.event.schedule == '11 3,9,15,21 * * *'", t)
        self.assertIn("github.event.schedule != '11 3,9,15,21 * * *'", t)

    def test_secret_is_declared_and_optional(self):
        t = text("auto-merge.yml")
        self.assertRegex(t, r"secrets:\n      AUTOMERGE_APP_KEY:\n        description: [^\n]+\n        required: false")

    def test_required_inputs(self):
        t = text("auto-merge.yml")
        for inp in ("required_workflows", "auto_ecosystems"):
            self.assertRegex(t, rf"\n      {inp}:\n        description: [^\n]+\n        type: string\n"
                                rf"        required: true", inp)

    def test_gate_output(self):
        t = text("repeat-gate.yml")
        self.assertIn("value: ${{ jobs.gate.outputs.run }}", t)

    def test_write_jobs_hold_no_logic(self):
        # dispatch and rebuild-dispatch only run `gh workflow run`, delete-branch only the DELETE call.
        js = jobs(text("auto-merge.yml"))
        for job in ("dispatch", "rebuild-dispatch"):
            cmds = [z.strip() for b in run_blocks(js[job]) for z in b.split("\n")
                    if z.strip() and not z.strip().startswith(("#", "echo "))]
            self.assertTrue(cmds and all(c.startswith("gh workflow run ") for c in cmds), (job, cmds))


class ActionlintLimitTest(unittest.TestCase):
    """actionlint writes a run script into shellcheck's stdin before it starts the process (rhysd/actionlint#763): a
    script larger than the pipe buffer (64 KiB on Linux) hangs it until the job's timeout. scripts/check.sh lints
    auto-merge.yml without actionlint's shellcheck (tests/test_decide.py shellchecks every run block of it); every other
    run block must stay below the limit, so that the hang is a red test with a reason instead of a cancelled job."""

    LIMIT = 60 * 1024
    CHECK = (ROOT / "scripts" / "check.sh").read_text(encoding="utf-8")

    def test_run_blocks_of_the_other_workflows_stay_below_the_limit(self):
        files = sorted(f.name for f in WF.glob("*.yml") if f.name != "auto-merge.yml")
        self.assertIn("repeat-gate.yml", files)
        for name in files:
            for block in run_blocks(text(name)):
                self.assertLess(len(block.encode()), self.LIMIT, f"{name}: run block of {len(block.encode())} bytes")

    def test_check_lints_auto_merge_only_without_shellcheck(self):
        self.assertIn('[ "$f" = .github/workflows/auto-merge.yml ] || others+=("$f")', self.CHECK)
        self.assertIn('"$image" "${others[@]}"', self.CHECK)
        self.assertIn('"$image" -shellcheck= .github/workflows/auto-merge.yml', self.CHECK)
        self.assertEqual(self.CHECK.count("-shellcheck="), 1, "only auto-merge.yml runs without actionlint's shellcheck")


if __name__ == "__main__":
    unittest.main()
