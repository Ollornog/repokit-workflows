# Renovate, vom Repo selbst betrieben

<a href="../docs/renovate.md">English</a> · <b>Deutsch</b>
<br /><br />

[`renovate.yml`](../.github/workflows/renovate.yml) lässt Renovate für ein Repo laufen, das ihn heben lässt, was
Dependabot nicht kann (eine Go-Toolchain, Pins in Rollen, per Regex gefundene Versionen). Was Renovate hebt, bleibt Sache
des Repos in seiner eigenen `.github/renovate.json`; dieses Repo hält, was alle solchen Repos teilen.

## Was hier liegt

| Baustein | Was es ist |
|---|---|
| `renovate.yml` | Der Lauf: liest die Renovate-Version, holt das App-Token, startet `docker run` des gepinnten Abbilds. |
| `renovate.Dockerfile` | Die Renovate-Version (Tag und Digest), gelesen an dem Commit, den der Aufrufer pinnt. Wird nicht gebaut; Dependabot (docker) hebt sie an einer Stelle für alle Aufrufer. |
| `renovate/base.json` | Gemeinsame Basis: Dashboard aus, kein Stundenlimit, Label `dependencies`, drei Tage Wartezeit, Auto-Merge durch Renovate selbst (nicht durch die Plattform). |

Git-Autor, Plattform-Commit, Onboarding und die Pflicht zu einer Konfiguration sind keine Repo-Optionen, sondern die
Umgebung des Workflows.

## Aufrufen

Der Aufrufer behält die Auslöser, die Concurrency-Gruppe und die Rechte (eine Gruppe in Aufrufer und Aufgerufenem
verklemmt sich). Beispiel: [englische Seite](../docs/renovate.md#calling-it).

Die `.github/renovate.json` des Repos erweitert die Basis und fügt eigene Manager, Regeln und Gruppen hinzu
(`"extends": ["github>Ollornog/repokit-workflows//renovate/base#vX.Y.Z"]`). Den Tag der Basis pinnen wie die SHA des
Workflows: Eine bewegliche Referenz änderte das Verhalten aller Repos auf einmal. Die Basis muss öffentlich sein (das
App-Token ist auf das Repo selbst begrenzt, ein privates Preset ließe sich von dort nicht lesen). Eigene Werte im Repo
gelten vor denen der Basis.

### Befehle nach dem Update (seit 1.6.0)

Die optionale Eingabe `allowed_post_upgrade_commands` ist ein JSON-Array regulärer Ausdrücke; jeder muss eine ganze
Befehlszeile treffen, die ein `postUpgradeTasks`-Eintrag der `renovate.json` des Repos ausführen darf (Renovates
`allowedPostUpgradeCommands`). Leer (Vorgabe): kein Befehl erlaubt. Der Workflow prüft, dass der Wert ein JSON-Array aus
Zeichenketten ist, und reicht ihn dem Container per Namen weiter (`RENOVATE_ALLOWED_POST_UPGRADE_COMMANDS`), nie auf der
Kommandozeile. Die Muster so eng halten wie den einen Befehl: er läuft mit dem Code des Repos und der Renovate-Umgebung.

## Abnahme der Renovate-Version

Der CI-Job `renovate-pin` startet das gepinnte Abbild und lässt `renovate-config-validator --strict` von Renovate selbst
die Basis prüfen: Eine Renovate-Version, die eine Einstellung der Basis veraltet macht (auch ein Migrationshinweis zählt),
ist hier rot, in diesem Repo, und nicht in jedem Aufrufer.

## Zurücknehmen

`extends` entfernen und die Werte der Basis in die `renovate.json` des Repos kopieren; das `docker run` des alten
Workflows zurücksetzen. Sonst hängt nichts daran.

<br /><br />
