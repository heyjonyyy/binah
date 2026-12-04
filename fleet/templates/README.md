# Fleet templates

A fleet repo copies these files:

| Template | Copy to | What it does |
|---|---|---|
| `ci.yml` | `.github/workflows/ci.yml` | Runs `./scripts/verify.sh` on every PR and on pushes to `main`, through binah's `gate.yml`. Set `setup` to the toolchains verify needs, space-separated: `node`, `node-pnpm`, `bun`, `python`, `rust`. Node follows `.node-version` or `.nvmrc` when present. Set `fetch-depth: 0` when verify needs git history. A repo whose tests require every action pinned by commit uses `gate.yml@<commit> # v1`, where the commit is binah's `v1` tag. |
| `AGENTS.md` | `AGENTS.md` | Commands, gotchas and decisions not in the repo. Fill it only with facts you were given. |
| `CLAUDE.md` | `CLAUDE.md` | `@AGENTS.md`, so Claude Code reads the same file |
| `claude-settings.json` | `.claude/settings.json` | Runs `stop-verify.sh` as a Stop hook, denies reading `.env*` and `secrets/`, and enables pstack from its marketplace (`extraKnownMarketplaces`, `enabledPlugins`) |
| `stop-verify.sh` | `.claude/hooks/stop-verify.sh` | Runs `./scripts/verify.sh` when Claude tries to finish, with output on stderr. On failure it exits 2, so Claude keeps working. If verify still fails after one forced retry, it lets Claude stop and says so. It skips when nothing changed since the last pass, and does nothing in a repo without `scripts/verify.sh`. |

The Stop hook only covers Claude Code sessions. CI remains the cross-agent check: Cursor, Codex, other agents and people all go through the same `verify` job, and a PR merges only once it is green.

Claude Code runs on the bot's machine, not in GitHub Actions or an Anthropic-hosted session, so no repo needs a Claude workflow or token. pstack is installed on that machine, or loads from `.claude/settings.json` in a folder Claude Code trusts. The marketplace key must equal the `name` in the marketplace's `marketplace.json` (`pstack-claude`). `claude -p` installs a repo's plugins in the background, so set `CLAUDE_CODE_SYNC_PLUGIN_INSTALL=1` when the first turn needs pstack.
