# Regeln des Auto-Merge

<a href="../docs/auto-merge.md">English</a> · <b>Deutsch</b>
<br /><br />

Was [`auto-merge.yml`](../.github/workflows/auto-merge.yml) selbst mergt, was es einem Menschen lässt, und warum.

## Wann er läuft

- Am Ende jedes Pflicht-Workflows (`workflow_run`): Wer zuletzt fertig wird, mergt, die anderen enden mit „waits
  for …“.
- Wenn ein PR den Entwurf verlässt (`pull_request` ready_for_review): Sein Kopf wird sofort geprüft.
- Alle sechs Stunden (`schedule`): je offenem PR ein Lauf per `workflow_dispatch`, damit ein PR neu geprüft wird, wenn
  sich nur die Welt geändert hat (der Standardzweig wurde grün, ein Check kam spät, die Zehn-Minuten-Frist lief ab).
- Optionales Netz (seit 1.6.0): eine zweite `schedule`-Zeile `"11 3,9,15,21 * * *"` im Wrapper, drei Stunden versetzt
  zur ersten. Sie tut dasselbe wie der Sechs-Stunden-Lauf (und nie den wöchentlichen Neubau); fällt einer der beiden bei
  GitHub aus oder kommt spät, wartet ein PR höchstens etwa drei Stunden auf die nächste Prüfung. Ein Wrapper ohne die
  zweite Zeile verhält sich wie bisher.
- Nach einem abgelehnten Merge (`act`): GitHub hat den Squash abgelehnt, obwohl `decide` den PR mergebar sah, meist
  weil in derselben Minute ein anderer PR gemergt wurde (mit Branch-Protection, die einen aktuellen Zweig verlangt,
  liegt der PR dann zurück: „N of N required status checks are expected“). Danach startet nichts mehr einen Lauf für
  diesen Kopf, und der Sechs-Stunden-Lauf kommt mitunter spät oder gar nicht; daher stößt `act` sofort einen
  `workflow_dispatch`-Lauf für genau diesen Kopf an, und `decide` zieht den Zweig nach. Ein so angestoßener Lauf stößt
  keinen weiteren an.
- Warum nicht `gh pr merge --auto`: Ein Merge mit dem Workflow-Token startet keinen Workflow auf dem Standardzweig. Mit
  der GitHub App startet der Merge-Push sie; ohne App stößt der Workflow die Nachlauf-Workflows selbst an.

## Was selbst mergt

Ein PR mergt, sobald jeder Pflicht-Workflow für genau seinen Kopf grün gelaufen ist und GitHub ihn als mergebar zeigt,
und:

- **Dependabot:** alle Commits von Dependabot (oder der Nachzug-Merge-Commit der App), ein Ökosystem, das ein
  Pflicht-Check abnimmt (`auto_ecosystems`), und bei GitHub Actions läuft jede gehobene Action in einem
  Pflicht-Workflow auf dem PR (oder steht in `post_merge_verified`, oder ist ein Action-Pin aus `action_pin_jobs`,
  oder die gemeinsamen Workflows pinnen sie auf denselben Commit, siehe unten). Auch Majors mergen.
