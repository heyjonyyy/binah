#!/usr/bin/env bash
set -euo pipefail

owner=jesuisjony
repos=(binah pana shaul coins ichiro davar whale)
check='verify / verify'
apply=0

case ${1:-} in
  --apply) apply=1 ;;
  '') ;;
  *)
    printf 'usage: fleet/setup-repo-settings.sh [--apply]\n' >&2
    exit 2
    ;;
esac

settings='{"allow_auto_merge":true,"allow_squash_merge":true,"allow_merge_commit":false,"allow_rebase_merge":false,"delete_branch_on_merge":true}'
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

plan_repo() {
  local repo=$1 full=$owner/$1 changes ids id body
  changes=$(gh api "repos/$full" | jq -r --argjson want "$settings" '
    . as $have | $want | to_entries[] | select($have[.key] != .value)
    | "  setting \(.key): \($have[.key]) -> \(.value)"')
  if [[ -n $changes ]]; then
    printf '%s\n' "$changes"
    if ((apply)); then
      gh api -X PATCH "repos/$full" --input - <<<"$settings" >/dev/null
    fi
  fi

  ids=$(gh api "repos/$full/rulesets?includes_parents=false" --jq '.[] | select(.target == "branch") | .id')
  local found=0
  for id in $ids; do
    gh api "repos/$full/rulesets/$id" >"$tmp/ruleset.json"
    jq -e '.conditions.ref_name.include | any(. == "refs/heads/main" or . == "~DEFAULT_BRANCH")' "$tmp/ruleset.json" >/dev/null || continue
    jq -e '.rules | any(.type == "required_status_checks")' "$tmp/ruleset.json" >/dev/null || continue
    found=1
    local current
    current=$(jq -c '[.rules[] | select(.type == "required_status_checks") | .parameters.required_status_checks[].context]' "$tmp/ruleset.json")
    local signed=0
    jq -e '.rules | any(.type == "required_signatures")' "$tmp/ruleset.json" >/dev/null && signed=1
    if [[ $current == "[\"$check\"]" ]] && ((!signed)); then
      continue
    fi
    if [[ $current != "[\"$check\"]" ]]; then
      printf '  ruleset %s (%s): required checks %s -> ["%s"]\n' "$(jq -r .name "$tmp/ruleset.json")" "$id" "$current" "$check"
    fi
    if ((signed)); then
      printf '  ruleset %s (%s): remove required_signatures\n' "$(jq -r .name "$tmp/ruleset.json")" "$id"
    fi
    body=$(jq --arg check "$check" '{name, target, enforcement, conditions, bypass_actors,
      rules: [.rules[] | select(.type != "required_signatures") | if .type == "required_status_checks"
        then .parameters.required_status_checks = [{context: $check}] | .parameters.strict_required_status_checks_policy = false
        else . end]}' "$tmp/ruleset.json")
    if ((apply)); then
      gh api -X PUT "repos/$full/rulesets/$id" --input - <<<"$body" >/dev/null
    fi
  done
  if ((!found)); then
    printf '  ruleset main: create, requiring only "%s"\n' "$check"
    body=$(jq -n --arg check "$check" '{name: "main", target: "branch", enforcement: "active",
      conditions: {ref_name: {include: ["refs/heads/main"], exclude: []}},
      rules: [{type: "required_status_checks", parameters: {strict_required_status_checks_policy: false,
        required_status_checks: [{context: $check}]}}]}')
    if ((apply)); then
      gh api -X POST "repos/$full/rulesets" --input - <<<"$body" >/dev/null
    fi
  fi
}

for repo in "${repos[@]}"; do
  printf '%s\n' "$owner/$repo"
  plan_repo "$repo"
  if gh api "repos/$owner/$repo/contents/.github/workflows/ci.yml" --jq .content 2>/dev/null | base64 -d | grep -q '^    paths:'; then
    printf '  warning: ci.yml has path filters, so a PR outside them never gets "%s" and cannot merge under this ruleset\n' "$check"
  fi
done

if ((apply)); then
  printf 'applied\n'
else
  printf 'dry run: rerun with --apply to make these changes\n'
fi
