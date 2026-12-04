# Fleet dispatcher

A local dispatcher with no LLM in its own logic. Jhonny runs it by hand on their own machine; scheduled and unattended runs are parked (see `fleet/LEARNINGS.md`). It picks ready issues across the fleet, starts a coding agent on each, checks the result itself, and writes `state.json`. Only the agent sessions use a model.

## What one run does

1. Takes a lock, so two runs never overlap. A second run exits at once.
2. For each repo, checks the latest `ci` run on the default branch. If it failed, it opens a `main is red` issue labeled `p1` and `ready`, unless one is already open.
3. Selects open issues labeled `ready`, not labeled `blocked`, not blocked by an open issue, and with no open linked PR. A PR counts as linked if GitHub links it, its body says `Closes #N`, or its branch starts with the issue's branch prefix. The order is `p1`, `p2`, `p3`, unlabeled, then oldest first.
4. Runs up to `max_jobs_per_run` issues (all of them with `--full`), `concurrency` at a time. Each job:
   - creates a worktree on branch `agent/<issue>-<slug>` from the default branch;
   - starts the agent command with the prompt (`/pstack:poteto-mode`, the issue, `Verify: ./scripts/verify.sh`, and the draft PR instruction);
   - checks, without trusting the agent: an open PR exists from the branch, its head is the local head, every commit has an AI co-author trailer, and `./scripts/verify.sh` passes;
   - starts a second, fresh session in plan mode that reviews the diff against the issue and answers `PASS: <reason>` or `FAIL: <reason>`.
5. Acts on the attempt:
   - PASS, with verify green, runs `gh pr ready` and records the commit it verified.
   - Any failure comments on the PR and counts as a retry. After `max_retries` retries, the issue gets the `blocked` label and a comment with the last reason.
   - If an action was blocked by a permission rule or the safety classifier and the attempt did not pass, there is no retry. The issue gets the `blocked` label and a comment that names the action, and `state.json` records it under `decisions`.
6. Merges the PRs it owns. The dispatcher is the owning agent of its jobs' PRs, so it merges them once `./scripts/verify.sh` has passed locally and CI is green (`rules.md`). It does not check Bugbot threads; its own review session stands in for that review. A PR merges (`gh pr merge --squash --match-head-commit`) when it is ready, its base is the default branch, its `ci` checks are green, and its head is the exact commit a passed job verified. CI usually finishes after the job, so the merge happens on the next run. A pushed change after the verify blocks the merge. `--dry-run` lists these PRs under `would_merge` and merges nothing. Repos in `manual_merge_repos` are never merged; their green PRs stay under `ready_to_merge` for Jhonny. whale is there by default, because signer changes wait for Jhonny.
7. Writes `state.json`.

## Setup

1. Create the dispatcher token (see GitHub token). On a VPS, in CI or in a cloud session, put it in the `DISPATCH_TOKEN` environment variable from that environment's secret store. On a personal machine you may instead save it to `~/.config/binah/dispatch-token` with mode 600. `DISPATCH_TOKEN` wins when both exist.
2. Copy `config.example.json` to `config.json` (gitignored) and set each repo's local checkout path. A repo with no checkout is still reported, but its issues are skipped.
3. Create the shared labels once: `fleet/dispatch/sync-labels` shows the plan, `fleet/dispatch/sync-labels --apply` writes it. It creates missing labels and updates changed ones. It never deletes a label.
4. Check the plan with `python3 fleet/dispatch/dispatch.py run --dry-run`. It reads GitHub, prints the queue and the state it would write, and writes nothing.

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `repos` | | `{"repo": "owner/name", "path": "~/name"}` for each repo |
| `agent_command` | `claude -p --output-format stream-json --verbose --settings {settings}` | The agent. The prompt goes to stdin. `{settings}` becomes the absolute path of `settings`. |
| `review_command` | `agent_command` | The reviewer. The example runs it with `--permission-mode plan`, so it cannot write. |
| `settings` | `fleet/agent-settings.json` | Settings file passed to both sessions |
| `concurrency` | 1 | Jobs at the same time |
| `max_jobs_per_run` | 1 | Jobs per run without `--full` |
| `job_timeout_minutes` | 90 | Agent session limit. A timeout counts as a failed attempt. |
| `max_retries` | 2 | Retries after the first attempt |
| `branch_template` | `agent/{issue}-{slug}` | Job branch name |
| `trailer_pattern` | Claude, Cursor, Grok and other AI names | A commit without a match fails the attempt |
| `blocked_patterns` | classifier and permission denial text | Output lines that mean an action was blocked |
| `manual_merge_repos` | `["jesuisjony/whale"]` | Repos whose PRs the dispatcher never merges |
| `token_file` | `~/.config/binah/dispatch-token` | The scoped token, used when `DISPATCH_TOKEN` is unset. A live run refuses to start without one of them. |

