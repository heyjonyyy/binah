# AGENTS.md

## Commands

- Check everything: `./scripts/verify.sh`. CI runs the same script, plus actionlint.
- Run one test: `bash tests/test-<name>.sh`. Dispatcher unit tests: `python3 -m unittest tests/dispatch/test_dispatch.py`.

## Gotchas

- Fleet repos call `.github/workflows/gate.yml@main` and copy `fleet/templates/`. A change there reaches every fleet repo on its next run.

## Decisions not in the repo

- Open PRs ready, not as drafts, and enable auto-merge (`gh pr merge --auto --squash`).
- Never weaken, skip or delete a test to make CI pass. If a test blocks you, stop and report it.
- If `main` is red, fix it first.
- Merge the base into a head branch instead of rebasing, except when restacking a child after its parent merges.
- No code comments.
- Everything committed is in English.
- Agent commits end with an AI co-author trailer.
- A review finding names file:line and a concrete failure scenario. Without a scenario, leave it out.
- Formal verification stays declined unless Jhonny asks for it.
- Jhonny wants the kit at the minimum: the code is correct and the checks pass. Do not add review, approval or tier layers back.