- **Eine Action, die die gemeinsamen Workflows auf dem neuen Commit laufen lassen** (seit 1.5.1):
  Jede hinzugefügte `uses:`-Zeile der Action im PR pinnt 40 Hex (eine Datei ohne Patch hält), und `auto-merge.yml` in
  der laufenden Fassung (der Commit des Aufrufs, `job.workflow_sha`) pinnt dieselbe Action in einer `uses:`-Zeile auf
  genau diesen Commit. Jeder Merge des Repositorys hängt schon an diesem Commit (die Datei führt ihn mit der App des
  Repositorys im Job `act` aus); ist er kaputt, bricht zuerst der Auto-Merge, und ci-wache meldet das. Der Bump bringt
  also kein neues Risiko. Das ist der
  Fall `actions/create-github-app-token`: Ein Repository nutzt sie nur in zeitgesteuerten oder Tag-Workflows (Renovate,
  Release), kein Pflicht-Workflow führt sie auf dem PR aus, und kein PR könnte ein Token holen (Dependabot-PRs bekommen
  keine Actions-Secrets). Seit Kit 0.96.0 hebt Dependabot diesen Pin in jedem Repository, und jeder Bump blieb liegen.
  Die Reihenfolge: Dieses Repository hebt seinen eigenen Pin, ein Release folgt, ein aufrufendes Repository übernimmt das
  Release (Bump dieses Workflow-Repositorys, unten), danach mergt sein eigener Bump der Action bei der nächsten Prüfung
  (Sechs-Stunden-Lauf oder `@dependabot rebase`). Ein anderer Commit, eine unlesbare Datei oder ein unlesbarer Diff
  halten wie bisher. In diesem Repository selbst ruft der Wrapper die Datei lokal auf, gelesen wird also die Datei des
  PR-Kopfs: Sie läuft direkt nach dem Merge (eine Nachlauf-Abnahme wie `post_merge_verified`; die Aufrufer bleiben bis
  zum Release auf ihrem Tag). Dort bürgte der PR für sich selbst, deshalb zählt nur ein Minor- oder Patch-Schritt genau
  dieser Abhängigkeit (Update-Typ von Dependabot).
- **Bump dieses Workflow-Repos** (seit 1.5.0): Ein Minor- oder Patch-Sprung mergt wie jeder grüne Dependabot-Bump.
  Dazu muss alles gelten: Dependabots Update-Typ jedes Eintrags dieses Repos ist `semver-minor` oder `semver-patch`;
  der Diff hebt jeden Pin (`@<40 hex>  # vX.Y.Z`) auf einen Commit und eine höhere Version im selben Major (mindestens
  1); und dieser Commit ist der Commit des Tags `vX.Y.Z` hier. Die eigene CI des Release hat die Workflows abgenommen;
  sie laufen in keinem Workflow auf dem PR, daher überspringt die Action-Prüfung sie. Andere Actions im selben PR
  folgen ihrer eigenen Regel.
- **Action-Pins ohne `action.yml`:** Ein Repository kann ein anderes Repository als Action pinnen, nur damit Dependabot
  es hebt (ein Auslöser, nie ausgeführt), während ein Pflicht-Job den Pin liest und das Genannte ausführt.
  `action_pin_jobs` nennt solche Pins als `<owner/repo>=<workflow>:<job>`; der Workflow muss in `required_workflows`
  stehen. Ein Bump genau dieser Action gilt als abgenommen, wenn der genannte Job auf dem Kopf grün gelaufen ist; ein
  übersprungener, roter oder fehlender Job hält den PR. Eine Action ohne Eintrag bleibt wie bisher liegen.
- **Release-PR der App** (`app_pr: release`): Zweig `release/v<version>`, nur `release_files`. Nach dem Merge wird
  `release.yml` angestoßen, um den Tag zu setzen.
- **Pin-PR der App** (`app_pr: pin`): nur Pin-Zeilen von Abbildern mit `pin_prefix`, Inventar-Pins (`pin_lines`,
  `pin_fragments`), Release-Anhänge, deren Hashes zur SHA256SUMS des Release passen (`pin_attachments`), und Kopien der
  gepinnten Quelle (`pin_copies`, unten).
