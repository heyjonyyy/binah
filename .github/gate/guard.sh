#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 ]]; then
  printf 'usage: guard.sh <changed-files> <patterns>...\n' >&2
  exit 2
fi

changed=$1
shift

patterns=()
for file in "$@"; do
  while IFS= read -r line || [[ -n $line ]]; do
    line=${line%$'\r'}
    [[ -n ${line//[[:space:]]/} ]] && patterns+=("$line")
  done <"$file"
done

if [[ ${#patterns[@]} -eq 0 ]]; then
  printf 'guard: .github/guard-paths is missing or empty on both the base and the head\n' >&2
  exit 1
fi

hits=()
while IFS= read -r path || [[ -n $path ]]; do
  [[ -n $path ]] || continue
  for pattern in "${patterns[@]}"; do
    if [[ $path == $pattern ]]; then
      hits+=("$path  (matches $pattern)")
      break
    fi
  done
done <"$changed"

if [[ ${#hits[@]} -gt 0 ]]; then
  printf '%s\n' "${hits[@]}" >&2
  printf 'sensitive paths touched, needs Jhonny\n' >&2
  exit 1
fi
printf 'guard: no sensitive paths touched\n'
