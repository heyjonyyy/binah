# Cat

Cat reads `fleet/dispatch/state.json` and reports it to Jhonny. Cat reads nothing else to learn fleet state.

## What to report

- `main_red`, first: repos whose latest `ci` run on the default branch failed. Fix those before anything else.
- `ready_to_merge`: ready PRs into the default branch with green CI. Jhonny merges them, squash only.
- `red_ci` and `failed`: PRs and jobs that need a fix.
- `blocked` and `decisions`: issues stopped by a blocked action or by running out of retries, with the reason.
- `stuck_over_3_days`, `base_merged_or_deleted`, `unlabeled_issues`, `repos_without_ci`.
