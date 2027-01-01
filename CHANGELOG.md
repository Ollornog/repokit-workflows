# Changelog

All notable changes to this project are documented in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html): a major version changes the inputs,
secrets or permissions a caller has to pass.

## [Unreleased]

## [1.6.2] - 2027-01-01

### Fixed

- `auto-merge.yml`: the waiting period of a Docker PR without a registry date no longer restarts at every catch-up. It
  was counted from the newest commit of the PR; a PR that waits three days is far behind the base, so the app's catch-up
  merge became the newest commit and the wait began again, for ever. It now counts from the newest commit that is not the
  app's catch-up (the same `CATCH_UP` filter as the foreign-commit check); a Dependabot rebase still restarts it. No new
  input, secret or permission.

## [1.6.1] - 2026-12-30

### Fixed

- `auto-merge.yml`: a pin PR of the app that conflicts with the base no longer lies until someone notices (a fleet
  repository's pin PR sat days in conflict). With the app, `decide` re-applies the PR's pin lines to the files as the base
  has them now and the new `repin` action of `act` writes one commit on the base head and force-pushes the bot branch
  `pin/…` to it, only while the branch still stands at the checked head. A PR that carries more than modified pin-line
  files, whose image the base lost or whose pins the base already carries gets one comment and stays by hand. No new
  input, secret or permission (the app token already holds contents: write).

## [1.6.0] - 2026-12-30

### Added

- `renovate.yml`: optional input `allowed_post_upgrade_commands` (JSON array of regular expressions, default empty:
  none). It becomes `RENOVATE_ALLOWED_POST_UPGRADE_COMMANDS` of the Renovate container, passed by name after a check that
  it is a JSON array of strings. A caller that needs a post-upgrade task (for example a checksum written after a source
  archive bump) can now use the shared workflow instead of its own `docker run`. The Renovate pin itself is raised by
  Dependabot in `renovate.Dockerfile` (45.44.5 here).
- `auto-merge.yml`: a second `schedule` line `"11 3,9,15,21 * * *"` in the wrapper counts as the six-hour run (heads of
  open PRs are dispatched) and not as a weekly rebuild. It is a net for a six-hour run that GitHub skips or delays
  (TinySesam: 09:55, 04:53, 22:13 on 12-13). The wrapper written by repokit gets the line with the next kit update; a
  wrapper without it behaves as before. No new input, secret or permission.

## [1.5.1] - 2026-12-29

### Fixed

- `auto-merge.yml`: a Dependabot bump of `actions/create-github-app-token` was held in every repository ("runs in no
  required workflow on the PR"). Since kit 0.96.0 Dependabot raises that pin in each repository, where it runs only in
  scheduled or tag workflows (Renovate, release), and no PR can mint an app token. Now an updated action counts as
  verified when `auto-merge.yml` as it runs (`job.workflow_sha`) pins the same action at exactly the PR's new commit:
  every merge of the repository already depends on that commit (job `act`), so the bump adds no new risk. In this
  repository itself the PR head's file is read (the wrapper calls it locally; it runs right after the merge), and only
  a minor or patch step of that dependency counts. Another commit, a file without a patch, an unreadable file or diff
  still holds. New helper `pinned_by_shared`, tests in `tests/test_helpers.py` and `tests/test_decide.py`. No
  new input, secret or permission.

- `tests/test_repo.py`: the PyPI host is an allowed host in the address check. Kit 0.101.1 names it in `tests/_kit/automerge.py`,
  so the kit update PR was red on "only neutral example addresses" since 2026-12-17.

## [1.5.0] - 2026-12-14

### Changed

- `auto-merge.yml`: a Dependabot bump of this workflow repository with a minor or patch step merges like any green
  bump (decision of 2026-12-14). Until now every such bump was only commented and merged by hand, so that a compromised
  release could not spread through the auto-merge; each release then meant one hand merge per calling repository. The
  step must be clear from both sides: Dependabot's update type of every entry of this repository is minor or patch,
  the diff raises every pin to one commit and one higher version in the same major (0.x never), and that commit is the
  commit of the version's tag here (read with the caller's token). A major step and anything unclear stay accompanied,
  with the reason in the comment. The workflows of this repository are skipped in the check that an updated action runs
  in a required workflow (a reusable workflow is a job, never a step on the PR). No new input, secret or permission. A
  caller takes the rule with its first bump to this version, which is still accompanied.

### Fixed

- `scripts/check.sh`: actionlint hung until the job's timeout once the `check` step of `auto-merge.yml` grew past
  64 KiB (it writes a run script into shellcheck's stdin before it starts the process, rhysd/actionlint#763; the step
  was 65 285 bytes before this change). `auto-merge.yml` is now linted without actionlint's shellcheck
  (`tests/test_decide.py` already runs shellcheck over every run block of it); every other workflow keeps it, and a new
  test holds their run blocks below 60 KiB.

## [1.4.0] - 2026-12-14

### Added

- `auto-merge.yml`: new input `pin_copies` (optional, default empty): a pin PR of the app may raise a copy of a file of
  its source together with the inventory pin, when the copy's git blob at the head equals the blob of the source file at
  the new pin value. Entry `<copy>=<owner/repo>:<path>@<key>` (`<key>` one of `pin_lines`), plus an optional companion
  `<file>=@<key>` (a provenance note: only `<Field>: <value>` lines, one naming the new pin). The source is read with a
  new app token (contents read, only the source repositories of the entries). A fleet repository keeps such a copy as
  the test counterpart of a private source; its pin PR was held as "changes more than …" until now. No new permission
  for callers.

### Fixed

- `auto-merge.yml`: a merge GitHub refuses after `decide` saw the PR mergeable no longer leaves the PR lying. When two
  PRs merged in the same minute, the second squash met a moved base ("24 of 24 required status checks are expected" with
  branch protection that asks for an up-to-date branch), and nothing checked that head again until the six-hour run,
  which GitHub started 14 hours later. `act` now starts one `workflow_dispatch` run for exactly that head at once
  (`decide` then brings the branch up); a dispatched run does not start another. New output `workflow_file` of `decide`,
  no new permission (`act` already holds `actions: write`).

## [1.3.0] - 2026-12-14

### Fixed

- `auto-merge.yml`: a green Dependabot head behind the base is brought up (with the app) instead of squashed. Without
  branch protection that asks for an up-to-date branch GitHub shows it as CLEAN, and the squash put a tree on the base
  that no PR run had checked, so every such bot merge ran the whole CI on the default branch (25-90 min) and held up
  other merges. After the catch-up the PR CI checks the tree that merges; its squash is taken over by the kit's
  `scripts/_pr_run.sh`. The app's own catch-up of the last three hours waits for the six-hourly run (like a red head).
  Other PR kinds, no app or an unreadable compare: squash as before.
- `auto-merge.yml`: after a fast-forward merge the head branch is deleted only while it still points at the merged
  head (`delete-branch` reads the exact ref right before the DELETE) and no open PR uses it as head (`confirm-merged`).
  A pin bot had pushed a new head to the same branch name and opened a new PR two minutes after the merge; the
  deletion, which waited for a runner, then removed the new PR's branch and left that PR unmergeable. New output `sha`
  of `confirm-merged`, no new permission.

## [1.2.0] - 2026-12-13

### Added

- `renovate.yml`: reusable workflow for the repositories that run Renovate themselves (inputs `runner`, `app_client_id`,
  secret `AUTOMERGE_APP_KEY`). The caller keeps the triggers, the concurrency group and the permissions; the Renovate
  version is read from `renovate.Dockerfile` at the commit the caller pins, so Dependabot raises it in one place.
  The shared preset `renovate/base.json` holds the settings that the repositories had in common (dashboard off, no hourly
  limit, label, three days of waiting, automerge by Renovate itself). CI job `renovate-pin`: the pinned Renovate
  validates the preset with `--strict`. See docs/renovate.md.

- CI job `grype-pin` (`tests/grype_pin_abnahme.py`): a bump of the grype pin (`grype.Dockerfile`) is accepted only
  if grype of the new version runs, reports that version and the rebuild check's readers (`behebbare_treffer`,
  `schichten_aus`) understand its JSON report over a pinned old Alpine. Until now only `grype version` ran, so a changed
  report form would have turned every weekly rebuild of the calling repositories into "no reason" unnoticed. The judgement
  is tested offline (`tests/test_grype_abnahme.py`).

