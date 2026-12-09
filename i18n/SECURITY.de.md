# Sicherheitsrichtlinie

<a href="../SECURITY.md">English</a> · <b>Deutsch</b>
<br /><br />

## Schwachstelle melden

Bitte vertraulich über GitHubs
[private Schwachstellenmeldung](https://github.com/Ollornog/repokit-workflows/security/advisories/new)
oder per Mail an mail@ollornog.de melden, nicht als öffentliches Issue. Eine erste Antwort kommt
innerhalb von 14 Tagen.

## Umfang

Diese Workflows laufen mit Schreibrechten in den Repos, die sie aufrufen. Relevant sind Probleme,
mit denen jemand ändern kann, was sie mergen oder ausführen, zum Beispiel:

- ein Weg, einen PR mergen zu lassen, den die Regeln in `docs/auto-merge.md` einem Menschen lassen;
- eine Eingabe, ein Zweigname, eine Commit-Nachricht oder ein PR-Feld, das als Code in eine Shell gelangt;
- ein Job mit mehr Rechten als nötig, oder ein Geheimnis, das in ein Protokoll gelangt.

<br /><br />
