<h1 align="center">repokit-workflows</h1>
<p align="center"><a href="../README.md">English</a> · <b>Deutsch</b></p>

Wiederverwendbare GitHub-Actions-Workflows (`workflow_call`), mit denen sich eine Reihe von Repos selbst aktuell hält:
Dependabot-PRs, Release- und Pin-PRs einer GitHub App und Doku-PRs mergen selbst, sobald die Pflicht-Checks grün sind,
und ein nächtlicher Lauf zeigt, ob die Testsuite zweimal dieselbe Antwort gibt.

Jedes Repo ruft sie aus einem dünnen Aufrufer auf, der auf einen Commit-SHA gepinnt ist. Dependabot hebt den Pin; diesen
Bump mergt nie der Workflow, den er ändert (siehe [Den Pin heben](#den-pin-heben)).

## Workflows

| Datei | Zweck |
|---|---|
| [`auto-merge.yml`](../.github/workflows/auto-merge.yml) | Entscheidet und mergt Dependabot-, Release-, Pin- und Doku-PRs; hält Bruch-Releases als Entwurf; wöchentliche Neubau-Prüfung. Regeln: [auto-merge.de.md](auto-merge.de.md) |
| [`repeat-gate.yml`](../.github/workflows/repeat-gate.yml) | Nächtlicher Wiederholungslauf: Gibt es Neues auf dem Standardzweig seit dem letzten grünen Lauf? |
| [`repeat-compare.yml`](../.github/workflows/repeat-compare.yml) | Nächtlicher Wiederholungslauf: vergleicht die zwei Durchgänge; einer grün, einer rot ist ein Wackeltest |
| [`renovate.yml`](../.github/workflows/renovate.yml) | Renovate, vom Repo selbst betrieben; die Renovate-Version steht hier (`renovate.Dockerfile`). Dazu die gemeinsame Basis [`renovate/base.json`](../renovate/base.json). Aufruf: [renovate.de.md](renovate.de.md) |

## `auto-merge.yml` aufrufen

Der Aufrufer behält, was ein gerufener Workflow nicht als Eingabe nehmen kann: die Auslöser, die Rechte und die
Concurrency-Gruppe. Das vollständige Beispiel steht in der [englischen README](../README.md#calling-auto-mergeyml).
Eingaben sind in der Workflow-Datei beschrieben. Werte erreichen die Skripte nur über die Umgebung, nie als Skripttext.
Ein Secret wird mit Namen übergeben; `secrets: inherit` wird nicht genutzt.

## Den nächtlichen Wiederholungslauf aufrufen

Die zwei Durchgänge rufen den eigenen CI-Workflow des Repos und bleiben deshalb im Aufrufer (`uses:` nimmt keinen
Ausdruck). Beispiel: [englische README](../README.md#calling-the-nightly-repeat-run).

## Den Pin heben

- Pin per Commit-SHA mit der Version als Kommentar. Ein Tag oder Zweig änderte das Verhalten aller Aufrufer still;
  GitHub folgt auch keiner Weiterleitung umbenannter Repos.
- Dependabot (`github-actions`) hebt SHA und Kommentar in allen Aufrufern eines Repos in einem PR. Dieses Repo von der
  Wartezeit ausnehmen (`cooldown: exclude: ["Ollornog/*"]`), sonst kommt drei Tage lang kein PR.
- `auto-merge.yml` mergt einen Dependabot-PR, der sein eigenes Repo hebt, nur bei einem Minor- oder Patch-Sprung auf
  ein getaggtes Release (Entscheidung vom 2026-12-14, Einzelheiten in [auto-merge.de.md](auto-merge.de.md#was-selbst-mergt)).
  Ein Major- oder unklarer Sprung bekommt einen Kommentar, und ein Mensch mergt, sobald die Checks grün sind: Ein
  kompromittiertes oder brechendes Release kann sich so nicht über den Auto-Merge selbst verbreiten. Ein Aufrufer
  übernimmt die neue Regel mit seinem ersten Bump auf 1.5.0, der noch begleitet ist.

## Sicherheit

- Jede Action ist per SHA gepinnt; jeder Job nennt die kleinsten Rechte, die er braucht; Jobs mit Schreibrecht enthalten
  keine Logik. `decide` liest den PR über die API und checkt nie PR-Code aus.
- `main` ist geschützt (Pflicht-Checks, kein Force-Push, kein Löschen); Release-Tags lassen sich nicht verschieben oder
  löschen.
- Schwachstellen bitte wie in [SECURITY.de.md](SECURITY.de.md) beschrieben melden.

## Entwicklung

```bash
./scripts/check.sh    # Unit-Tests, actionlint (Docker), Hygiene
```

Siehe [CONTRIBUTING.de.md](CONTRIBUTING.de.md). Änderungen stehen im [CHANGELOG.md](../CHANGELOG.md).

## Lizenz

[MIT](../LICENSE)
