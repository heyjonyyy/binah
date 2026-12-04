# Fleet templates

A fleet repo copies these files:

| Template | Copy to | What it does |
|---|---|---|
| `ci.yml` | `.github/workflows/ci.yml` | Runs `./scripts/verify.sh` on every PR and on pushes to `main`, through binah's `gate.yml` |
| `AGENTS.md` | `AGENTS.md` | Commands, gotchas and decisions not in the repo. Fill it only with facts you were given. |
| `CLAUDE.md` | `CLAUDE.md` | `@AGENTS.md`, so Claude Code reads the same file |
| `claude-settings.json` | `.claude/settings.json` | A Stop hook that runs `./scripts/verify.sh` and blocks Claude from finishing while it fails, and deny rules for `.env*` and `secrets/` |

The Stop hook only covers Claude Code sessions. CI remains the cross-agent check: Cursor, Codex, other agents and people all go through the same `verify` job, and a PR merges only once it is green.
