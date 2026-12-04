#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  printf 'usage: merge-guarded.sh <owner/repo> <pr>\n' >&2
  exit 2
fi

repo=$1
pr=$2
here=$(cd "$(dirname "$0")" && pwd)
gh=${BINAH_GH:-gh}

status=0
verdict=$(python3 "$here/dispatch/dispatch.py" verdict "$repo" "$pr") || status=$?
if [[ $status -ne 0 && $status -ne 3 ]]; then
  printf 'merge-guarded: could not read %s#%s\n' "$repo" "$pr" >&2
  exit 1
fi

if [[ $status -ne 0 ]]; then
  printf 'merge-guarded: refusing to merge %s#%s\n' "$repo" "$pr" >&2
  jq -r '.reasons[] | "- " + .' <<<"$verdict" >&2
  failing=$(jq -r '.failing | join(", ")' <<<"$verdict")
  printf 'failing checks: %s\n' "${failing:-none}" >&2
  exit 1
fi

head=$(jq -r '.head_sha' <<<"$verdict")
python3 "$here/dispatch/dispatch.py" record-ok "$repo" "$pr" "$head"
printf 'merge-guarded: only guard is red on %s#%s; merging %s with admin bypass\n' "$repo" "$pr" "$head"
"$gh" pr merge "$pr" -R "$repo" --squash --admin --match-head-commit "$head"
