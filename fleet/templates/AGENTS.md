# AGENTS.md

## Purpose

<One or two sentences: what this repo is and who uses it.>

## Do not touch

- Production data, credentials and secrets.
- Installed plugin or skill caches. Fix a broken skill upstream instead.

## Verify

```
./scripts/verify.sh
```

It is the one check command. CI runs the same script in the `ci` workflow.

Work is not done until `./scripts/verify.sh` passes locally and CI is green. If `main` is red, fix it first.

## Git

- Branch names match `^(feat|fix|hotfix|chore|docs|refactor|test|release|agent)/[a-z0-9][a-z0-9-]*$`.
- Agent commits carry an AI co-author trailer, so agent work stays distinguishable from Jhonny's own commits.
- Squash merge only.
