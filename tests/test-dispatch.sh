#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
status=0

die() {
  printf '%s\n' "$1" >&2
  status=1
}

if ! python3 -m unittest discover -s "$root/tests/dispatch" -q >"$tmp/unit" 2>&1; then
  cat "$tmp/unit" >&2
  die 'dispatcher unit tests failed'
fi

mkdir -p "$tmp/bin"
cat >"$tmp/bin/gh" <<'GH'
#!/usr/bin/env bash
set -euo pipefail
case "$1 $2" in
  "repo view") printf '{"defaultBranchRef":{"name":"main"}}\n' ;;
  "pr view") cat "$FAKE_GH/pr.json" ;;
  "pr checks")
    cat "$FAKE_GH/checks.json"
    exit "$(cat "$FAKE_GH/checks.exit" 2>/dev/null || echo 0)"
    ;;
  "pr merge") printf '%s\n' "$*" >>"$FAKE_GH/merged" ;;
  *) printf 'fake gh: unexpected %s\n' "$*" >&2; exit 9 ;;
esac
GH
chmod +x "$tmp/bin/gh"

guarded() {
  local want=$1 name=$2 base=$3 checks=$4
  local dir=$tmp/$name
  mkdir -p "$dir"
  printf '{"number":5,"state":"OPEN","isDraft":false,"baseRefName":"%s","headRefOid":"abc123","url":"u"}\n' "$base" >"$dir/pr.json"
  printf '%s\n' "$checks" >"$dir/checks.json"
  echo 1 >"$dir/checks.exit"
  if BINAH_APPROVALS=$dir/approvals.jsonl FAKE_GH=$dir PATH="$tmp/bin:$PATH" bash "$root/fleet/merge-guarded.sh" o/r 5 >"$dir/out" 2>&1; then
    [[ $want == merge ]] || { die "merge-guarded should refuse: $name"; cat "$dir/out" >&2; }
    grep -qF -- 'pr merge 5 -R o/r --squash --admin --match-head-commit abc123' "$dir/merged" || die "merge-guarded merged $name without the expected command"
    grep -qF '"repo": "o/r", "pr": 5, "head_sha": "abc123"' "$dir/approvals.jsonl" || die "merge-guarded did not record the ok for $name"
  else
    [[ $want == refuse ]] || { die "merge-guarded should merge: $name"; cat "$dir/out" >&2; }
    [[ ! -e $dir/merged ]] || die "merge-guarded called gh pr merge while refusing: $name"
    [[ ! -e $dir/approvals.jsonl ]] || die "merge-guarded recorded an ok while refusing: $name"
    grep -q 'refusing to merge o/r#5' "$dir/out" || die "merge-guarded did not explain the refusal: $name"
  fi
}

job() {
  printf '{"name":"gate / %s","bucket":"%s"}' "$1" "$2"
}
gate_checks() {
  printf '[%s,%s,%s,%s%s]' "$(job verify "$1")" "$(job guard "$2")" "$(job approval "$3")" "$(job gate fail)" "${4:+,$4}"
}

guarded merge guard-only main "$(gate_checks pass fail pass)"
guarded refuse verify-red main "$(gate_checks fail fail pass)"
guarded refuse approval-red main "$(gate_checks pass fail fail)"
guarded refuse other-check-red main "$(gate_checks pass fail pass '{"name":"hygiene","bucket":"fail"}')"
guarded refuse qa-red main "$(gate_checks pass fail pass "$(job qa fail)")"
guarded refuse stacked-base feat/parent "$(gate_checks pass fail pass)"
grep -q 'verify' "$tmp/verify-red/out" || die 'the verify refusal should name the failing verify check'
grep -q 'not the default branch main' "$tmp/stacked-base/out" || die 'the stacked refusal should name the base'

exit "$status"
