# Auto-merge rules

<b>English</b> · <a href="../i18n/auto-merge.de.md">Deutsch</a>
<br /><br />

What [`auto-merge.yml`](../.github/workflows/auto-merge.yml) merges, what it leaves to a human, and why.

## When it runs

- At the end of every required workflow (`workflow_run`): whoever finishes last merges, the others end with "waits
  for …".
- When a PR leaves the draft state (`pull_request` ready_for_review): its head is checked at once.
- Every six hours (`schedule`): one `workflow_dispatch` run per open PR, so that a PR is checked again when only the
  world changed (the default branch turned green, a late check reported, the ten-minute deadline ran out).
- Optional net (since 1.6.0): a second `schedule` line `"11 3,9,15,21 * * *"` in the wrapper, three hours off the first.
  It does the same as the six-hour run (and never the weekly rebuild), so a PR waits at most about three hours for a
  re-check when GitHub skips or delays one of the two. A wrapper without the second line behaves as before.
- After a refused merge (`act`): GitHub refused the squash although `decide` saw the PR mergeable, mostly because
  another PR merged in the same minute (with branch protection that asks for an up-to-date branch the PR is then
  behind: "N of N required status checks are expected"). Nothing else starts a run for that head any more, and the
  six-hour run is late or skipped at times, so `act` starts one `workflow_dispatch` run for exactly that head at once;
  `decide` then brings the branch up. A dispatched run does not start another one.
- Why not `gh pr merge --auto`: a merge with the workflow token starts no workflow on the default branch. With the
  GitHub App the merge push starts them; without it the workflow dispatches the post-merge workflows itself.

## What merges by itself

A PR merges once every required workflow ran green for exactly its head and GitHub shows it as mergeable, and:

