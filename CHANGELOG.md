# Changelog

All notable changes to this project are documented in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html): a major version changes the inputs,
secrets or permissions a caller has to pass.

## [Unreleased]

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
