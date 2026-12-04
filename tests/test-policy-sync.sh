#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
regex=$(tr -d '\n' < "$root/policy/branch-name.regex")

if ! grep -F -q -- "$regex" "$root/rules.md"; then
  printf 'rules.md does not quote policy/branch-name.regex\n' >&2
  exit 1
fi
version=$(sed -n '1s/.*(v\([0-9.]*\),.*/\1/p' "$root/rules.md")
if [[ -z $version ]]; then
  printf 'rules.md header has no version\n' >&2
  exit 1
fi
if ! grep -F -q "Version: ${version} (matches rules.md)." "$root/merge-playbook.md"; then
  printf 'merge-playbook.md version does not match rules.md\n' >&2
  exit 1
fi
if grep -F -q 'pull request body (planned)' "$root/rules.md"; then
  printf 'pull request body is still planned\n' >&2
  exit 1
fi
if grep -F -q 'planned until built' "$root/rules.md"; then
  printf 'one-pr gate is still planned\n' >&2
  exit 1
fi
if grep -F -q '(planned) until Refa' "$root/rules.md"; then
  printf 'body check is still planned\n' >&2
  exit 1
fi
if ! grep -F -q 'scripts/check-one-pr.sh' "$root/rules.md"; then
  printf 'rules.md does not name check-one-pr.sh\n' >&2
  exit 1
fi
if ! grep -F -q 'scripts/check-secrets.sh' "$root/rules.md"; then
  printf 'rules.md does not name check-secrets.sh\n' >&2
  exit 1
fi
if ! grep -F -q 'fetch-depth: 0' "$root/rules.md"; then
  printf 'rules.md does not keep history scanning off\n' >&2
  exit 1
fi
printf 'policy sync ok\n'