### Fixed

- `auto-merge.yml`: an open PR whose head branch was deleted is no longer left alone. The commit is on no branch, so the
  lookup `commits/<sha>/pulls` was empty ("no PR for <sha>") and the PR could never merge (a pin PR sat four days in a
  fleet repository). The six-hour run now finds it among the open PRs: the PR of the app and docs PRs are closed with a
  comment (what opened them makes a new one), a Dependabot PR gets one comment and stays open (closing it would tell
  Dependabot to skip that version). Only PRs of the repository itself, no drafts, only when the API says 404 for the
  branch. New decision `close`, new step in `act` (workflow token, no new permission).

### Changed

- `auto-merge.yml`: a red Dependabot head that is the app's own catch-up merge of the last three hours is not brought up
  again; the next catch-up waits for the six-hourly run. On a busy base the red head was brought up after every red
  workflow (seven catch-ups in three hours in one repository, each a full CI run). A green head that is behind is
  brought up as before.

## [1.1.0] - 2026-12-13

### Added

- `auto-merge.yml`: input `action_pin_jobs` (`<owner/repo>=<workflow>:<job>`). A Dependabot bump of an action pin
  without `action.yml` (a trigger that never runs) counts as verified when the named job of a required workflow ran
  green on the head; a skipped, red or missing job holds the PR, an action without an entry is held as before.

- The shared test base of repokit (hygiene: no private infrastructure, no secrets, pinned actions, texts, backlog)
  and a backlog with milestone M-1.

### Changed

- The repository's own Dependabot entry excludes `Ollornog/*` from the cooldown.

## [1.0.0] - 2026-12-09

### Added

- `auto-merge.yml`: reusable auto-merge for Dependabot PRs, release and pin PRs of a GitHub App and
  docs PRs, with breaking-release hold, waiting period without a registry date, stacked pin PRs,
  fast-forward merge and the weekly rebuild check. A Dependabot bump of this repository is never
  merged by it.
- `repeat-gate.yml` and `repeat-compare.yml`: the nightly repeat run of a repository's CI workflow.
- Tests of the shell helpers and the decision step against a `gh` stand-in, structure checks,
  actionlint with shellcheck.
