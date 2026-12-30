# Renovate, run by the repository

<b>English</b> · <a href="../i18n/renovate.de.md">Deutsch</a>
<br /><br />

[`renovate.yml`](../.github/workflows/renovate.yml) runs Renovate for a repository that lets it move what Dependabot
cannot (a Go toolchain, role pins, regex-matched versions). What Renovate moves stays the repository's business, in its
own `.github/renovate.json`; this repository holds what all such repositories share.

## What lives here

| Piece | What it is |
|---|---|
| `renovate.yml` | The run: reads the Renovate version, gets the app token, runs `docker run` of the pinned image. |
| `renovate.Dockerfile` | The Renovate version (tag and digest), read at the commit the caller pins. Not built; Dependabot (docker) raises it in one place for every caller. |
| `renovate/base.json` | Shared preset: dashboard off, no hourly limit, label `dependencies`, three days of waiting, automerge by Renovate itself (not the platform's). |

The git author, the platform commit, onboarding and the config requirement are not repository options; they are the
environment of the workflow.

## Calling it

The caller keeps the triggers, the concurrency group and the permissions (a group in caller and callee would deadlock):

```yaml
name: renovate
"on":
  schedule:
    - cron: "17 3 * * 1"          # GitHub cron is UTC
  workflow_dispatch:
  workflow_run:                   # the automerge: the end of the CI of a renovate/ branch starts the run that merges
    workflows: ["ci"]
    types: [completed]
permissions: {}
concurrency:
  group: renovate
  cancel-in-progress: false
jobs:
  renovate:
    if: >
      github.event_name != 'workflow_run' || (
        github.event.workflow_run.conclusion == 'success' &&
        github.event.workflow_run.head_repository.full_name == github.repository &&
        startsWith(github.event.workflow_run.head_branch, 'renovate/'))
    uses: Ollornog/repokit-workflows/.github/workflows/renovate.yml@<sha>  # vX.Y.Z
    with:
      runner: ubuntu-latest           # self-hosted in a private repository; it needs a Docker daemon
      app_client_id: ${{ vars.AUTOMERGE_APP_CLIENT_ID }}
      # allowed_post_upgrade_commands: '["^sh scripts/sum\\.sh path/Dockerfile$"]'   # optional, see below
    secrets:
      AUTOMERGE_APP_KEY: ${{ secrets.AUTOMERGE_APP_KEY }}
```

The repository's `.github/renovate.json` extends the preset and adds its own managers, rules and groups:

```json
{
  "extends": ["github>Ollornog/repokit-workflows//renovate/base#vX.Y.Z"],
  "enabledManagers": ["gomod"]
}
```

Pin the tag of the preset like the SHA of the workflow: a moving reference would change the behaviour of every
repository at once. The preset must be public (the app token is limited to the repository itself, and a private preset
cannot be read from there). Own values in the repository win over the preset.

### Post-upgrade commands (since 1.6.0)

The optional input `allowed_post_upgrade_commands` is a JSON array of regular expressions; each must match a whole command
line that a `postUpgradeTasks` entry of the repository's `renovate.json` may run (Renovate's
`allowedPostUpgradeCommands`). Empty (the default): no command is allowed. The workflow checks that the value is a JSON
array of strings and hands it to the container by name (`RENOVATE_ALLOWED_POST_UPGRADE_COMMANDS`), never on the command
line. Keep the patterns as narrow as the one command: the command runs with the repository's code and the Renovate
environment.

## Acceptance of the Renovate version

The CI job `renovate-pin` starts the pinned image and lets Renovate's own `renovate-config-validator --strict` check the
preset: a Renovate version that deprecates a setting of the preset (a migration note counts) is red here, in this
repository, and not in every caller.

## Taking it back

Remove `extends` and copy the preset's values into the repository's `renovate.json`; put the `docker run` of the old
workflow back. Nothing else depends on it.

<br /><br />
