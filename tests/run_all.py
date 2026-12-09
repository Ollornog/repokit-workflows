#!/usr/bin/env python3
"""Run every tests/test_*.py and report a summary. Exit 0 only if every suite is green."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
suites = sorted(HERE.glob("test_*.py"))

red: list[str] = []
for suite in suites:
    print(f"\n\033[1m▸ {suite.name}\033[0m", flush=True)
    if subprocess.run([sys.executable, str(suite)], cwd=HERE.parent).returncode != 0:
        red.append(suite.name)

print("\n" + "─" * 60)
if not suites:
    print("\033[31m✗ no test suite found\033[0m")
    sys.exit(1)
if red:
    print(f"\033[31m✗ {len(red)} of {len(suites)} suites red: {', '.join(red)}\033[0m")
    sys.exit(1)
print(f"\033[32m✓ all {len(suites)} suites green\033[0m")
