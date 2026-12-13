"""Shared test helpers: load .github/workflows/auto-merge.yml and cut it into pieces.

Nothing here renders anything. The tests read the workflow file as it is, take the plain-bash helper block, the
`check` step script and whole jobs out of it, and run them in real bash (against a `gh` stand-in where the script
talks to the API). Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# AUTO_MERGE_WORKFLOW points the tests at another copy of the file (used to check that they notice a change).
WORKFLOW = os.environ.get("AUTO_MERGE_WORKFLOW") or os.path.join(ROOT, ".github", "workflows", "auto-merge.yml")
LOAD_NOTE = os.path.join(ROOT, "scripts", "load-note.sh")

HEAD = "a" * 40
APP = "example-merge-app[bot]"
NOREPLY = "1+octo@users.noreply.github.com"
STEP_CHECK = "- name: Check origin, verification and required workflows"


def text() -> str:
    with open(WORKFLOW, encoding="utf-8") as fh:
        return fh.read()


def dedent(block: str, width: int = 10) -> str:
    """Remove `width` leading blanks from every line that has them (the YAML indentation of a `run: |` body)."""
    return "\n".join(z[width:] if z.startswith(" " * width) else z for z in block.split("\n"))


def helpers(wf: str) -> str:
    """The plain-bash helper block between the `>>> helpers` and `<<< helpers` marks, dedented."""
    start = wf.index("# >>> helpers")
    start = wf.index("\n", start) + 1
    end = wf.index("# <<< helpers")
    return dedent(wf[start:end]) + "\n"


def jobs(wf: str) -> dict[str, str]:
    """Job name -> body (up to the next job at two blanks of indentation)."""
    part = wf.split("\njobs:\n", 1)[1]
    return {m.group(1): m.group(2)
            for m in re.finditer(r"^  ([a-z_-]+):\n(.*?)(?=^  [a-z_-]+:\n|\Z)", part, re.M | re.S)}


def run_lines(body: str) -> list[str]:
    """The shell lines of all `run: |` blocks of a piece of YAML, stripped, without comments and blank lines."""
    lines, out = body.split("\n"), []
    for i, z in enumerate(lines):
        if z.strip() == "run: |":
            indent = len(z) - len(z.lstrip()) + 2
            for z2 in lines[i + 1:]:
                if z2.strip() and len(z2) - len(z2.lstrip()) < indent:
                    break
                if z2.strip() and not z2.strip().startswith("#"):
                    out.append(z2.strip())
    return out


def run_block(body: str) -> str:
    """The first `run: |` block of a piece of YAML, dedented as the runner gets it."""
    lines = body.split("\n")
    for i, z in enumerate(lines):
        if z.strip() == "run: |":
            indent = len(z) - len(z.lstrip()) + 2
            out = []
            for z2 in lines[i + 1:]:
                if z2.strip() and len(z2) - len(z2.lstrip()) < indent:
                    break
                out.append(z2[indent:])
            return "\n".join(out) + "\n"
    raise AssertionError("no run block")


def step(body: str, name: str) -> str:
    """One step of a job: from its `- name:` line up to the next step."""
    return body.split(f"- name: {name}", 1)[1].split("\n      - name:", 1)[0]


def check_script(wf: str) -> str:
    """The script of the step `check` of job `decide`, dedented."""
    return run_block(wf.split(STEP_CHECK, 1)[1])


def function_source(wf: str, name: str) -> str:
    """A shell function of the `check` script that stands outside the helper block (10 blanks of indentation)."""
    m = re.search(rf"^          {name}\(\) \{{\n.*?^          \}}\n", wf, re.M | re.S)
    assert m, name
    return m.group(0)


def patch(*lines: str) -> str:
    """The patch of a file that only adds the given lines."""
    return "@@ -1,1 +1,%d @@\n" % len(lines) + "".join("+" + z + "\n" for z in lines)


def bash_helpers(wf_helpers: str, call: str, stdin: str = "", env: dict | None = None, args: tuple = (),
                 cwd: str | None = None) -> subprocess.CompletedProcess:
    """Run `call` after the helper block in real bash with `set -euo pipefail` (as the step does).

    env: extra variables; a value of None removes the variable (an input the wrapper left out)."""
    full = dict(os.environ, APP_LOGIN=APP)
    for key, value in (env or {}).items():
        if value is None:
            full.pop(key, None)
        else:
            full[key] = value
    return subprocess.run(["bash", "-c", "set -euo pipefail\n" + wf_helpers + call, "-", *args], input=stdin,
                          capture_output=True, text=True, timeout=30, env=full, cwd=cwd)


# A `gh` stand-in: `api <path> [--paginate] [-q <jq>] [-H ...]` reads <fixtures>/<path with _ for / ? => .json first and
# then the file without the query string, and applies -q with `jq -r`; `pr view` prints <fixtures>/prview.json. Every
# unknown path is an error (exit 1) -- the API error of the fail-safe cases. With GH_CALLS set every call is logged.
GH_DUMMY = r"""#!/usr/bin/env bash
set -euo pipefail
fx="$GH_FIXTURES"
[ -z "${GH_CALLS:-}" ] || printf '%s\n' "$*" >> "$GH_CALLS"
if [ "$1" = api ]; then
  path="$2"; shift 2; filt=""
  while [ $# -gt 0 ]; do
    case "$1" in -q) filt="$2"; shift 2 ;; -H) shift 2 ;; *) shift ;; esac
  done
  file="$fx/$(printf '%s' "$path" | tr '/?=' '___').json"
  [ -f "$file" ] || file="$fx/$(printf '%s' "${path%%\?*}" | tr '/' '_').json"
  [ -f "$file" ] || [ ! -f "${file%.json}.404" ] || { echo "gh: Not Found (HTTP 404)" >&2; exit 1; }
  [ -f "$file" ] || { echo "dummy: unknown $path" >&2; exit 1; }
  if [ -n "$filt" ]; then jq -r "$filt" "$file"; else cat "$file"; fi
