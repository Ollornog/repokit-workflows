# Mitwirken

<a href="../CONTRIBUTING.md">English</a> · <b>Deutsch</b>
<br /><br />

Danke für die Zeit. Fehlermeldungen und Pull Requests sind willkommen.

## Grundregeln

1. **Tests gehören zur Änderung.** Eine Änderung an einem Workflow kommt mit einem Test in `tests/`
   im selben Commit; ein Fix mit einem Test, der ohne ihn rot ist. Doku und `CHANGELOG.md` gehen mit.
2. **Kleinste Rechte.** Jeder Job nennt seine eigenen `permissions:`; ein Job mit Schreibrecht enthält
   keine Logik, er ruft nur den einen schreibenden Aufruf.
3. **Kein Ausdruck im Skript.** Eingaben und Ereignisfelder erreichen einen `run:`-Block nur über `env:`.
4. **Gepinnte Actions.** Jede Action ist per vollem Commit-SHA gepinnt, die Version als Kommentar.
5. **Die Suite ist wiederholbar.** `./scripts/check.sh` zweimal laufen lassen, beide Läufe grün.

## Ablauf

Auf einem Feature-Branch arbeiten und einen Pull Request öffnen; die CI läuft im Pull Request und
auf `main`.

```bash
git switch -c meine-aenderung
git config core.hooksPath .githooks    # einmal je Klon
# ... ändern, dann:
./scripts/check.sh
git commit -am "Die Änderung beschreiben, nicht den Diff"
git push -u origin meine-aenderung
```

Voraussetzungen: Python 3, bash, jq, yq und Docker für actionlint.

## Stil

- Code, Kommentare und Commit-Nachrichten auf Englisch.
- Dateien in UTF-8 ohne BOM.
- Kommentare erklären das **Warum**, nicht was die nächste Zeile tut.

<br /><br />
