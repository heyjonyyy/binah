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

[[ $(ls "$root/fleet/templates" | LC_ALL=C sort | tr '\n' ' ') == 'AGENTS.md CLAUDE.md ci.yml ' ]] || die 'fleet/templates holds only AGENTS.md, CLAUDE.md and ci.yml'

grep -q 'uses: jesuisjony/binah/.github/workflows/gate.yml@main' "$root/fleet/templates/ci.yml" || die 'fleet/templates/ci.yml must call gate.yml@main'

jobs=$(python3 - "$root/.github/workflows/gate.yml" <<'PY'
import re, sys
text = open(sys.argv[1]).read().split("\njobs:\n", 1)[1]
print(" ".join(re.findall(r"^  ([A-Za-z0-9_-]+):$", text, re.M)))
PY
)
[[ $jobs == verify ]] || die "gate.yml must have exactly one job, verify; found: $jobs"

for heading in Purpose 'Do not touch' Verify; do
  grep -qx "## $heading" "$root/fleet/templates/AGENTS.md" || die "fleet/templates/AGENTS.md is missing ## $heading"
done
grep -q 'not done until `./scripts/verify.sh` passes locally and CI is green' "$root/fleet/templates/AGENTS.md" ||
  die 'fleet/templates/AGENTS.md must say work is not done until verify.sh passes locally and CI is green'

if grep -rn 'pull_request_target' "$root/.github" "$root/fleet" >/dev/null; then
  die 'pull_request_target is not allowed in .github or fleet'
fi

for heading in Why What 'Acceptance criteria' Verify Priority 'Blocked by'; do
  grep -qx "## $heading" "$root/.github/ISSUE_TEMPLATE/work.md" || die "work.md is missing ## $heading"
done
for label in p1 p2 p3; do
  grep -qx -- "- \[ \] $label" "$root/.github/ISSUE_TEMPLATE/work.md" || die "work.md is missing the $label option"
done

exit "$status"