- **Dependabot:** all commits from Dependabot (or the app's catch-up merge commit), an ecosystem that a required check
  verifies (`auto_ecosystems`), and for GitHub Actions every updated action runs in a required workflow on the PR (or
  is listed in `post_merge_verified`, or is an action pin listed in `action_pin_jobs`, or is pinned at the same commit
  by the shared workflows, below). Majors merge too.
- **An action the shared workflows run at the new commit** (since 1.5.1): every added `uses:` line of
  the action in the PR pins 40 hex (a file without a patch holds), and `auto-merge.yml` as it runs (the commit of the
  call, `job.workflow_sha`) pins the same action at that commit in a `uses:` line. Every merge of the repository already
  depends on that commit (the file runs it with the repository's app in job `act`); a broken one breaks the auto-merge
  first, and ci-wache reports it, so the bump adds no new risk. This is the case of `actions/create-github-app-token`: a repository uses it only
  in scheduled or tag workflows (Renovate, release), no required workflow runs it on the PR, and no PR could mint a
  token (Dependabot PRs get no Actions secrets). Since kit 0.96.0 Dependabot raises that pin in every repository, and
  every bump was held. The order is: this repository raises its own pin, a release follows, a calling repository takes
  the release (bump of this workflow repository, below), then its own bump of the action merges at the next check (the
  six-hourly run, or `@dependabot rebase`). Another commit, an unreadable file or an unreadable diff holds as before.
  In this repository itself the wrapper calls the file locally, so the PR head's file is read: it runs right after the
  merge (a post-merge check like `post_merge_verified`; the callers stay on their tag until the release). There the PR
  would vouch for itself, so only a minor or patch step of exactly this dependency counts (Dependabot's update type).
- **Bump of this workflow repository** (since 1.5.0): a minor or patch step merges like any green Dependabot bump. It
  needs all of: Dependabot's update type of every entry of this repository is `semver-minor` or `semver-patch`; the diff
  raises every pin (`@<40 hex>  # vX.Y.Z`) to one commit and one higher version in the same major (at least 1); and that
  commit is the commit of the tag `vX.Y.Z` here. The release's own CI verified the workflows; they run in no workflow
  on the PR, so the action check skips them. Other actions in the same PR follow their own rule.
- **Action pins without `action.yml`:** a repository may pin another repository as an action only to let Dependabot
  raise it (a trigger, never run), while a required job reads the pin and runs what it names. `action_pin_jobs` lists
  such pins as `<owner/repo>=<workflow>:<job>`; the workflow must be one of `required_workflows`. A bump of exactly
  that action counts as verified when the named job ran green on the head; a skipped, red or missing job holds the PR.
  An action without an entry is held as before.
- **Release PR of the app** (`app_pr: release`): branch `release/v<version>`, only `release_files`. After the merge
  `release.yml` is dispatched to set the tag.
- **Pin PR of the app** (`app_pr: pin`): only image pin lines with `pin_prefix`, inventory pins (`pin_lines`,
  `pin_fragments`), release attachments whose hashes match the release's SHA256SUMS (`pin_attachments`) and copies of
  the pinned source (`pin_copies`, below).
- **Copies of the source in a pin PR** (`pin_copies`): a repository that keeps a copy of a file of a pinned source (a
  test counterpart its CI cannot fetch, e.g. from a private repository) lets the pin PR raise the copy with the pin.
  Entry `<copy>=<owner/repo>:<path>@<key>`, `<key>` one of `pin_lines`: the copy is accepted only when the PR raises
  that key and the copy's git blob at the head equals the blob of `<path>` in `<owner/repo>` at the new pin value (read
  with an app token for that source, contents read). An optional companion `<file>=@<key>` (a provenance note) rides
  along only with an accepted copy of its key, and only when every changed line is a `<Field>: <value>` line and an
  added one names the new pin; its content (commit = pin, checksum = copy) is for a required check of the repository.
- **Docs PR:** branch `docs/<topic>`, `doku/<topic>` or `backlog`, author with write access, only Markdown docs (root
  README/CHANGELOG, `docs/`, `backlog/`, `i18n/`), and the added lines are not mostly German unless the file is a
  translation (`docs_language: de` allows German docs).

A Dependabot PR that touches `image_paths` dispatches `release.yml` with `automatik=vorbereiten` after the merge.

## What stays with a human

The workflow comments once per reason and leaves the PR:

- foreign commits, a fork, an ecosystem or an action no required check verifies;
- a red required workflow on the current base (on an outdated base the app brings the branch up first, a Dependabot
  branch with a merge commit of the base; when that catch-up is already the head and younger than three hours, the
  next one waits for the six-hourly run, because each one starts the whole CI again while a busy base moves on);
- an orphaned Dependabot PR (Dependabot said so, or no entry of `dependabot.yml` creates the branch);
- a Dependabot PR whose head branch is gone (it can never merge; one comment, closing it would make Dependabot skip
  that version);
- a bump of this workflow repository itself with a major step, or with a step that is not clear (no update type, a pin
  without version comment, a commit that is not the tag of its version, a 0.x version, pins that disagree): a
  compromised or breaking release must not spread through the workflow it changes;
- a draft (a hold by a human).

## PRs without a head branch

A PR whose head branch was deleted stays open and can never merge; its commit is on no branch, so the lookup by commit
finds no PR. The six-hour run lists every open head, finds such a PR among the open PRs and, when the API answers 404
for the branch, closes a PR of the app or a docs PR with a comment: the release automation (pin PR) or the author opens
a new one. A Dependabot PR only gets a comment. Drafts, forks and kinds this workflow has no case for are left alone.

## Holding breaking releases

A pin PR is held as a draft with a comment when the major version changes, when the source's changelog declares a break
between the old and the new tag (Breaking, Removed, migration notes, `BREAKING`), or when anything of it cannot be read.
Taking the PR out of the draft releases it; the same reason does not hold it again.

## Waiting period without a registry date

Dependabot skips its cooldown for registries without a publication date. A docker PR with such an image merges only when
the first sighting of the image (across Dependabot's PRs of the last 14 days) is at least the cooldown old; until then it
carries the label `waiting-period`.

## Stacked pin PRs

A pin PR stacked on a younger, green, non-draft pin PR waits for it; when the PR below loses its right of way (draft,
red, older than 6 h) the stacked one merges and closes it.

## Pin PR in conflict

A pin PR of the app (with the app configured) that conflicts with the base is set up again instead of lying: `decide`
re-applies the PR's pin lines (`image: <name>:<tag>@sha256:<digest>`, or `<key>: <40 hex>` inventory lines) to the files
as the base has them now, and `act` writes one commit on the base head and force-pushes the bot branch `pin/…` to it
(the state a rebuild of the source would make). The PR CI then runs on the new head and the PR merges as usual. Only while
the branch still stands at the checked head, and only when every commit of the PR is the app's. A PR that carries more
than modified pin-line files (attachments, copies, fragments), whose image the base no longer has, or whose pins the base
already carries stays: one comment says why, by hand. A stacked pin PR is left to its stack.

## Merge way

With the app, a PR that is exactly one commit on top of the base is merged by fast-forward (the base then carries the
very commit the PR CI checked); otherwise squash. The head branch is deleted only after GitHub shows the PR as merged,
and only while it still points at the merged head and no open PR uses it as head: a pin bot may push a new head to the
same name and open a new PR in the minutes between the merge and the deletion, and that branch stays.

A green Dependabot head that is behind the base is not squashed with the app: without branch protection that asks for
an up-to-date branch GitHub shows it as mergeable, and the squash would put a tree on the base that no PR run checked,
so the push run of the default branch repeats the whole CI. The app brings it up first (merge commit of the base), the
PR CI checks the tree that merges, and the squash of that head carries exactly the checked tree; the kit's
`scripts/_pr_run.sh` takes its PR run over on the default branch. When the head is already the app's catch-up of the last
three hours, the next one waits for the six-hourly run (the same rule as for a red head).

## Weekly rebuild

With a second schedule in the wrapper, `rebuild-check` runs the calling repository's
`scripts/_release_automatik.py neubau` and dispatches a patch release when the base image moved or the released image
has a fixable High/Critical finding. Switch off with the repository variable `WEEKLY_REBUILD=off`.

<br /><br />
