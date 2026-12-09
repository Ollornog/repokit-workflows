# Contributing

<b>English</b> · <a href="i18n/CONTRIBUTING.de.md">Deutsch</a>
<br /><br />

Thanks for taking the time. Bug reports and pull requests are welcome.

## Ground rules

1. **Tests belong to the change.** A change of a workflow comes with a test in `tests/` in the same
   commit; a fix comes with a test that is red without it. Documentation and `CHANGELOG.md` move with it.
2. **Least permissions.** Every job declares its own `permissions:`; a job with write permission holds
   no logic, it only runs the one write call.
3. **No expression in a script.** Inputs and event fields reach a `run:` block only through `env:`.
4. **Pinned actions.** Every action is pinned by its full commit SHA with the version as a comment.
5. **The suite must be repeatable.** Run `./scripts/check.sh` twice; both runs must be green.

## Workflow

Work on a feature branch and open a pull request; CI runs on the pull request and on `main`.

```bash
git switch -c my-change
git config core.hooksPath .githooks    # once per clone
# ... edit, then:
./scripts/check.sh
git commit -am "Describe the change, not the diff"
git push -u origin my-change
```

Requirements: Python 3, bash, jq, yq, and Docker for actionlint.

## Style

- Code, comments and commit messages are English.
- Files are UTF-8 without BOM.
- Comments explain **why**, not what the next line does.

<br /><br />
