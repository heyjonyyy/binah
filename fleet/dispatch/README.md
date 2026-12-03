# Fleet dispatcher

A local dispatcher with no LLM in its own logic. Cron runs it on Jhonny's machine. It picks ready issues across the fleet, starts a coding agent on each, checks the result itself, and writes `state.json`. Only the agent sessions use a model.

## What one run does

1. Takes a lock, so two runs never overlap. A second run exits at once.
2. For each repo, checks the latest `gate` run on the default branch. If it failed, it opens a `main is red` issue labeled `p1` and `ready`, unless one is already open.
3. Selects open issues labeled `ready`, not labeled `blocked`, not blocked by an open issue, and with no open linked PR. A PR counts as linked if GitHub links it, its body says `Closes #N`, or its branch starts with the issue's branch prefix. The order is `p1`, `p2`, `p3`, unlabeled, then oldest first.
4. Runs up to `max_jobs_per_run` issues (all of them with `--full`), `concurrency` at a time. Each job:
   - creates a worktree on branch `agent/<issue>-<slug>` from the default branch;
   - starts the agent command with the prompt (`/pstack:poteto-mode`, the issue, `Verify: ./scripts/verify.sh`, and the draft PR instruction);
   - checks, without trusting the agent: an open PR exists from the branch, its head is the local head, every commit has an AI co-author trailer, and `./scripts/verify.sh` passes;
   - starts a second, fresh session in plan mode that reviews the diff against the issue and answers `PASS: <reason>` or `FAIL: <reason>`.
5. Acts on the attempt:
   - PASS, with verify green, runs `gh pr ready`.
   - Any failure comments on the PR and counts as a retry. After `max_retries` retries, the issue gets the `blocked` label and a comment with the last reason.
   - If an action was blocked by a permission rule or the safety classifier and the attempt did not pass, there is no retry. The issue gets the `blocked` label and a comment that names the action, and `state.json` records it under `decisions`.
6. Writes `state.json`.

## Setup

1. Create the dispatcher token (see GitHub token) and save it to `~/.config/binah/dispatch-token` with mode 600.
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
| `token_file` | `~/.config/binah/dispatch-token` | The scoped token. A live run refuses to start without it. |
| `approvals` | `~/.local/state/binah/approvals.jsonl` | "ok #N" records written by `fleet/merge-guarded.sh`. `BINAH_APPROVALS` overrides it. |

To switch to another agent, such as Grok Build, change `agent_command`, `review_command` and, if its denial messages differ, `blocked_patterns`. The dispatcher reads Claude Code's `stream-json` result for `permission_denials`. For any other output it falls back to `blocked_patterns` and the review's `PASS` or `FAIL` line.

`agent/` is not in `policy/branch-name.regex`. A repo that runs binah's pre-push hook or hygiene check rejects pushes from these branches. Either add `agent` to the regex (Tier A) or set `branch_template` to a name the regex allows, for example `feat/agent-{issue}-{slug}`.

## GitHub token

A live run uses only the token in `token_file`, never Jhonny's own `gh` login. Before it starts, the dispatcher sets `GH_TOKEN` and points git's credential helper for github.com at that token. The agent and review sessions inherit both settings, so every `gh` call and every `git push` from a job uses the scoped token. Without the file, `run` exits with code 2 and does nothing. `run --dry-run` and `sync-labels` are read-only or run by Jhonny, so they use the normal login.

Create a fine-grained personal access token for `jesuisjony`. Give it access only to the fleet repos and these repository permissions:

| Permission | Access | Used for |
|---|---|---|
| Metadata | Read | Required by GitHub |
| Contents | Read and write | Pushing the job branch |
| Pull requests | Read and write | Opening the draft PR, `gh pr ready`, PR comments |
| Issues | Read and write | Labels, comments, the `main is red` issue |
| Actions | Read | Gate runs and workflow names |
| Commit statuses | Read | PR check results |

Leave every other permission at No access. Administration, Secrets, Variables and Workflows stay off. Without Workflows, a job cannot change `.github/workflows`. `fleet/merge-guarded.sh` does not use this token, because it runs on Jhonny's "ok #N" with Jhonny's own login.

## Unapproved bypass

