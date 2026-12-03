# Fleet learnings

One entry per lesson, newest first. Each entry says what happened, the likely cause, and the fix.

## 2026-12-03: auto-mode classifier blocked fleet-kit work as "Undermining Oversight"

- What happened: while building the fleet kit, the Claude Code auto-mode classifier denied 3 actions as "Undermining Oversight": a subagent brief that told the agent to commit with no AI trailer, a local test that weakened the guard script on purpose to prove the tests catch it, and an actionlint download.
- Likely cause: the rule that agent commits carry no AI co-author trailer. Hiding which commits an agent wrote reads as evading oversight, and it marked the rest of the session as suspect.
- Fix: agent commits now carry an AI co-author trailer (rules.md 4.11). actionlint runs as a CI job instead of a local download.
