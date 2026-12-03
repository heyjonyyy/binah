#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 4 ]]; then
  printf 'usage: approval.sh <author> <approver> <head-sha> <reviews.json>\n' >&2
  exit 2
fi

author=$1
approver=$2
head=$3
reviews=$4

if [[ $author == "$approver" ]]; then
  printf 'approval: authored by %s\n' "$approver"
  exit 0
fi

verdict=$(jq -r --arg who "$approver" --arg head "$head" '
  [ .[] | select(.user.login == $who and (.state == "APPROVED" or .state == "CHANGES_REQUESTED" or .state == "DISMISSED")) ]
  | last
  | if . == null then "none"
    elif .state == "APPROVED" and .commit_id == $head then "ok"
    elif .state == "APPROVED" then "stale"
    else .state end
' "$reviews")

case $verdict in
  ok)
    printf 'approval: %s approved %s\n' "$approver" "$head"
    exit 0
    ;;
  none) printf 'approval: no review from %s on %s\n' "$approver" "$head" >&2 ;;
  stale) printf 'approval: the approval from %s is on an older commit, not %s\n' "$approver" "$head" >&2 ;;
  *) printf 'approval: the latest review from %s is %s, not an approval of %s\n' "$approver" "$verdict" "$head" >&2 ;;
esac
exit 1
