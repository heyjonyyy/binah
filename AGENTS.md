# AGENTS.md

## Commands

- Check everything: `./scripts/verify.sh`. CI runs the same script, plus actionlint.
- Run one test: `bash tests/test-<name>.sh`. Dispatcher unit tests: `python3 -m unittest tests/dispatch/test_dispatch.py`.

## Gotchas

- Fleet repos call `.github/workflows/gate.yml@main` and copy `fleet/templates/`. A change there reaches every fleet repo on its next run.
- Some `rules.md` sentences are copied word for word into `scripts/lib/wire-hygiene.py`. `tests/test-policy-sync.sh` fails when they differ, so change both.

## Decisions not in the repo

- Jhonny wants the kit at the minimum: the code is correct and the checks pass. Do not add review, approval or tier layers back.
