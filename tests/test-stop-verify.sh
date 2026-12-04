#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
hook=$root/fleet/templates/stop-verify.sh
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
status=0

die() {
  printf '%s\n' "$1" >&2
  status=1
}

cmp -s "$hook" "$root/.claude/hooks/stop-verify.sh" || die '.claude/hooks/stop-verify.sh must match fleet/templates/stop-verify.sh'

repo=$tmp/repo
git init -q "$repo"
git -C "$repo" config user.email t@example.com
git -C "$repo" config user.name t
printf 'a\n' >"$repo/file"
git -C "$repo" add file
git -C "$repo" commit -qm init
runs=$tmp/runs

run_hook() {
  printf '{"stop_hook_active": %s}' "$1" | CLAUDE_PROJECT_DIR=$repo bash "$hook" 2>"$tmp/err"
}

expect() {
  local want=$1 name=$2 active=$3 got=0
  run_hook "$active" || got=$?
  [[ $got == "$want" ]] || die "$name: want exit $want, got $got"
}

expect 0 'no verify.sh' false

mkdir -p "$repo/scripts"
printf '#!/usr/bin/env bash\necho run >>"%s"\necho verify-output\nexit 1\n' "$runs" >"$repo/scripts/verify.sh"
expect 2 'failing verify blocks' false
grep -q verify-output "$tmp/err" || die 'verify output must go to stderr'
expect 0 'failing verify lets go once the hook already blocked' true

printf '#!/usr/bin/env bash\necho run >>"%s"\n' "$runs" >"$repo/scripts/verify.sh"
: >"$runs"
expect 0 'passing verify' false
expect 0 'unchanged tree' false
[[ $(wc -l <"$runs") -eq 1 ]] || die 'an unchanged tree must not run verify again'

printf 'b\n' >"$repo/file"
expect 0 'tracked edit' false
printf 'x\n' >"$repo/new"
expect 0 'untracked file' false
printf 'y\n' >"$repo/new"
expect 0 'untracked edit' false
[[ $(wc -l <"$runs") -eq 4 ]] || die 'every change must run verify again'

exit "$status"
