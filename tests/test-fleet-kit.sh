#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
status=0

die() {
  printf '%s\n' "$1" >&2
  status=1
}

jq -e '
  (map(.name) | sort) == (["blocked","p1","p2","p3","pstack-upstream","ready"])
  and all(.[]; (.color | test("^[0-9a-f]{6}$")) and (.description | length > 0))
' "$root/fleet/labels.json" >/dev/null || die 'fleet/labels.json needs the 6 shared labels with hex colors and descriptions'

[[ $(cat "$root/fleet/templates/CLAUDE.md") == '@AGENTS.md' ]] || die 'fleet/templates/CLAUDE.md must be the single line @AGENTS.md'

[[ $(ls "$root/fleet/templates" | LC_ALL=C sort | tr '\n' ' ') == 'AGENTS.md CLAUDE.md README.md ci.yml claude-settings.json claude.yml stop-verify.sh ' ]] ||
  die 'fleet/templates holds only AGENTS.md, CLAUDE.md, README.md, ci.yml, claude-settings.json, claude.yml and stop-verify.sh'

grep -q 'uses: jesuisjony/binah/.github/workflows/gate.yml@main' "$root/fleet/templates/ci.yml" || die 'fleet/templates/ci.yml must call gate.yml@main'

jobs=$(python3 - "$root/.github/workflows/gate.yml" <<'PY'
import re, sys
text = open(sys.argv[1]).read().split("\njobs:\n", 1)[1]
print(" ".join(re.findall(r"^  ([A-Za-z0-9_-]+):$", text, re.M)))
PY
)
[[ $jobs == verify ]] || die "gate.yml must have exactly one job, verify; found: $jobs"

for agents in "$root/AGENTS.md" "$root/fleet/templates/AGENTS.md"; do
  name=${agents#"$root"/}
  [[ $(grep '^## ' "$agents") == $'## Commands\n## Gotchas\n## Decisions not in the repo' ]] ||
    die "$name must have exactly the sections Commands, Gotchas, Decisions not in the repo"
  (( $(wc -l <"$agents") <= 25 )) || die "$name is over 25 lines"
  grep -q './scripts/verify.sh' "$agents" || die "$name must name ./scripts/verify.sh under Commands"
  grep -q 'Open PRs ready, not as drafts' "$agents" || die "$name must keep the ready-PR decision"
  grep -q 'Never weaken, skip or delete a test to make CI pass' "$agents" || die "$name must keep the never-weaken-a-test decision"
  if grep -nE '\b(MUST|NEVER|ALWAYS|IMPORTANT|CRITICAL)\b|\*\*' "$agents" >&2; then
    die "$name uses emphasis words or bold"
  fi
done

for settings in "$root/.claude/settings.json" "$root/fleet/templates/claude-settings.json"; do
  jq -e '
    (.permissions.deny | index("Read(./.env*)") and index("Read(./secrets/**)"))
    and .extraKnownMarketplaces["pstack-claude"].source == {source: "github", repo: "michael-denyer/pstack-claude"}
    and .enabledPlugins["pstack@pstack-claude"] == true
    and ([.hooks.Stop[].hooks[] | select(.type == "command")] | any(.command == "bash \"$CLAUDE_PROJECT_DIR/.claude/hooks/stop-verify.sh\""))
  ' "$settings" >/dev/null || die "${settings#"$root"/} needs the stop-verify.sh Stop hook, the .env and secrets deny rules, and pstack enabled from its marketplace"
done

if grep -rn 'pull_request_target' "$root/.github" "$root/fleet" >/dev/null; then
  die 'pull_request_target is not allowed in .github or fleet'
fi

for heading in Why What 'Acceptance criteria' Verify Priority 'Blocked by'; do
  grep -qx "## $heading" "$root/.github/ISSUE_TEMPLATE/work.md" || die "work.md is missing ## $heading"
done
for label in p1 p2 p3; do
  grep -qx -- "- \[ \] $label" "$root/.github/ISSUE_TEMPLATE/work.md" || die "work.md is missing the $label option"
done

grep -qx '          plugin_marketplaces: https://github.com/michael-denyer/pstack-claude.git' "$root/fleet/templates/claude.yml" &&
  grep -qx '          plugins: pstack@pstack-claude' "$root/fleet/templates/claude.yml" ||
  die 'fleet/templates/claude.yml must install pstack through plugin_marketplaces and plugins'

exit "$status"
