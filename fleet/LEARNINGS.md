# Fleet learnings

One entry per lesson, newest first. Each entry says what happened, the likely cause, and the fix.

## 2026-12-03: scheduled/unattended dispatch parked; run manually for now

- What happened: the next step was running the dispatcher in GitHub Actions on a schedule, with `CLAUDE_CODE_OAUTH_TOKEN` and a push-capable `DISPATCH_TOKEN` as binah secrets. The auto-mode classifier denied writing `dispatch.yml` and `drift.yml` as "Undermining Oversight". Jhonny stopped the work.
- Likely cause: a scheduled workflow that starts an autonomous agent with stored credentials removes the person from each run.
- Fix: scheduled/unattended dispatch parked; run manually for now (`python3 fleet/dispatch/dispatch.py run`). The hosted-run work (status issue, usage-limit stop, run budget, draft resume, drift check, `@v1` templates) is parked on branch `feat/dispatch-actions` with no PR.

## 2026-12-03: stacked PR #21 merged into an already merged branch

- What happened: #20 (head `feat/fleet-kit`) merged into `main`. 18 seconds later #21, stacked on #20, merged into `feat/fleet-kit`. Its changes never reached `main`. The step 0 preflight of the next task caught it, and #22 replayed #21 onto `main`.
- Cause: automatic head-branch deletion was off, so `feat/fleet-kit` survived the merge and #21 kept it as its base. A probe on a throwaway repo showed that with auto-delete on, GitHub retargets the child to `main`. With `git push --delete`, GitHub closes the child.
- Fix: auto-delete is on (rules.md 4.13). In the next PR, `fleet/merge-guarded.sh` refuses a PR whose base is not the default branch, and `state.json` flags an open PR whose base branch is merged or deleted.

## 2026-12-03: auto-mode classifier blocked fleet-kit work as "Undermining Oversight"

- What happened: while building the fleet kit, the Claude Code auto-mode classifier denied 3 actions as "Undermining Oversight": a subagent brief that told the agent to commit with no AI trailer, a local test that weakened the guard script on purpose to prove the tests catch it, and an actionlint download.
- Likely cause: the rule that agent commits carry no AI co-author trailer. Hiding which commits an agent wrote reads as evading oversight, and it marked the rest of the session as suspect.
- Fix: agent commits now carry an AI co-author trailer (rules.md 4.11). actionlint runs as a CI job instead of a local download.