elif [ "$1" = pr ] && [ "$2" = view ]; then
  cat "$fx/prview.json"
else
  echo "dummy: unknown $*" >&2; exit 1
fi
"""

# yq is not needed on the host: the step only uses it to turn dependabot.yml into JSON, so the stand-in prints it.
YQ_DUMMY = "#!/bin/sh\ncat \"$GH_FIXTURES/../yq.json\"\n"


class Sandbox:
    """A temporary directory with fixtures, stand-ins for gh/sleep/yq and the environment of the `check` step."""

    def __init__(self, prefix: str = "wf-test-"):
        self.td = tempfile.mkdtemp(prefix=prefix)
        self.fx = os.path.join(self.td, "fx")
        self.bin = os.path.join(self.td, "bin")
        os.makedirs(self.fx)
        os.makedirs(self.bin)
        self.stub("gh", GH_DUMMY)
        self.stub("sleep", "#!/bin/sh\nexit 0\n")      # `sleep 20` x 30 would wait ten minutes
        self.stub("yq", YQ_DUMMY)
        self.yq({"updates": [{"package-ecosystem": "pip", "directory": "/"}]})
        self.output = os.path.join(self.td, "out")
        self.summary = os.path.join(self.td, "summary")
        self.calls = os.path.join(self.td, "calls")

    def cleanup(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def stub(self, name: str, content: str):
        path = os.path.join(self.bin, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.chmod(path, 0o755)

    def yq(self, data: dict):
        with open(os.path.join(self.td, "yq.json"), "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def fixture(self, path: str, data):
        """data: str (raw file) or anything JSON."""
        name = path.replace("/", "_").replace("?", "_").replace("=", "_") + ".json"
        with open(os.path.join(self.fx, name), "w", encoding="utf-8") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))

    def gone(self, path: str):
        """The API answers 404 for this path (a deleted branch)."""
        name = path.replace("/", "_").replace("?", "_").replace("=", "_") + ".404"
        with open(os.path.join(self.fx, name), "w", encoding="utf-8") as fh:
            fh.write("")

    def env(self, **extra) -> dict:
        env = dict(os.environ)
        env.update(
            PATH=self.bin + os.pathsep + os.environ["PATH"], GH_FIXTURES=self.fx, GH_CALLS=self.calls,
            GH_TOKEN="x", SOURCE_TOKEN="", REPO="O/repo", HEAD_SHA=HEAD, APP_LOGIN=APP,
            WORKFLOWS_REPO="example/shared-workflows", REQUIRED_WORKFLOWS="ci.yml release.yml",
            AUTO_ECOSYSTEMS="github_actions pip", POST_MERGE_VERIFIED="", ACTION_PIN_JOBS="", DOCS_PR="", DOCS_LANGUAGE="", APP_PR="",
            RELEASE_FILES="", IMAGE_PATHS="", PIN_PREFIX="", PIN_ATTACHMENTS="", PIN_LINES="", PIN_FRAGMENTS="",
            WITH_APP="true", GITHUB_OUTPUT=self.output, GITHUB_STEP_SUMMARY=self.summary, RUNNER_TEMP=self.td)
        env.update(extra)
        return env

    def run(self, script: str, env: dict | None = None, cwd: str | None = None) -> subprocess.CompletedProcess:
        open(self.output, "a").close()
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60,
                              env=env if env is not None else self.env(), cwd=cwd)

    def outputs(self) -> dict[str, str]:
        with open(self.output, encoding="utf-8") as fh:
            return dict(z.split("=", 1) for z in fh.read().splitlines() if "=" in z)

    def read(self, name: str) -> str:
        path = os.path.join(self.td, name)
        if not os.path.exists(path):
            return ""
        with open(path, encoding="utf-8") as fh:
            return fh.read()


# --- changelog excerpts (synthetic, English) for the break check of pin PRs ---------------------------------------
def changelog(*sections: str) -> str:
    return "# Changelog\n\nAll notable changes.\n\n## [Unreleased]\n\n" + "\n".join(sections)


CL_030 = "## [0.30.0] — 2026-11-24\n\n**The last release with database migrations.** Update to it first.\n"
CL_031 = ("## [0.31.0] — 2026-11-26\n\n"
          "**A breaking release: read \"Upgrading from 0.30.x\" under \"Removed\" before you update.** It starts from a\n"
          "single schema baseline.\n")
CL_0262 = "## [0.26.2] — 2026-11-18\n\n### Changed\n\nPatch release cut by the release automation.\n"
CL_0263 = "## [0.26.3] — 2026-11-21\n\n### Changed\n\nPatch release cut by the release automation after merges.\n"
# 0.17.0 quotes an upgrade note, but it is no added line of 0.18.0.
CL_0170 = "## [0.17.0] — 2026-11-20\n\n### Changed\n\nSee \"Upgrading from 0.16.x\" in the 0.16.0 notes.\n"
CL_0180 = "## [0.18.0] — 2026-12-07\n\n### Fixed\n\n- A scan whose page image is larger than its page arrives whole.\n"
CL_UI_020 = "## [0.2.0] - 2026-11-10\n\n### Added\n\n- A table component.\n"
CL_UI_030 = ("## [0.3.0] - 2026-11-21\n\n### Changed\n\n- The page editor's bar breaking into a second row is fixed.\n\n"
             "### Removed\n\n- The `old_flag` option.\n\n### Fixed\n\n- A typo.\n")


def first_line_with(doc: str, needle: str) -> int:
    """1-based number of the first line that contains `needle` (what `grep -nF -m1` finds)."""
    return next(i for i, z in enumerate(doc.splitlines(), 1) if needle in z)


def pin_patch(image: str, old: str, new: str, d1: str = "1" * 64, d2: str = "2" * 64) -> str:
    """The patch of a pin PR as the API gives it (one image line replaced in a compose file)."""
    return ("@@ -7,7 +7,7 @@\n # generated from a template.\n services:\n   app:\n"
            f"-    image: {image}:{old}@sha256:{d1}\n+    image: {image}:{new}@sha256:{d2}\n"
            "     container_name: app\n     restart: unless-stopped\n     network_mode: host")


# Dependabot opened this PR at once although the registry gives no publication date.
DISTROLESS_PATCH = (
    "@@ -17,7 +17,7 @@ ARG TARGETOS=linux\n"
    " ARG TARGETARCH\n"
    "-FROM registry.example/base/distroless:nonroot@sha256:abababababababababababababababababababababababababababababababab\n"
    "+FROM registry.example/base/distroless:nonroot@sha256:cdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcd\n"
    " LABEL org.opencontainers.image.title=\"app\" \\\n")
DISTROLESS_IMAGE = "registry.example/base/distroless:nonroot@sha256:cdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcd"
HUB_PATCH = ("@@ -1,1 +1,1 @@\n-FROM --platform=$BUILDPLATFORM golang:1.27.3-alpine@sha256:" + "1" * 64 + " AS build\n"
             "+FROM --platform=$BUILDPLATFORM golang:1.27.4-alpine@sha256:" + "2" * 64 + " AS build\n")
# A group bump of an image with an explicit registry host.
VALKEY_REF = ("registry.test/valkey/valkey:9.2.1-alpine@sha256:"
              "3ad5a213cb1bc2fd4a113c89b6248a88655a6bf1dda69519d04e03cd3e3d2742")
VALKEY_NEW = ("@@ -40,7 +40,7 @@ services:\n   redis:\n"
              "-    image: registry.test/valkey/valkey:9.2.0-alpine@sha256:"
              "c8e2d17498838af5d91e12eb7c11220b3434a7b7131a333e3af52ad5e0b80882\n"
              "+    image: " + VALKEY_REF + "\n     restart: unless-stopped\n")

ENGLISH = patch("This change explains how the fast lane works for documentation.",
                "It is not a test of the code, and the full suite is skipped for it.")
GERMAN = patch("Diese Änderung erklärt, wie die Schnellspur für die Doku funktioniert.",
               "Das ist kein Test des Codes, und die volle Suite entfällt für sie auch.")