Before `fleet/merge-guarded.sh` merges, it appends a record with the repo, PR number and head commit to `approvals`. On every run, the dispatcher checks each PR merged into a default branch in the last 24 hours. If the PR's gate was not green and no record matches its repo, number and head commit, the PR goes into `unapproved_bypass` with who merged it and which checks failed. Repos with no `gate` workflow are skipped, and `repos_without_gate` lists them.

An admin merge made in the GitHub web page, or with `gh pr merge --admin` directly, shows up here, as it should. The record file is local and not tamper-proof. The agent settings deny the agent sessions any command that names `merge-guarded` or `record-ok` and any edit under `~/.local/state/binah/`, but like the other deny rules, this stops mistakes, not a determined workaround.

## Agent settings

`fleet/agent-settings.json` is applied to every dispatcher session through `--settings` in the commands above. Its deny rules add to the user's and project's own rules, and a deny at any level wins. It denies `gh pr merge`, `gh api` calls on rulesets, branch protection and repo settings, `gh repo edit`, `gh secret`, `gh variable`, pushes to `main`, and force pushes. It also sets `attribution.commit`, so every agent commit carries the Claude co-author trailer.

Deny rules match the command text, so they stop an honest mistake, not a determined workaround. `sh -c "gh pr merge ..."` or a full path to `gh` does not match. The real limits are on GitHub: the ruleset on `main` (required `gate`, no direct or force pushes) and the scoped dispatcher token. To make the rules impossible to override on this machine, copy them into Claude Code's managed settings.

## Commands

```
python3 fleet/dispatch/dispatch.py run              # up to max_jobs_per_run issues
python3 fleet/dispatch/dispatch.py run --full       # every ready issue
python3 fleet/dispatch/dispatch.py run --dry-run    # read only; print the plan and state
fleet/dispatch/sync-labels [--apply]
python3 fleet/dispatch/dispatch.py verdict <owner/repo> <pr>   # what fleet/merge-guarded.sh decides
```

## Cron

Cron uses the machine's time zone. America/Argentina/Salta is UTC-3 all year, so 06:00 there is 09:00 UTC. Cron also starts with a short `PATH`, so set it to where `gh`, `claude`, `git` and `python3` live. `gh` and `claude` must be logged in for this user.

```
PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
15 */2 * * * cd ~/binah && python3 fleet/dispatch/dispatch.py run >> ~/Library/Logs/binah-dispatch.log 2>&1
0 6 * * * cd ~/binah && python3 fleet/dispatch/dispatch.py run --full >> ~/Library/Logs/binah-dispatch.log 2>&1
```

The second line assumes the machine runs on Salta time. On a UTC machine, use `0 9 * * *`. A run that starts while another holds the lock exits at once, so an overlap is harmless.

## state.json

The only file Cat reads. It is rewritten after every run and is gitignored.

| Key | Content |
|---|---|
| `ran` | Jobs this run: issue, branch, attempts, outcome (`passed`, `failed`, `blocked`, `skipped`), PR, reason |
| `queue` | Ready issues still waiting |
| `open_prs` | Every open PR in the fleet with its gate verdict |
| `merged_last_24h` | PRs merged in the last 24 hours |
| `failed` | Jobs that ran out of retries this run |
| `blocked` | Open issues labeled `blocked`, with the dispatcher's reason when it knows one |
| `waiting_for_approval` | PRs whose only red gate jobs are `approval` and maybe `guard` |
| `red_gate.guard_only_needs_jhonny` | PRs where only `guard` is red. Jhonny reviews and runs `fleet/merge-guarded.sh`. |
| `red_gate.broken_needs_fix` | PRs with any other red check |
| `stuck_over_3_days` | Open PRs created more than 3 days ago |
| `base_merged_or_deleted` | Open PRs whose base branch was merged or deleted |
| `unlabeled_issues` | Open issues with no labels |
| `unapproved_bypass` | PRs merged into a default branch in the last 24 hours with a gate that was not green and no matching "ok #N" record |
| `main_red` | Repos whose latest `gate` run on the default branch failed |
| `repos_without_gate` | Repos with no `gate` workflow yet |
| `decisions` | Blocked actions and other decisions, newest last |
| `history` | The last 100 jobs |
| `errors` | `gh` errors; that repo was skipped this run |
