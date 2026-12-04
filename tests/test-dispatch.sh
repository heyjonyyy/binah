#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
python3 -m unittest discover -s "$root/tests/dispatch" -q