To switch to another agent, such as Grok Build, change `agent_command`, `review_command` and, if its denial messages differ, `blocked_patterns`. The dispatcher reads Claude Code's `stream-json` result for `permission_denials`. For any other output it falls back to `blocked_patterns` and the review's `PASS` or `FAIL` line.

## GitHub token

A live run uses only the token in `token_file`, never Jhonny's own `gh` login. Before it starts, the dispatcher sets `GH_TOKEN` and points git's credential helper for github.com at that token. The agent and review sessions inherit both settings, so every `gh` call and every `git push` from a job uses the scoped token. Without the file, `run` exits with code 2 and does nothing. `run --dry-run` and `sync-labels` are read-only or run by Jhonny, so they use the normal login.

Create a fine-grained personal access token for `jesuisjony`. Give it access only to the fleet repos and these repository permissions:

| Permission | Access | Used for |
|---|---|---|
| Metadata | Read | Required by GitHub |
| Contents | Read and write | Pushing the job branch |
| Pull requests | Read and write | Opening the draft PR, `gh pr ready`, PR comments |
| Issues | Read and write | Labels, comments, the `main is red` issue |
| Actions | Read | CI runs and workflow names |
| Commit statuses | Read | PR check results |

Leave every other permission at No access. Administration, Secrets, Variables and Workflows stay off. Without Workflows, a job cannot change `.github/workflows`.

## Agent settings

`fleet/agent-settings.json` is applied to every dispatcher session through `--settings` in the commands above. Its deny rules add to the user's and project's own rules, and a deny at any level wins. It denies `gh pr merge` (the dispatcher merges, after its own verify and review), `gh api` calls on rulesets, branch protection and repo settings, `gh repo edit`, `gh secret`, `gh variable`, pushes to `main`, and force pushes. It also sets `attribution.commit`, so every agent commit carries the Claude co-author trailer.

Deny rules match the command text, so they stop an honest mistake, not a determined workaround. `sh -c "gh pr merge ..."` or a full path to `gh` does not match. The real limit is the scoped dispatcher token. To make the rules impossible to override on this machine, copy them into Claude Code's managed settings.

## Commands

```
python3 fleet/dispatch/dispatch.py run              # up to max_jobs_per_run issues
python3 fleet/dispatch/dispatch.py run --full       # every ready issue
python3 fleet/dispatch/dispatch.py run --dry-run    # read only; print the plan and state
fleet/dispatch/sync-labels [--apply]
```

## state.json

The dispatcher's own record of its runs. It is rewritten after every run and is gitignored. Cat does not read it: Cat builds the daily digest from GitHub (see `fleet/CAT.md`), because manual sessions never update this file.

| Key | Content |
|---|---|
| `ran` | Jobs this run: issue, branch, attempts, outcome (`passed`, `failed`, `blocked`, `skipped`), PR, reason |
| `queue` | Ready issues still waiting |
| `open_prs` | Every open PR in the fleet with its CI verdict (`green`, `pending`, `red`, `missing`) |
| `merged_last_24h` | PRs merged in the last 24 hours |
| `failed` | Jobs that ran out of retries this run |
| `blocked` | Open issues labeled `blocked`, with the dispatcher's reason when it knows one |
| `red_ci` | PRs with a failing or cancelled check |
| `merged` | PRs the dispatcher merged this run |
| `ready_to_merge` | Ready PRs into the default branch with green CI that are still open. Their owning agent merges them. |
| `stuck_over_3_days` | Open PRs created more than 3 days ago |
| `base_merged_or_deleted` | Open PRs whose base branch was merged or deleted |
| `unlabeled_issues` | Open issues with no labels |
| `main_red` | Repos whose latest `ci` run on the default branch failed |
| `repos_without_ci` | Repos with no `ci` workflow yet |
| `decisions` | Blocked actions and other decisions, newest last |
| `history` | The last 100 jobs |
| `errors` | `gh` errors; that repo was skipped this run |
