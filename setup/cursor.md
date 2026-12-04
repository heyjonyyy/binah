# Cursor cloud environments (agents, Bugbot)

- Last verified: 2026-10-20 for the environment install and start commands. Dashboard steps last checked 2026-10-13. Cloud agents add a Cursor co-author trailer. It stays, because agent commits carry an AI co-author trailer (rules.md).
- Docs to watch: https://cursor.com/docs/cloud-agent and https://cursor.com/docs/cloud-agent/settings

## What it's for
Cloud agents write code and open PRs in an **environment**: the repo, an install/setup script (e.g. `.cursor/environment.json`), the secrets injected into it, and a snapshot of the prepared machine reused by later runs. Bugbot reviews on `bugbot run`.

## Prerequisites
Cursor GitHub integration on the repo; Bugbot set to "Run only when mentioned".

## Which environment
| Need | Use |
|---|---|
| One-off read or tiny edit | default VM |
| Any repo agents work in regularly (deps) | saved environment with setup script + snapshot |
| iOS simulators, Xcode, macOS-only tools | self-hosted Mac pool (*unverified* availability on Pro+; see docs) |

## Template setup script
The environment's install command is the repository's own dependency install. There is no preflight, signing key or git hook to set up: agent instructions come from the repo's AGENTS.md, and enforcement is CI.

## What the bot can automate
| Task | Connector |
|---|---|
| Launch agents with a brief | Cursor CloudAgent |
| Add setup script and hooks to the repo | Cursor CloudAgent (PR) |
| Post `bugbot run` | GitHub Action (`bugbot-trigger.yml`) |
| Dashboard, secrets, editor settings | none, manual |

## Manual steps for Jhonny
1. https://cursor.com/dashboard/cloud-agents#my-defaults → branch prefix: one valid prefix (e.g. `feat/`); agents rename by type per brief. "Post artifacts to GitHub": **Link only** (label *unverified*).
2. Create or save the environment for the repo from a cloud-agent run, per the docs (*unverified* UI path).
3. Each Mac: Cursor Settings → Git & Pull Requests → Commit Attribution and PR Attribution off; `~/.cursor/cli-config.json` → `{"attribution":{"attributeCommitsToAgent":false,"attributePRsToAgent":false}}`.

## Secrets and tokens
None for the agent environment itself.

## Security baseline
Network allowlist; hooks deny secret reads; no production credentials in the environment.

## How to verify it works
Preflight run: the setup script exits 0, the Cursor co-author trailer is present, and the branch is renamed to a valid prefix.

## Recurring checks
| Check | Cadence |
|---|---|
| Agent commits carry an AI co-author trailer | weekly |
| Snapshot still builds (deps changed) | monthly |
