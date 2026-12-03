# AGENTS.md

## Purpose

<One or two sentences: what this repo is and who uses it.>

## Do not touch

- Any path listed in `.github/guard-paths`. The `gate` check fails on them with "sensitive paths touched, needs Jhonny".
- Installed plugin or skill caches. Fix a broken skill upstream instead.

## Verify

```
./scripts/verify.sh
```

It is the one check command. CI runs the same script in the `gate` workflow. Run it before every push.

## Gate

The `gate` check has three parts. `verify` runs `./scripts/verify.sh`. `guard` fails any PR that touches a path in `.github/guard-paths` with "sensitive paths touched, needs Jhonny". It has no override: a red guard blocks auto-merge, and Jhonny reviews the PR and merges it with admin bypass. Don't try to make guard pass. `approval` passes a PR authored by `jesuisjony`, which includes agent PRs opened under that account. Any other PR needs an approval from `jesuisjony` on its latest commit.

## Tier A

Jhonny decides these: CI and workflow files, deploys and infrastructure, secrets, auth, billing and permissions, data migrations, a broken public contract, removed user-visible behavior, and the files in `.github/guard-paths`. Label the issue or PR `tier-a`, say what you need decided, and stop work on that item. Everything else is Tier B: decide it and record the decision in the PR.

## Git

- Branch names match `^(feat|fix|hotfix|chore|docs|refactor|test|release|agent)/[a-z0-9][a-z0-9-]*$`.
- Agent commits carry an AI co-author trailer, so agent work stays distinguishable from Jhonny's own commits.
- PRs open as draft; never merge.
