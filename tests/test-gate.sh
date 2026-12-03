#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
guard=$root/.github/gate/guard.sh
approval=$root/.github/gate/approval.sh
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
status=0

die() {
  printf '%s\n' "$1" >&2
  status=1
}

printf '.github/**\nAGENTS.md\n\nscripts/verify.sh\n' >"$tmp/base"
: >"$tmp/empty"

guard_case() {
  local want=$1 name=$2 patterns=$3
  shift 3
  printf '%s\n' "$@" >"$tmp/changed"
  if bash "$guard" "$tmp/changed" $patterns >/dev/null 2>"$tmp/err"; then
    [[ $want == pass ]] || die "guard should fail: $name"
  else
    [[ $want == fail ]] || { die "guard should pass: $name"; cat "$tmp/err" >&2; }
  fi
}

guard_case fail 'nested .github path' "$tmp/base" src/a.ts .github/workflows/ci.yml
guard_case fail 'root AGENTS.md' "$tmp/base" AGENTS.md
guard_case pass 'nested AGENTS.md is not the root one' "$tmp/base" docs/AGENTS.md src/a.ts
guard_case fail 'path renamed away still counts' "$tmp/base" scripts/check.sh scripts/verify.sh
guard_case pass 'no guarded path' "$tmp/base" README.md src/a.ts
guard_case fail 'base patterns hold when head drops them' "$tmp/base $tmp/empty" .github/guard-paths
printf 'rules.md\n' >"$tmp/head"
guard_case fail 'head patterns add to base' "$tmp/base $tmp/head" rules.md
guard_case fail 'no patterns fails closed' "$tmp/empty $tmp/empty" README.md

printf '.github/x\n' >"$tmp/changed"
bash "$guard" "$tmp/changed" "$tmp/base" 2>"$tmp/err" || true
grep -qx 'sensitive paths touched, needs Jhonny' "$tmp/err" || die 'guard message should be "sensitive paths touched, needs Jhonny"'

review() {
  printf '{"user":{"login":"%s"},"state":"%s","commit_id":"%s"}' "$1" "$2" "$3"
}

approval_case() {
  local want=$1 name=$2 author=$3
  shift 3
  local IFS=,
  printf '[%s]\n' "$*" >"$tmp/reviews.json"
  if bash "$approval" "$author" jesuisjony head1 "$tmp/reviews.json" >/dev/null 2>"$tmp/err"; then
    [[ $want == pass ]] || die "approval should fail: $name"
  else
    [[ $want == fail ]] || { die "approval should pass: $name"; cat "$tmp/err" >&2; }
  fi
}

approval_case pass 'author is the approver' jesuisjony
approval_case fail 'no reviews' bot
approval_case pass 'approved on the head' bot "$(review jesuisjony APPROVED head1)"
approval_case fail 'approved an older commit' bot "$(review jesuisjony APPROVED old0)"
approval_case fail 'changes requested after approval' bot "$(review jesuisjony APPROVED head1)" "$(review jesuisjony CHANGES_REQUESTED head1)"
approval_case fail 'approval dismissed' bot "$(review jesuisjony APPROVED head1)" "$(review jesuisjony DISMISSED head1)"
approval_case pass 'a comment after approval keeps it' bot "$(review jesuisjony APPROVED head1)" "$(review jesuisjony COMMENTED head1)"
approval_case pass 're-approved after changes requested' bot "$(review jesuisjony CHANGES_REQUESTED old0)" "$(review jesuisjony APPROVED head1)"
approval_case fail 'someone else approved' bot "$(review other APPROVED head1)"

jq -e '
  (map(.name) | sort) == (["blocked","p1","p2","p3","pstack-upstream","ready","tier-a","tier-b"])
  and all(.[]; (.color | test("^[0-9a-f]{6}$")) and (.description | length > 0))
' "$root/fleet/labels.json" >/dev/null || die 'fleet/labels.json needs the 8 shared labels with hex colors and descriptions'

[[ $(cat "$root/fleet/templates/CLAUDE.md") == '@AGENTS.md' ]] || die 'fleet/templates/CLAUDE.md must be the single line @AGENTS.md'

if grep -rn 'pull_request_target' "$root/.github" "$root/fleet" >/dev/null; then
  die 'pull_request_target is not allowed in .github or fleet'
fi

for heading in Why What 'Acceptance criteria' Verify Priority Tier 'Blocked by'; do
  grep -qx "## $heading" "$root/.github/ISSUE_TEMPLATE/work.md" || die "work.md is missing ## $heading"
done
for label in p1 p2 p3 tier-a tier-b; do
  grep -qx -- "- \[ \] $label" "$root/.github/ISSUE_TEMPLATE/work.md" || die "work.md is missing the $label option"
done

python3 - "$root/.github/workflows/gate.yml" >"$tmp/decide.sh" <<'PY'
import sys
lines = open(sys.argv[1]).read().split("\n")
start = next(i for i, l in enumerate(lines) if l.strip() == "- name: Require the jobs this event needs")
run = next(i for i in range(start, len(lines)) if lines[i].strip() == "run: |")
indent = len(lines[run + 1]) - len(lines[run + 1].lstrip())
body = []
for l in lines[run + 1:]:
    if l.strip() and len(l) - len(l.lstrip()) < indent:
        break
    body.append(l[indent:])
print("\n".join(body))
PY

decide() {
  local want=$1 event=$2 verify=$3 guard=$4 approval=$5
  if EVENT=$event VERIFY=$verify GUARD=$guard APPROVAL=$approval bash -e "$tmp/decide.sh" >/dev/null; then
    [[ $want == pass ]] || die "gate should fail: $event verify=$verify guard=$guard approval=$approval"
  else
    [[ $want == fail ]] || die "gate should pass: $event verify=$verify guard=$guard approval=$approval"
  fi
}

decide pass push success skipped skipped
decide fail push failure skipped skipped
decide fail push cancelled skipped skipped
decide pass pull_request success success success
decide fail pull_request success skipped success
decide fail pull_request success failure success
decide fail pull_request_review success success failure
decide fail pull_request_review failure success success

for job in guard approval; do
  grep -A1 -x "  $job:" "$root/.github/workflows/gate.yml" | grep -qxF "    if: github.event_name != 'push'" || die "the $job job must skip push events"
done
for caller in "$root/.github/workflows/ci.yml" "$root/fleet/templates/gate-caller.yml"; do
  grep -A2 -x '  push:' "$caller" | grep -qxF '    branches: [main]' || die "$caller must run the gate on pushes to main"
done

python3 - "$root/.github/workflows/gate.yml" <<'PY' || status=1
import re, sys
text = open(sys.argv[1]).read()
jobs = text.split("\njobs:\n", 1)[1]
blocks = dict(re.findall(r"^  ([a-z-]+):\n((?:    .*\n|\n)*)", jobs, re.M))
missing = {"verify", "guard", "approval", "gate"} - blocks.keys()
if missing:
    sys.exit(f"gate.yml is missing jobs: {sorted(missing)}")
gate = blocks["gate"]
if "needs: [verify, guard, approval]" not in gate:
    sys.exit("the gate job must need verify, guard and approval")
if "if: always()" not in gate:
    sys.exit("the gate job must run with if: always() so a skipped job fails it")
if "workflow_call" not in text.split("\njobs:\n", 1)[0]:
    sys.exit("gate.yml must be a workflow_call workflow")
PY

exit "$status"
