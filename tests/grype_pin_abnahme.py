#!/usr/bin/env python3
"""Acceptance of the grype pin (job `grype-pin` in ci.yml, not part of scripts/check.sh: network, about a minute).

The weekly rebuild check of every calling repository takes grype of the version pinned in `grype.Dockerfile` from
anchore's GitHub release and judges its JSON with `behebbare_treffer` and `schichten_aus` (scripts/_release_automatik.py).
A Dependabot bump of the pin is accepted only if exactly that works with the new version:
  1. grype is downloaded, matches the release's checksums and runs,
  2. it reports the version of the pin,
  3. over an old Alpine (fixed digest) its JSON report holds the known fixable Critical and the image's single layer.
`docker run grype version` alone (what scripts/check.sh still does for the digest) says nothing about the report form.
"""
from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import tempfile

HIER = os.path.dirname(os.path.abspath(__file__))
PROBE = "alpine:3.18.0@sha256:02bb6f428431fbc2809c5d1b41eab5a68350194fb508869a33cb1af4444c9b11"
PROBE_SCHICHTEN = ["sha256:bb01bd7e32b58b6694c8c3622c230171f1cec24001a82068a8d30d338f420d6c"]
PROBE_FUND = "CVE-2022-48174 Critical busybox "


def lade_skript():
    spec = importlib.util.spec_from_file_location("ra", os.path.join(HIER, "..", "scripts", "_release_automatik.py"))
    ra = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ra)
    return ra


def pin_lesen(pfad: str) -> str:
    """The pinned image of grype.Dockerfile; an error text instead when there is none."""
    with open(pfad, encoding="utf-8") as fh:
        for zeile in fh:
            m = re.match(r"^FROM\s+(anchore/grype:v[0-9.]+@sha256:[0-9a-f]{64})\s*$", zeile.strip())
            if m:
                return m.group(1)
    raise SystemExit(f"{pfad}: no pinned `FROM anchore/grype:v<version>@sha256:<digest>` line")


def urteil(ra, version: str, versionsausgabe: str, bericht: str) -> list[str]:
    """What is wrong with this grype (empty = accepted): its own version line, and whether the check's readers
    understand its JSON report of the probe."""
    probleme: list[str] = []
    if not re.search(rf"^Version:\s+{re.escape(version)}$", versionsausgabe, re.M):
        probleme.append(f"grype does not report {version}")
    try:
        schichten = ra.schichten_aus(bericht)
        funde = ra.behebbare_treffer(bericht)
    except ra.Fehler as e:
        return probleme + [f"the report is not read: {e}"]
    if schichten != PROBE_SCHICHTEN:
        probleme.append(f"layers of the probe not read: {schichten}")
    if not any(f.startswith(PROBE_FUND) for f in funde):
        probleme.append("known fixable Critical (CVE-2022-48174, busybox) not seen")
    return probleme


def main() -> int:
    ra = lade_skript()
    pin = pin_lesen(os.path.join(HIER, "..", "grype.Dockerfile"))
    version = re.search(r":v([0-9.]+)@", pin).group(1)
    with tempfile.TemporaryDirectory() as d:
        grype = ra.grype_holen(pin, d)
        ausgabe = subprocess.run([grype, "version"], capture_output=True, text=True, timeout=60, check=True).stdout
        bericht = subprocess.run([grype, f"registry:{PROBE}", "--platform", "linux/amd64", "-o", "json"],
                                 capture_output=True, text=True, timeout=600, check=True).stdout
    probleme = urteil(ra, version, ausgabe, bericht)
    if probleme:
        print("\n".join(probleme))
        return 1
    print(f"grype {version} from {pin} runs; {len(ra.behebbare_treffer(bericht))} fixable High/Critical in the probe — "
          "the reader understands this grype")
    return 0


if __name__ == "__main__":
    sys.exit(main())
