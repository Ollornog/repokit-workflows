#!/usr/bin/env python3
"""The judgement of the grype pin acceptance (tests/grype_pin_abnahme.py) against synthetic reports — offline.

The acceptance itself needs the network (grype download, registry); what it decides does not: a report that the readers
of the rebuild check do not understand, or a grype that reports another version, must be red.
Run from the repository root: `python3 tests/test_grype_abnahme.py`.
"""
from __future__ import annotations

import base64
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HIER = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("abnahme", os.path.join(HIER, "grype_pin_abnahme.py"))
ab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ab)
RA = ab.lade_skript()


def bericht(*, schichten=None, fund=True, schwere="Critical", fix_state="fixed", config=True) -> str:
    """A grype JSON report of the probe in the form grype 0.12x writes it."""
    diff = ab.PROBE_SCHICHTEN if schichten is None else schichten
    ziel: dict = {"layers": [{"digest": d} for d in diff]}
    if config:
        ziel["config"] = base64.b64encode(json.dumps({"rootfs": {"diff_ids": diff}}).encode()).decode()
    matches = []
    if fund:
        matches.append({"vulnerability": {"id": "CVE-2022-48174", "severity": schwere,
                                          "fix": {"state": fix_state, "versions": ["1.35.0-r2"]}},
                        "artifact": {"name": "busybox", "version": "1.35.0-r1", "locations": [{"path": "/lib/apk/db/installed"}]}})
    return json.dumps({"matches": matches, "source": {"target": ziel}})


VERSION = "Application:         grype\nVersion:            0.122.1\nBuildDate:          x\n"


class UrteilTest(unittest.TestCase):
    def test_a_report_the_readers_understand_is_accepted(self):
        self.assertEqual(ab.urteil(RA, "0.122.1", VERSION, bericht()), [])
        self.assertEqual(ab.urteil(RA, "0.122.1", VERSION, bericht(config=False)), [])

    def test_another_version_is_red(self):
        self.assertEqual(ab.urteil(RA, "0.123.0", VERSION, bericht()), ["grype does not report 0.123.0"])
        self.assertTrue(ab.urteil(RA, "0.122.1", "Version: 0.122.10\n", bericht()))

    def test_a_report_in_another_form_is_red(self):
        self.assertTrue(ab.urteil(RA, "0.122.1", VERSION, "not json"))
        self.assertIn("`matches`", ab.urteil(RA, "0.122.1", VERSION, json.dumps({"results": [], "source": {"target": {"layers": [{"digest": ab.PROBE_SCHICHTEN[0]}]}}}))[0])
        self.assertIn("layers of the probe not read", ab.urteil(RA, "0.122.1", VERSION, bericht(schichten=["sha256:x"]))[0])
        self.assertTrue(ab.urteil(RA, "0.122.1", VERSION, json.dumps({"matches": []})))

    def test_a_grype_that_no_longer_sees_the_fix_is_red(self):
        for kw in ({"fund": False}, {"schwere": "High"}, {"fix_state": "not-fixed"}):
            self.assertEqual(ab.urteil(RA, "0.122.1", VERSION, bericht(**kw)),
                             ["known fixable Critical (CVE-2022-48174, busybox) not seen"], kw)

    def test_the_pin_of_the_repository_is_readable(self):
        self.assertRegex(ab.pin_lesen(os.path.join(HIER, "..", "grype.Dockerfile")), r"^anchore/grype:v[0-9.]+@sha256:[0-9a-f]{64}$")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "grype.Dockerfile")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("FROM alpine:3.20\n")
            with self.assertRaises(SystemExit):
                ab.pin_lesen(p)

    def test_the_job_runs_it_in_the_ci(self):
        with open(os.path.join(HIER, "..", ".github", "workflows", "ci.yml"), encoding="utf-8") as fh:
            ci = fh.read()
        self.assertIn("run: python3 tests/grype_pin_abnahme.py", ci)
        self.assertIn("GH_TOKEN: ${{ github.token }}", ci.split("grype-pin:", 1)[1])


if __name__ == "__main__":
    unittest.main()
