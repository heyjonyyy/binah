# AGENTS.md

## Purpose

binah is the shared kit for Jhonny's repo fleet (davar, pana, whale, shaul, ichiro, binah, coins). It holds the rules (`rules.md`, `merge-playbook.md`), the policy files and scripts that enforce them, and the parts every fleet repo reuses.

- `.github/workflows/gate.yml` is the reusable PR gate (verify, guard, approval). `automerge.yml` turns on squash auto-merge when a PR is marked ready.
- `.github/gate/` holds the guard and approval scripts the gate runs.
- `fleet/labels.json` is the shared label set. `fleet/templates/` holds the files a fleet repo copies: the gate and automerge callers, `AGENTS.md` and `CLAUDE.md`.
- `scripts/` and `policy/` are the policy kit. `tests/test-*.sh` cover them.

## Do not touch

- Any path listed in `.github/guard-paths`. The `gate` check fails on them with "sensitive paths touched, needs Jhonny".
- Installed plugin or skill caches. Fix a broken skill upstream instead.

## Verify

```
./scripts/verify.sh
```

It runs `bash tests/run.sh`. CI runs the same script through binah's own gate (`.github/workflows/ci.yml`). Run it before every push.

## Gate

The `gate` check has three parts. `verify` runs `./scripts/verify.sh`. `guard` fails any PR that touches a path in `.github/guard-paths` with "sensitive paths touched, needs Jhonny". It has no override: a red guard blocks auto-merge, and Jhonny reviews the PR and merges it with admin bypass. Don't try to make guard pass. `approval` passes a PR authored by `jesuisjony`, which includes agent PRs opened under that account. Any other PR needs an approval from `jesuisjony` on its latest commit.

## Tier A

Jhonny decides these: CI and workflow files, the gate scripts, rule changes (`rules.md`, `merge-playbook.md`, each with a changelog line), secrets, auth, billing and permissions, and the files in `.github/guard-paths`. A change to `fleet/` or `.github/workflows/` reaches every fleet repo on its next run. Label the issue or PR `tier-a`, say what you need decided, and stop work on that item. Everything else is Tier B: decide it and record the decision in the PR.

## Git

- Branch names match `policy/branch-name.regex`: `^(feat|fix|hotfix|chore|docs|refactor|test|release|agent)/[a-z0-9][a-z0-9-]*$`.
- Commits are authored as `policy/author`.
- Agent commits carry an AI co-author trailer, so agent work stays distinguishable from Jhonny's own commits.
- PRs open as draft; never merge.