- **Kopien der Quelle im Pin-PR** (`pin_copies`): Ein Repo, das eine Datei einer gepinnten Quelle als Kopie hält (ein
  Prüf-Gegenstück, das seine CI nicht selbst holen kann, etwa aus einem privaten Repo), lässt den Pin-PR die Kopie mit
  dem Pin heben. Eintrag `<kopie>=<owner/repo>:<pfad>@<schlüssel>`, `<schlüssel>` einer aus `pin_lines`: Die Kopie gilt
  nur, wenn der PR genau diesen Schlüssel hebt und ihr Git-Blob am Kopf gleich dem Blob von `<pfad>` in `<owner/repo>`
  am neuen Pin-Wert ist (gelesen mit einem App-Token für diese Quelle, nur Lesen). Eine Begleitdatei `<datei>=@<schlüssel>`
  (Herkunftsnotiz) fährt nur mit einer angenommenen Kopie ihres Schlüssels mit, und nur, wenn jede geänderte Zeile eine
  Zeile `<Feld>: <wert>` ist und eine hinzugefügte den neuen Pin nennt; ihren Inhalt (Commit = Pin, Prüfsumme = Kopie)
  prüft ein Pflicht-Check des Repos.
- **Doku-PR:** Zweig `docs/<thema>`, `doku/<thema>` oder `backlog`, Autor mit Schreibrecht, nur Markdown-Doku
  (README/CHANGELOG in der Wurzel, `docs/`, `backlog/`, `i18n/`), und die hinzugefügten Zeilen sind nicht überwiegend
  Deutsch, außer die Datei ist eine Übersetzung (`docs_language: de` erlaubt deutsche Doku).

Ein Dependabot-PR, der `image_paths` berührt, stößt nach dem Merge `release.yml` mit `automatik=vorbereiten` an.

## Was bei einem Menschen bleibt

Der Workflow kommentiert einmal je Grund und lässt den PR liegen:

- fremde Commits, ein Fork, ein Ökosystem oder eine Action, die kein Pflicht-Check abnimmt;
- ein roter Pflicht-Workflow auf aktueller Basis (auf veralteter Basis zieht die App den Zweig erst nach, einen
  Dependabot-Zweig mit einem Merge-Commit der Basis; ist dieser Nachzug schon der Kopf und jünger als drei Stunden,
  wartet der nächste auf den Lauf alle sechs Stunden, denn jeder startet die ganze CI neu, während eine
  geschäftige Basis weiterzieht);
- ein verwaister Dependabot-PR (Dependabot sagt es selbst, oder kein Eintrag der `dependabot.yml` erzeugt den Zweig);
- ein Dependabot-PR, dessen Kopf-Zweig fehlt (er kann nie mergen; ein Kommentar, ein Schließen ließe Dependabot diese
  Version überspringen);
- ein Bump dieses Workflow-Repos selbst mit Major-Sprung oder mit unklarem Sprung (kein Update-Typ, ein Pin ohne
  Versionskommentar, ein Commit, der nicht der Tag seiner Version ist, eine 0.x-Version, uneinige Pins): Ein
  kompromittiertes oder brechendes Release soll sich nicht über den Workflow verbreiten, den es ändert;
- ein Entwurf (ein Halt durch einen Menschen).

## PRs ohne Kopf-Zweig

Ein PR, dessen Kopf-Zweig gelöscht wurde, bleibt offen und kann nie mergen; sein Commit liegt auf keinem Zweig, die Suche
über den Commit findet keinen PR. Der Sechs-Stunden-Lauf listet jeden offenen Kopf, findet einen solchen PR unter den
offenen PRs und schließt ihn mit einem Kommentar, wenn die API für den Zweig 404 meldet, sofern es ein PR der App oder
ein Doku-PR ist: Die Release-Automatik (Pin-PR) bzw. der Autor legt einen neuen an. Ein Dependabot-PR bekommt nur einen
Kommentar. Entwürfe, Forks und Arten ohne Fall in diesem Workflow bleiben unberührt.

## Bruch-Releases halten

Ein Pin-PR wird mit Kommentar als Entwurf gehalten, wenn die Major-Version wechselt, wenn das Changelog der Quelle
zwischen altem und neuem Tag einen Bruch erklärt (Breaking, Removed, Migrationshinweise, `BREAKING`) oder wenn davon
etwas nicht lesbar ist. Den PR aus dem Entwurf nehmen gibt ihn frei; derselbe Grund hält ihn nicht noch einmal.

