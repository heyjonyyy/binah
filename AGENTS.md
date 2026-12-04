# AGENTS.md

## Purpose

binah is the shared kit for Jhonny's repo fleet (davar, pana, whale, shaul, ichiro, binah, coins). It holds the rules (`rules.md`, `merge-playbook.md`), the policy files and scripts that enforce them, and the parts every fleet repo reuses.

- `.github/workflows/gate.yml` is the reusable CI workflow. Its one job, `verify`, runs the caller's `./scripts/verify.sh`.
- `fleet/labels.json` is the shared label set. `fleet/templates/` holds the files a fleet repo copies: `ci.yml`, `AGENTS.md` and `CLAUDE.md`.
- `fleet/dispatch/` is the issue dispatcher Jhonny runs by hand.
- `fleet/REPOS.md`, `fleet/CAT.md` and `fleet/BOTS.md` are what the bots read: which repo gets which work, how Cat writes issues and the daily digest, and what other bots may do.
- `scripts/` and `policy/` are the policy kit. `tests/test-*.sh` cover them.

## Do not touch

- Secrets and credentials.
- Installed plugin or skill caches. Fix a broken skill upstream instead.

## Verify

```
./scripts/verify.sh
```

It runs `bash tests/run.sh`. CI runs the same script, plus actionlint, in `.github/workflows/ci.yml`.

Work is not done until `./scripts/verify.sh` passes locally and CI is green. If `main` is red, fix it first. A change to `fleet/` or `.github/workflows/gate.yml` reaches every fleet repo on its next run.

## Git

- Branch names match `policy/branch-name.regex`: `^(feat|fix|hotfix|chore|docs|refactor|test|release|agent)/[a-z0-9][a-z0-9-]*$`.
- Commits are authored as `policy/author`.
- Agent commits carry an AI co-author trailer, so agent work stays distinguishable from Jhonny's own commits.
- Squash merge only.
- Rule changes (`rules.md`, `merge-playbook.md`) get a changelog line.
