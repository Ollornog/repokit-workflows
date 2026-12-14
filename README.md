<h1 align="center">repokit-workflows</h1>
<p align="center"><b>English</b> · <a href="i18n/README.de.md">Deutsch</a></p>

Reusable GitHub Actions workflows (`workflow_call`) that keep a set of repositories updating themselves:
Dependabot PRs, release and pin PRs of a GitHub App and docs PRs merge on their own once the required checks are green,
and a nightly run shows whether the test suite gives the same answer twice.

Each repository calls them from a thin wrapper pinned to a commit SHA. Dependabot raises the pin; that bump is never
merged by the workflow it changes (see [Updating the pin](#updating-the-pin)).

## Workflows

| File | Purpose |
|---|---|
| [`auto-merge.yml`](.github/workflows/auto-merge.yml) | Decides and merges Dependabot, release, pin and docs PRs; holds breaking releases as drafts; weekly rebuild check. Rules: [docs/auto-merge.md](docs/auto-merge.md) |
| [`repeat-gate.yml`](.github/workflows/repeat-gate.yml) | Nightly repeat run: anything new on the default branch since the last green run? |
| [`repeat-compare.yml`](.github/workflows/repeat-compare.yml) | Nightly repeat run: compares the two passes; one green and one red is a flaky test |
| [`renovate.yml`](.github/workflows/renovate.yml) | Renovate run by the repository itself; the Renovate version lives here (`renovate.Dockerfile`). With the shared preset [`renovate/base.json`](renovate/base.json). How to call: [docs/renovate.md](docs/renovate.md) |

## Calling `auto-merge.yml`

The wrapper keeps what a called workflow cannot take as input: the triggers, the permissions and the concurrency group.

```yaml
name: Dependabot Auto-Merge
on:
  workflow_run:
    workflows: ["CI"]            # the `name:` of every required workflow
    types: [completed]
  pull_request:
    types: [ready_for_review]
  schedule:
    - cron: "41 */6 * * *"       # exactly this line: the reusable workflow tells it from a weekly rebuild cron
  workflow_dispatch:
    inputs:
      head_sha: { description: "Head (SHA) of an open PR", required: false, type: string }
      rebuild: { description: "Weekly rebuild check now", required: false, type: boolean, default: false }
permissions: {}
concurrency:
  group: dependabot-auto-merge-${{ github.event.workflow_run.head_sha || github.event.pull_request.head.sha || inputs.head_sha || github.run_id }}
  cancel-in-progress: false
jobs:
  auto-merge:
    permissions:
      actions: write
      checks: read
      contents: write
      packages: read
      pull-requests: write
    uses: Ollornog/repokit-workflows/.github/workflows/auto-merge.yml@<40 hex commit SHA>  # vX.Y.Z
    with:
      runner: ubuntu-latest
      required_workflows: "ci.yml"
      auto_ecosystems: "github_actions pip"
      post_merge_workflows: "ci.yml"
      app_client_id: ${{ vars.AUTOMERGE_APP_CLIENT_ID }}
      weekly_rebuild: ${{ vars.WEEKLY_REBUILD }}
      head_sha: ${{ inputs.head_sha }}
      rebuild: ${{ inputs.rebuild == true }}
    secrets:
      AUTOMERGE_APP_KEY: ${{ secrets.AUTOMERGE_APP_KEY }}
```

Inputs are described in the workflow file. Values reach the scripts only through the environment, never as script
text. A secret is passed by name; `secrets: inherit` is not used.

## Calling the nightly repeat run

The two passes call the repository's own CI workflow, so they stay in the caller (`uses:` takes no expression):

```yaml
jobs:
  gate:
    permissions: { actions: read, contents: read }
    uses: Ollornog/repokit-workflows/.github/workflows/repeat-gate.yml@<sha>  # vX.Y.Z
  run-1:
    needs: gate
    if: ${{ needs.gate.outputs.run == 'true' }}
    uses: ./.github/workflows/ci.yml
  run-2:
    needs: [gate, run-1]
    if: ${{ !cancelled() && needs.gate.outputs.run == 'true' }}
    uses: ./.github/workflows/ci.yml
  compare:
    needs: [gate, run-1, run-2]
    if: ${{ !cancelled() }}
    permissions: {}
    uses: Ollornog/repokit-workflows/.github/workflows/repeat-compare.yml@<sha>  # vX.Y.Z
    with:
      gate: ${{ needs.gate.result }}
      gate_run: ${{ needs.gate.outputs.run }}
      run_1: ${{ needs.run-1.result }}
      run_2: ${{ needs.run-2.result }}
```

## Updating the pin

- Pin by commit SHA with the version as a comment. A tag or a branch would change the behaviour of every caller
  silently; GitHub follows no redirect for renamed repositories either.
- Dependabot (`github-actions`) raises the SHA and the comment in every wrapper of a repository in one PR. Exclude this
  repository from the cooldown (`cooldown: exclude: ["Ollornog/*"]`), otherwise the first three days bring no PR.
- `auto-merge.yml` merges a Dependabot PR that bumps its own repository only for a minor or patch step to a tagged
  release (decision of 2026-12-14, details in [docs/auto-merge.md](docs/auto-merge.md#what-merges-by-itself)). A major
  step or an unclear one gets a comment, and a human merges once the checks are green: a compromised or breaking
  release cannot spread itself through the auto-merge. A caller takes the new rule with its first bump to 1.5.0, which
  is still accompanied.

## Security

- Every action is pinned by SHA; every job declares the least permissions it needs; jobs with write permission hold
  no logic. `decide` reads the PR through the API and never checks out PR code.
- `main` is protected (required checks, no force push, no deletion); release tags cannot be moved or deleted.
- Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

## Development

```bash
./scripts/check.sh    # unit tests, actionlint (Docker), hygiene
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)