## Wartezeit ohne Registry-Datum

Dependabot überspringt seine Wartezeit bei Registries ohne Veröffentlichungsdatum. Ein Docker-PR mit so einem Abbild
mergt erst, wenn die erste Sichtung des Abbilds (über Dependabots PRs der letzten 14 Tage) mindestens die Wartezeit alt
ist; bis dahin trägt er das Label `waiting-period`.

## Gestapelte Pin-PRs

Ein Pin-PR, der auf einem jüngeren, grünen Pin-PR ohne Entwurf steht, wartet auf ihn; verliert der untere PR seinen
Vorrang (Entwurf, rot, älter als 6 h), mergt der obere und schließt ihn.

## Pin-PR im Konflikt

Ein Pin-PR der App (bei konfigurierter App), der mit der Basis kollidiert, wird neu aufgesetzt, statt liegen zu bleiben:
`decide` wendet die Pin-Zeilen des PR (`image: <name>:<tag>@sha256:<digest>` oder Inventarzeilen `<key>: <40 hex>`) auf
die Dateien an, wie die Basis sie jetzt hat, und `act` schreibt einen Commit auf den Basis-Kopf und setzt den Bot-Zweig
`pin/…` per Force-Push darauf (der Stand, den ein Neubau der Quelle erzeugt). Danach läuft die PR-CI auf dem neuen Kopf,
und der PR mergt wie üblich. Nur solange der Zweig noch auf dem geprüften Kopf steht und jeder Commit des PR von der App
stammt. Ein PR mit mehr als geänderten Pin-Zeilen-Dateien (Anhänge, Kopien, Fragmente), dessen Abbild die Basis nicht
mehr hat oder dessen Pins die Basis schon trägt, bleibt liegen: ein Kommentar nennt den Grund, von Hand. Ein gestapelter
Pin-PR bleibt seinem Stapel überlassen.

## Merge-Weg

Mit App wird ein PR, der genau ein Commit über der Basis liegt, per Fast-Forward gemergt (die Basis trägt dann genau den
Commit, den die PR-CI geprüft hat); sonst Squash. Der Kopf-Zweig wird erst gelöscht, wenn GitHub den PR als gemergt
zeigt, und nur, solange er noch auf den gemergten Kopf zeigt und kein offener PR ihn als Kopf nutzt: Ein Pin-Bot kann
in den Minuten zwischen Merge und Löschen einen neuen Kopf unter demselben Namen pushen und einen neuen PR öffnen;
dieser Zweig bleibt.

Einen grünen Dependabot-Kopf, der hinter der Basis liegt, squasht der Auto-Merge mit App nicht: Ohne Branch-Protection,
die einen aktuellen Zweig verlangt, zeigt GitHub ihn als mergebar, und der Squash legte einen Baum auf die Basis, den kein
PR-Lauf geprüft hat; der Push-Lauf des Standardzweigs wiederholt dann die ganze CI. Die App holt ihn erst nach
(Merge-Commit der Basis), die PR-CI prüft den Baum, der gemergt wird, und der Squash dieses Kopfs trägt genau den
geprüften Baum; das Kit-Skript `scripts/_pr_run.sh` übernimmt dessen PR-Lauf auf dem Standardzweig. Ist der Kopf schon
das Nachholen der App aus den letzten drei Stunden, wartet das nächste auf den Sechs-Stunden-Lauf (dieselbe Regel wie
bei einem roten Kopf).

## Wöchentlicher Neubau

Mit einem zweiten Zeitplan im Aufrufer ruft `rebuild-check` das `scripts/_release_automatik.py neubau` des aufrufenden
Repos auf und stößt ein Patch-Release an, wenn sich das Basis-Abbild bewegt hat oder das veröffentlichte Abbild einen
behebbaren High/Critical-Befund hat. Abschalten mit der Repo-Variable `WEEKLY_REBUILD=off`.

<br /><br />
