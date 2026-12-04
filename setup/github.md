# GitHub

- Last verified: 2026-10-13 (davar review)
- Docs to watch: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges

## What it's for
Code, PRs, CI (Actions), repo secrets.

## Prerequisites
Repo under `jesuisjony`; 2FA on the account.

## What the bot can automate
| Task | Connector |
|---|---|
| Read workflows, runs, PRs; create repos; commit docs | GitHub (user-GitHub-xai, cursor-github) |
| CI files (`ci.yml` copied from binah `fleet/templates/ci.yml`) | Cursor CloudAgent (PR) |
| List which secret names exist | *unverified* via connector; otherwise Jhonny runs `gh secret list -R <repo>` |

## Manual steps for Jhonny
1. Merge settings: https://github.com/<owner>/<repo>/settings → allow squash only; automatic head-branch deletion on; default squash message "PR title and description" (see https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/configuring-commit-squashing-for-pull-requests).
2. Turn Copilot code review off: see https://docs.github.com/en/copilot/how-tos/use-copilot-agents/request-a-code-review/configure-automatic-review (exact path *unverified*).
3. Add repo secrets: https://github.com/<owner>/<repo>/settings/secrets/actions → New repository secret (names in the table).
4. Fine-grained token for Bugbot: https://github.com/settings/personal-access-tokens/new → only this repo → Pull requests: Read and write, Issues: Read and write → expiry 90 days → save as `BUGBOT_TRIGGER_PAT`.

## Secrets and tokens
| Name | Where stored | Scope | Rotation |
|---|---|---|---|
| `BUGBOT_TRIGGER_PAT` | repo Actions secret | fine-grained, one repo, Pull requests + Issues write | 90 days |
| `STAGING_API_URL` | repo Actions secret | config value, not a credential | on URL change |
| (Cloudflare, Railway, Expo) | repo Actions secrets | see their files | see their files |

## Security baseline
2FA; secret scanning + push protection on; Dependabot alerts on; fine-grained tokens only, one repo, expiring.

## Branch names and pull request bodies
The branch pattern is the one line in binah `policy/branch-name.regex`. Refa copies it with `scripts/binah-install`. The same install copies `templates/pull_request_template.md` to `.github/pull_request_template.md` and wires the hygiene job (branch name, pull request body, one pull request one job, current-tree secret scan). A body needs `## Why`, `## What changed`, and `## How to test`. Mobile changes add phone steps. UI changes name the design files the agent pulled with `scripts/sync-design-files.sh`.

## How to verify it works
A test PR: the `ci` workflow's `verify` job reports, branch-name and signature checks pass, Bugbot trigger comments `bugbot run` while the PR is a draft, and the PR squash-merges once CI is green.

## Recurring checks
| Check | Cadence |
|---|---|
| Required secret names present (`.github/required-secrets.txt`) | weekly |
| PAT expiry | 14 days before |
