# Security Policy

<b>English</b> · <a href="i18n/SECURITY.de.md">Deutsch</a>
<br /><br />

## Reporting a vulnerability

Please report privately through GitHub's
[private vulnerability reporting](https://github.com/Ollornog/repokit-workflows/security/advisories/new)
or by mail to mail@ollornog.de rather than opening a public issue. Expect a first reply within
14 days.

## Scope

These workflows run with write permissions in the repositories that call them. Relevant are problems
that let someone change what they merge or run, for example:

- a way to get a PR merged that the rules in `docs/auto-merge.md` leave to a human;
- an input, branch name, commit message or PR field that reaches a shell as code;
- a job that holds more permissions than it needs, or a secret that reaches a log.

<br /><br />
