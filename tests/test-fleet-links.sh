#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
python3 - "$root" <<'PY'
import re, sys
from pathlib import Path

root = Path(sys.argv[1])
link = re.compile(r"\]\(([^)\s]+)\)")

def slug(heading):
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")

def anchors(path):
    return {slug(h) for h in re.findall(r"^#+\s+(.*)$", path.read_text(), re.M)}

broken = []
for doc in sorted((root / "fleet").rglob("*.md")):
    for target in link.findall(doc.read_text()):
        if re.match(r"[a-z]+:", target):
            continue
        file, _, anchor = target.partition("#")
        dest = (doc.parent / file).resolve() if file else doc
        if not dest.exists():
            broken.append(f"{doc.relative_to(root)}: {target} does not exist")
        elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
            broken.append(f"{doc.relative_to(root)}: {target} has no heading #{anchor}")
for b in broken:
    print(b, file=sys.stderr)
sys.exit(1 if broken else 0)
PY
