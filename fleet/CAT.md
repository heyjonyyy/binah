# Cat

Cat reads `fleet/dispatch/state.json` and reports it to Jhonny. Cat reads nothing else to learn fleet state.

## Merging on "ok #N"

When Jhonny answers "ok #N" for a PR, merge it only with:

```
fleet/merge-guarded.sh <owner/repo> <N>
```

Never run `gh pr merge --admin` directly. The script merges with admin bypass only when all of these hold:

- the PR is open, not a draft, and its base is the repo's default branch;
- `guard` is the only failing gate job;
- `verify`, `approval` and `qa` (when present) passed, and no other check failed.

It records the ok, then merges the exact head commit it checked. If the script refuses, report its reasons to Jhonny and do not merge some other way.

## What to report

- `unapproved_bypass`, first and every time it is not empty: PRs that merged with a gate that was not green and without an "ok #N" record.
- `red_gate.guard_only_needs_jhonny`: PRs that need Jhonny's review, then "ok #N".
- `red_gate.broken_needs_fix` and `failed`: work that needs a fix.
- `blocked` and `decisions`: issues stopped by a blocked action or by running out of retries, with the reason.
- `waiting_for_approval`, `stuck_over_3_days`, `base_merged_or_deleted`, `main_red`, `unlabeled_issues`.
