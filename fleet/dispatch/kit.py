from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Optional

ISSUE_TITLE = "Fleet kit drift"
GATE_CALLER = ".github/workflows/gate.yml"
AUTOMERGE_CALLER = ".github/workflows/automerge.yml"
GUARD_PATHS = ".github/guard-paths"
AGENTS = "AGENTS.md"
WATCHED = (GATE_CALLER, AUTOMERGE_CALLER, GUARD_PATHS, AGENTS)
SETUP = re.compile(r"^(\s*setup:\s*).*$", re.M)


def templates(root: Path) -> dict:
    base = root / "fleet" / "templates"
    return {GATE_CALLER: (base / "gate-caller.yml").read_text(),
            AUTOMERGE_CALLER: (base / "automerge-caller.yml").read_text()}


def without_setup(text: str) -> str:
    return SETUP.sub(r"\1<repo>", text).strip()


def has_verify_section(agents: str) -> bool:
    match = re.search(r"^## Verify\s*$(.*?)(?=^## |\Z)", agents, re.M | re.S)
    return bool(match and "./scripts/verify.sh" in match.group(1))


def drift(files: dict, wanted: dict) -> list:
    problems = []
    gate = files.get(GATE_CALLER)
    if gate is None:
        problems.append(f"`{GATE_CALLER}` is missing. Copy `fleet/templates/gate-caller.yml` and set `setup`.")
    elif without_setup(gate) != without_setup(wanted[GATE_CALLER]):
        problems.append(f"`{GATE_CALLER}` differs from `fleet/templates/gate-caller.yml` (only `setup` may differ).")
    automerge = files.get(AUTOMERGE_CALLER)
    if automerge is None:
        problems.append(f"`{AUTOMERGE_CALLER}` is missing. Copy `fleet/templates/automerge-caller.yml`.")
    elif automerge.strip() != wanted[AUTOMERGE_CALLER].strip():
        problems.append(f"`{AUTOMERGE_CALLER}` differs from `fleet/templates/automerge-caller.yml`.")
    if files.get(GUARD_PATHS) is None:
        problems.append(f"`{GUARD_PATHS}` is missing.")
    agents = files.get(AGENTS)
    if agents is None or not has_verify_section(agents):
        problems.append("`AGENTS.md` has no `## Verify` section that names `./scripts/verify.sh`.")
    return problems


def issue_body(problems: list) -> str:
    return ("The weekly drift check found this repo's binah kit out of step with `jesuisjony/binah` "
            "`fleet/templates`.\n\n" + "\n".join(f"- {p}" for p in problems) +
            "\n\nEditing `.github/` is Tier A. The check updates this issue each week and closes it once the kit matches.\n")


def reconcile(repo: str, problems: list, find: Callable[[], Optional[int]], body_of: Callable[[int], str],
              create: Callable[[str], str], edit: Callable[[int, str], None], close: Callable[[int], None],
              apply: bool) -> str:
    number = find()
    if not problems:
        if number is None:
            return "in step"
        if apply:
            close(number)
        return f"in step; {'closed' if apply else 'would close'} #{number}"
    body = issue_body(problems)
    if number is None:
        return f"drift; {'opened ' + create(body) if apply else 'would open an issue'}"
    if body_of(number).strip() == body.strip():
        return f"drift; #{number} already current"
    if apply:
        edit(number, body)
    return f"drift; {'updated' if apply else 'would update'} #{number}"
