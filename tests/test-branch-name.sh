#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
check=$root/scripts/check-branch-name.sh

pass() {
  if "$check" "$1" >/dev/null; then
    return 0
  fi
  printf 'expected allow: %s\n' "$1" >&2
  return 1
}

fail() {
  if "$check" "$1" >/dev/null 2>&1; then
    printf 'expected reject: %s\n' "$1" >&2
    return 1
  fi
}

pass feat/widget
pass fix/a
pass hotfix/prod-outage
pass chore/deps
pass docs/rules
pass refactor/run-01
pass test/pins
pass release/1-4-0
pass feat/definitions-ae37
pass agent/42-fleet-docs

fail cursor/widget
fail cursor/widget-fa93
fail agent/
fail agent/42/docs
fail claude/42-docs
fail feat/android-1.0.1-r8
fail feat/foo.bar
fail staging
fail feat/Widget
fail feat/-leading-dash
fail feat/foo/bar
fail Feat/widget
fail ''

tmp=$(mktemp -d)
# The regex is the one next to the script, not the git toplevel of the cwd.
base=$tmp/base
mkdir -p "$base/scripts/lib" "$base/policy" "$tmp/head"
cp "$root/scripts/check-branch-name.sh" "$base/scripts/"
cp "$root/scripts/lib/common.sh" "$base/scripts/lib/"
cp "$root/policy/branch-name.regex" "$base/policy/"
printf '.*\n' >"$tmp/head/policy-would-allow-anything"
git init -q "$tmp/head"
mkdir -p "$tmp/head/policy"
printf '.*\n' >"$tmp/head/policy/branch-name.regex"
if (cd "$tmp/head" && bash "$base/scripts/check-branch-name.sh" cursor/bad) >/dev/null 2>"$tmp/err"; then
  printf 'branch check used the head regex instead of the script tree\n' >&2
  exit 1
fi

rm -rf "$tmp"
printf 'branch-name ok\n'
