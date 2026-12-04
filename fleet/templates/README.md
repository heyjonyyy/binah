# Fleet templates

A fleet repo copies these files:

| Template | Copy to | What it does |
|---|---|---|
| `ci.yml` | `.github/workflows/ci.yml` | Runs `./scripts/verify.sh` on every PR and on pushes to `main`, through binah's `gate.yml`. Set `setup` to the toolchains verify needs, space-separated: `node`, `node-pnpm`, `bun`, `python`, `rust`. Node follows `.node-version` or `.nvmrc` when present. Set `fetch-depth: 0` when verify needs git history. A repo whose tests require every action pinned by commit uses `gate.yml@<commit> # v1`, where the commit is binah's `v1` tag. |
| `claude.yml` | `.github/workflows/claude.yml` | Runs Claude Code when an issue or PR comment mentions `@claude`. Needs the `CLAUDE_CODE_OAUTH_TOKEN` secret, from `claude setup-token`. Installs pstack through the action's `plugin_marketplaces` and `plugins` inputs, so `/pstack:poteto-mode` works in the run. |
| `AGENTS.md` | `AGENTS.md` | Commands, gotchas and decisions not in the repo. Fill it only with facts you were given. |
| `CLAUDE.md` | `CLAUDE.md` | `@AGENTS.md`, so Claude Code reads the same file |
| `claude-settings.json` | `.claude/settings.json` | Runs `stop-verify.sh` as a Stop hook, denies reading `.env*` and `secrets/`, and enables pstack from its marketplace (`extraKnownMarketplaces`, `enabledPlugins`) |
| `stop-verify.sh` | `.claude/hooks/stop-verify.sh` | Runs `./scripts/verify.sh` when Claude tries to finish, with output on stderr. On failure it exits 2, so Claude keeps working. If verify still fails after one forced retry, it lets Claude stop and says so. It skips when nothing changed since the last pass, and does nothing in a repo without `scripts/verify.sh`. |

The Stop hook only covers Claude Code sessions. CI remains the cross-agent check: Cursor, Codex, other agents and people all go through the same `verify` job, and a PR merges only once it is green.

pstack loads from `.claude/settings.json` wherever Claude Code trusts the folder: an interactive session after the trust dialog, a VPS, or `claude -p` in a folder already trusted. The marketplace key must equal the `name` in the marketplace's `marketplace.json` (`pstack-claude`). Two places need more ([plugins in an organization](https://code.claude.com/docs/en/plugins/org)):

- An Anthropic-hosted cloud session ignores the marketplaces a repo declares. Add pstack to the claude.ai account, or set the same two keys in the organization's managed settings.
- `claude -p` in a fresh container installs plugins in the background. Set `CLAUDE_CODE_SYNC_PLUGIN_INSTALL=1` so the first turn has pstack.
