#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME=$tmp/home
export GIT_CONFIG_NOSYSTEM=1
mkdir -p "$HOME"
status=0

die() {
  printf '%s\n' "$1" >&2
  status=1
}

no_trailer='trailer-free|no-trailer|no (ai|cursor)( co-author)? trailer|without (an? )?(ai|cursor)( co-author)? trailer|forbidden[- ]trailers|(strip|drop|remove)s? (an? |the )?(ai|cursor)( co-author)? trailer'

scan() {
  local base=$1 file
  shift
  for file in "$@"; do
    [[ -f $base/$file ]] || continue
    awk -v f="$file" '/^## Changelog/ { exit } { print f ":" FNR ": " $0 }' "$base/$file" | grep -i -E "$no_trailer" || true
  done
}

mkdir -p "$tmp/fixture/setup"
for rule in \
  'Agent commits are Verified and trailer-free.' \
  'Commits carry no AI co-author trailer.' \
  'Commits are authored with no Cursor co-author trailer.' \
  'The hook strips the Cursor trailer.' \
  'It reads policy/forbidden-trailers.'
do
  printf '%s\n' "$rule" >"$tmp/fixture/setup/rule.md"
  [[ -n $(scan "$tmp/fixture" setup/rule.md) ]] || die "the scan missed: $rule"
done
printf '# rules\n\n## Changelog\n- 4.0: commits were trailer-free\n' >"$tmp/fixture/rules.md"
[[ -z $(scan "$tmp/fixture" rules.md) ]] || die 'the scan should skip changelog lines'

docs=()
while IFS= read -r file; do
  docs+=("$file")
done < <(cd "$root" && git ls-files -- rules.md merge-playbook.md README.md AGENTS.md 'setup/*' 'skills/*' '.agents/skills/*' 'bots/*' 'fleet/templates/*' '.githooks/*' 'policy/*')
hits=$(scan "$root" "${docs[@]}")
[[ -z $hits ]] || die "a no-AI-trailer rule is back:
$hits"

[[ ! -e $root/policy/forbidden-trailers ]] || die 'policy/forbidden-trailers is back'

repo=$tmp/repo
git init -q "$repo"
bash "$root/scripts/binah-install" "$repo" >/dev/null
git -C "$repo" config core.hooksPath .githooks
echo a >"$repo/a"
git -C "$repo" add a
git -C "$repo" -c user.name=t -c user.email=t@example.com commit -q -F - <<'MSG'
add a

Co-authored-by: Cursor <cursoragent@cursor.com>
Co-Authored-By: Claude <noreply@anthropic.com>
MSG
body=$(git -C "$repo" log -1 --format=%B)
for trailer in 'Co-authored-by: Cursor <cursoragent@cursor.com>' 'Co-Authored-By: Claude <noreply@anthropic.com>'; do
  grep -qxF "$trailer" <<<"$body" || die "the installed hooks dropped: $trailer"
done

old=$tmp/old
git init -q "$old"
mkdir -p "$old/.githooks" "$old/policy"
printf '#!/usr/bin/env bash\nstrip_forbidden_trailers "$1" policy/forbidden-trailers\n' >"$old/.githooks/commit-msg"
printf '^[Cc]o-authored-by:.*[Cc]ursor\n' >"$old/policy/forbidden-trailers"
bash "$root/scripts/binah-install" "$old" >/dev/null
[[ ! -e $old/.githooks/commit-msg ]] || die 'binah-install left the old trailer-strip hook'
[[ ! -e $old/policy/forbidden-trailers ]] || die 'binah-install left policy/forbidden-trailers'

own=$tmp/own
git init -q "$own"
mkdir -p "$own/.githooks"
printf '#!/usr/bin/env bash\nexit 0\n' >"$own/.githooks/commit-msg"
bash "$root/scripts/binah-install" "$own" >/dev/null
[[ -f $own/.githooks/commit-msg ]] || die "binah-install deleted a repo's own commit-msg hook"

exit "$status"
