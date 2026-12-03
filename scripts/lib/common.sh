#!/usr/bin/env bash
# Helpers sourced by the policy scripts. Not an entry point.

read_author_file() {
  local file=$1
  local name email
  name=$(grep -E '^name=' "$file" | head -n 1 | cut -d= -f2-)
  email=$(grep -E '^email=' "$file" | head -n 1 | cut -d= -f2-)
  if [[ -z $name || -z $email ]]; then
    printf 'author file %s needs name= and email=\n' "$file" >&2
    return 1
  fi
  printf '%s\n%s\n' "$name" "$email"
}

branch_name_allowed() {
  local name=$1
  local regex_file=$2
  printf '%s\n' "$name" | grep -E -q -f "$regex_file"
}

