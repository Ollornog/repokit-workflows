"""Repository hygiene: what one forgets while tidying up, a machine checks better.

The general checks and block lists live in `tests/_kit/` (written by `repokit sync`).
What is here applies to this project only.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _kit import backlog, hygiene, manifest  # noqa: E402
from _kit.report import Report  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
r = Report("Hygiene — repository")

POLICY = hygiene.lade_policy()
PROJECTS = ["repokit-workflows", "repokit"]
FILES = hygiene.getrackte_dateien(str(ROOT))

# ---- The vendored test base is unchanged (every following check comes from it)
_kit_drift = manifest.pruefe(str(ROOT))
r.check(f"tests/_kit unchanged (kit {manifest.version(str(ROOT))}; otherwise: repokit sync .)",
        not _kit_drift, " | ".join(_kit_drift[:3]))

# ---- The file list is complete (an empty list would make every check green)
_list = hygiene.pruefe_dateiliste_plausibel(FILES, root=str(ROOT))
r.check(f"file list is complete ({len(FILES)} tracked files)", not _list, " | ".join(_list[:3]))

# ---- Required files
REQUIRED = [
    "README.md", "i18n/README.de.md", "LICENSE", "CHANGELOG.md", "VERSION",
    "CONTRIBUTING.md", "i18n/CONTRIBUTING.de.md", "SECURITY.md", "i18n/SECURITY.de.md",
    "CODE_OF_CONDUCT.md", "i18n/CODE_OF_CONDUCT.de.md", "docs/auto-merge.md", "i18n/auto-merge.de.md",
    ".github/workflows/auto-merge.yml", ".github/workflows/repeat-gate.yml", ".github/workflows/repeat-compare.yml",
    ".github/workflows/ci.yml", ".github/workflows/release.yml", ".github/dependabot.yml",
    "scripts/check.sh", "scripts/load-note.sh", "scripts/_residue_check.sh", ".githooks/pre-push",
    "tests/_kit/hygiene.py", "tests/_kit/backlog.py", "tests/_kit/manifest.py",
    "scripts/_backlog.py", "backlog/README-KONVENTION.md", "tests/run_all.py", "tests/test_repo.py",
    "grype.Dockerfile", "tools/actionlint.Dockerfile", "renovate.Dockerfile", "renovate/base.json",
    ".github/workflows/renovate.yml", "docs/renovate.md", "i18n/renovate.de.md",
]
missing = hygiene.pruefe_pflichtdateien(str(ROOT), REQUIRED)
r.check(f"required files present ({len(REQUIRED)})", not missing, " | ".join(missing))

# ---- No private infrastructure, only neutral addresses, no secrets, no artefacts
treffer = hygiene.pruefe_private_infrastruktur(str(ROOT), FILES, POLICY, PROJECTS)
r.check("no private infrastructure", not treffer, " | ".join(sorted(set(treffer))[:4]))
adressen = hygiene.pruefe_adressen(str(ROOT), FILES, POLICY, zusaetzliche_hosts=[
    r"keepachangelog\.com", r"semver\.org", r"(www\.)?contributor-covenant\.org",
    r"docs\.renovatebot\.com", r"pypi\.org"])
r.check("only neutral example addresses", not adressen, " | ".join(sorted(set(adressen))[:4]))
blank = hygiene.pruefe_blanke_adressen(str(ROOT), FILES, POLICY,
                                       grundstock=["keepachangelog.com", "semver.org", "contributor-covenant.org", "docs.renovatebot.com",
                                                   "python.org", "devguide.python.org"])
r.check("no foreign host names without scheme", not blank, " | ".join(sorted(set(blank))[:4]))
artefakte = hygiene.pruefe_artefakte(FILES, POLICY)
r.check("no generated artefacts tracked", not artefakte, " | ".join(artefakte[:3]))
lecks = hygiene.pruefe_geheimnisse(str(ROOT), FILES, POLICY)
r.check("no secrets in plain text", not lecks, " | ".join(lecks[:3]))

# ---- Version: VERSION and the CHANGELOG name the same SemVer version
version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
r.check(f"version {version}: VERSION and CHANGELOG agree",
        f"## [{version}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

# ---- Standards, enforced
ungepinnt = hygiene.pruefe_actions_sha_gepinnt(str(ROOT), FILES)
r.check("actions pinned by commit SHA", not ungepinnt, " | ".join(ungepinnt[:3]))
ohne_rechte = hygiene.pruefe_workflow_permissions(str(ROOT), FILES)
r.check("every workflow sets `permissions:`", not ohne_rechte, " | ".join(ohne_rechte[:3]))
kategorien = hygiene.pruefe_changelog_kategorien(str(ROOT), POLICY)
r.check("CHANGELOG uses valid categories", not kategorien, " | ".join(kategorien[:2]))
uebersetzung = hygiene.pruefe_uebersetzungs_struktur(str(ROOT), [("README.md", "i18n/README.de.md"),
                                                                 ("docs/auto-merge.md", "i18n/auto-merge.de.md")])
r.check("the German translations follow the structure", not uebersetzung, " | ".join(uebersetzung[:2]))
_cip = hygiene.pruefe_kein_abbruch_auf_default_branch(str(ROOT), FILES)
r.check("no unconditional cancel-in-progress on main", not _cip, " | ".join(_cip[:3]))
_pc = hygiene.pruefe_persist_credentials(str(ROOT), FILES)
r.check("every actions/checkout sets persist-credentials: false", not _pc, " | ".join(_pc[:3]))
_vt = hygiene.pruefe_veroeffentlichen_am_tag(str(ROOT))
r.check("publishing in tag workflows depends on the tag", not _vt, " | ".join(_vt[:3]))
_pw = hygiene.pruefe_parallel_worker(str(ROOT), FILES)
r.check("parallel worker count from CI_KERNE", not _pw, " | ".join(_pw[:3]))
_fremd = hygiene.pruefe_keine_fremdressourcen(str(ROOT), FILES, POLICY)
r.check("nothing is loaded from third parties", not _fremd, " | ".join(_fremd[:3]))

# ---- Test runner and executables
r.check("run_all.py collects the suites automatically", not hygiene.pruefe_run_all_sammelt_automatisch(str(ROOT)))
_td = hygiene.pruefe_testdateien_gerufen(str(ROOT))
r.check("every test file is called by a runner", not _td, " | ".join(_td[:3]))
nicht_ausfuehrbar = hygiene.pruefe_ausfuehrbar(str(ROOT), ["scripts/check.sh", "scripts/load-note.sh",
                                                           ".githooks/pre-push", "scripts/_residue_check.sh"])
r.check("scripts are executable", not nicht_ausfuehrbar, " | ".join(nicht_ausfuehrbar))
_nt = hygiene.pruefe_nur_text(str(ROOT))
r.check("text-only detection works", not _nt, " | ".join(_nt[:3]))
_texte = hygiene.pruefe_texte(str(ROOT), FILES)
r.check("texts follow the writing rules", not _texte, " | ".join(_texte[:3]))

# ---- Backlog: structure, references, generated index
for _v in backlog.alle_pruefungen(str(ROOT)):
    r.check(f"Backlog: {_v}", False)
r.check("backlog has entries", bool(backlog.lade(str(ROOT))))
_idx = subprocess.run([sys.executable, "scripts/_backlog.py", "index", "--dry-run"], cwd=ROOT, capture_output=True,
                      text=True)
r.check("backlog/README.md is current (otherwise: scripts/_backlog.py index)", _idx.returncode == 0)

# ---- The checks themselves are checked
_beleg = hygiene.pruefe_belegstellen_eng(str(ROOT), FILES, [])
r.check("evidence patterns hit no code", not _beleg, " | ".join(_beleg[:3]))
_tab = hygiene.pruefe_tabelle_vollstaendig()
r.check("every kit check is in exactly one list", not _tab, " | ".join(_tab[:3]))
_pk = hygiene.pruefe_policy_schluessel_gelesen(POLICY)
r.check("every policy key is read", not _pk, " | ".join(_pk[:3]))
_ng = hygiene.pruefe_kit_prueffunktionen_gerufen(str(ROOT), ausgenommen={
    "pruefe_versionsgleichstand": "no pyproject.toml; VERSION is compared with the CHANGELOG above",
    "pruefe_python_matrix": "not a Python package; Python only runs the tests",
    "pruefe_requires_python": "not a Python package, no pyproject.toml",
    "pruefe_python_matrix_regel": "not a Python package; no Python matrix",
    "pruefe_extras_imports": "not a Python package, no extras",
    "pruefe_audit_workflow": "no dependencies to audit: the tests use the Python standard library only",
    "pruefe_favicon": "no web pages in the repository",
    "pruefe_kein_self_hosted_runner": "the reusable workflows take the runner as an input: a private caller passes "
                                      "self-hosted; this repository's own workflows run on ubuntu-latest",
})
r.check("every kit check is called or excluded with a reason", not _ng, " | ".join(_ng[:3]))

# Must run last: did every check above see at least one case?
_ns = hygiene.pruefe_etwas_gesehen()
r.check("every kit check saw something (none ran over an empty set)", not _ns, " | ".join(_ns[:3]))

sys.exit(r.done())
