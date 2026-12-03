from __future__ import annotations

import json
import re

MARK = "<!-- binah-fleet-status -->"
MEMORY = re.compile(r"<!-- memory -->\s*```json\n(.*?)\n```", re.S)
BODY_LIMIT = 60000

SECTIONS = [
    ("Unapproved bypass", lambda s: s.get("unapproved_bypass", [])),
    ("Main is red", lambda s: s.get("main_red", [])),
    ("Guard only, needs Jhonny", lambda s: s.get("red_gate", {}).get("guard_only_needs_jhonny", [])),
    ("Broken, needs a fix", lambda s: s.get("red_gate", {}).get("broken_needs_fix", [])),
    ("Failed this run", lambda s: s.get("failed", [])),
    ("Blocked", lambda s: s.get("blocked", [])),
    ("Waiting for approval", lambda s: s.get("waiting_for_approval", [])),
    ("Base merged or deleted", lambda s: s.get("base_merged_or_deleted", [])),
    ("Stuck over 3 days", lambda s: s.get("stuck_over_3_days", [])),
    ("Ran this run", lambda s: s.get("ran", [])),
    ("Would run", lambda s: s.get("would_run", [])),
    ("Queue", lambda s: s.get("queue", [])),
    ("Unlabeled issues", lambda s: s.get("unlabeled_issues", [])),
    ("Repos without a gate", lambda s: [{"repo": r} for r in s.get("repos_without_gate", [])]),
    ("Errors", lambda s: [{"text": e} for e in s.get("errors", [])]),
]

DETAILS = ("outcome", "gate", "base_status", "action", "merged_by", "reason")


def item(entry: dict) -> str:
    if "text" in entry:
        return "- " + entry["text"].splitlines()[0][:300]
    number = entry.get("number") or entry.get("issue")
    ref = entry["repo"].split("/")[-1] + (f"#{number}" if number else "")
    link = f"[{ref}]({entry['url']})" if entry.get("url") else ref
    parts = [link]
    if entry.get("title"):
        parts.append(entry["title"])
    extra = [f"{k}: {str(entry[k]).splitlines()[0][:200]}" for k in DETAILS if entry.get(k)]
    if entry.get("failing"):
        extra.append("failing: " + ", ".join(entry["failing"]))
    return "- " + " ".join(parts) + (f" ({'; '.join(extra)})" if extra else "")


def render(state: dict, run_url: str = "", memory_items: int = 50, shown: int = 30) -> str:
    lines = [MARK, "# Fleet status", "",
             f"Generated {state.get('generated_at', '')}, mode `{state.get('mode', '')}`."
             + (f" [Run]({run_url})." if run_url else ""),
             f"Open PRs: {len(state.get('open_prs', []))}. Merged in the last 24 hours: {len(state.get('merged_last_24h', []))}.", ""]
    for title, pick in SECTIONS:
        entries = pick(state)
        if not entries:
            continue
        lines += [f"## {title} ({len(entries)})", ""]
        lines += [item(e) for e in entries[:shown]]
        if len(entries) > shown:
            lines.append(f"- and {len(entries) - shown} more in the run's state.json artifact")
        lines.append("")
    memory = {"decisions": state.get("decisions", [])[-memory_items:], "history": state.get("history", [])[-memory_items:]}
    lines += ["<details><summary>Dispatcher memory</summary>", "", "<!-- memory -->", "```json",
              json.dumps(memory, separators=(",", ":")), "```", "", "</details>", ""]
    body = "\n".join(lines)
    if len(body) > BODY_LIMIT and memory_items > 5:
        return render(state, run_url, memory_items // 2, shown)
    if len(body) > BODY_LIMIT and shown > 3:
        return render(state, run_url, memory_items, shown // 2)
    return body


def memory(body: str) -> dict:
    match = MEMORY.search(body or "")
    if not match:
        return {}
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}
