#!/usr/bin/env python3
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))

import model as m
import kit
import status

DEFAULTS = {
    "repos": [],
    "agent_command": ["claude", "-p", "--output-format", "stream-json", "--verbose", "--settings", "{settings}"],
    "review_command": None,
    "settings": "fleet/agent-settings.json",
    "concurrency": 1,
    "job_timeout_minutes": 90,
    "review_timeout_minutes": 15,
    "verify_timeout_minutes": 30,
    "max_retries": 2,
    "max_jobs_per_run": 1,
    "branch_template": "agent/{issue}-{slug}",
    "trailer_pattern": r"(?im)^co-authored-by:.*(claude|anthropic|cursor|grok|x\.ai|copilot|openai|codex|gemini)",
    "blocked_patterns": [
        r"denied by the Claude Code auto mode classifier",
        r"Permission for this action was denied",
        r"permission to use \S+ (?:was|has been) denied",
    ],
    "worktrees": "~/.cache/binah-dispatch/worktrees",
    "lock": "~/.cache/binah-dispatch/dispatch.lock",
    "state": "fleet/dispatch/state.json",
    "labels": "fleet/labels.json",
    "red_main_title": "main is red",
    "stuck_days": 3,
    "token_file": "~/.config/binah/dispatch-token",
    "approvals": "~/.local/state/binah/approvals.jsonl",
    "agent_token_env": None,
    "limit_patterns": [
        r"usage limit reached",
        r"you've hit your (?:session|weekly|usage) limit",
        r"\b(?:5-hour|five-hour|weekly) limit\b",
    ],
    "run_budget_minutes": None,
    "clone_missing": False,
    "status_issue": None,
    "kit_source": "jesuisjony/binah",
}


def resolve(path: str) -> Path:
    p = Path(os.path.expanduser(path))
    return p if p.is_absolute() else ROOT / p


@dataclass
class Config:
    data: dict

    def __getattr__(self, name):
        try:
            return self.data[name]
        except KeyError as e:
            raise AttributeError(name) from e

    @classmethod
    def load(cls, path: Optional[str]) -> "Config":
        if path is None:
            local = HERE / "config.json"
            path = str(local if local.exists() else HERE / "config.example.json")
        data = dict(DEFAULTS)
        data.update(json.loads(Path(path).read_text()))
        data["review_command"] = data["review_command"] or data["agent_command"]
        return cls(data)

    def repo_names(self) -> list:
        return [r["repo"] for r in self.repos]

    def checkout(self, repo: str) -> Path:
        entry = next(r for r in self.repos if r["repo"] == repo)
        return resolve(entry["path"])

    def command(self, key: str) -> list:
        settings = str(resolve(self.settings))
        return [part.replace("{settings}", settings) for part in self.data[key]]


class GhError(RuntimeError):
    pass


class NoGateWorkflow(GhError):
    pass


class MissingToken(RuntimeError):
    pass


def scoped_env(token_file: str) -> dict:
    path = resolve(token_file)
    token = os.environ.get("GH_TOKEN", "").strip() or (path.read_text().strip() if path.is_file() else "")
    if not token:
        raise MissingToken(f"no dispatcher token in GH_TOKEN or {path}; a live run uses only the scoped token, never the default gh login")
    return {
        "GH_TOKEN": token,
        "GITHUB_TOKEN": token,
        "GIT_CONFIG_COUNT": "2",
        "GIT_CONFIG_KEY_0": "credential.https://github.com.helper",
        "GIT_CONFIG_VALUE_0": "",
        "GIT_CONFIG_KEY_1": "credential.https://github.com.helper",
        "GIT_CONFIG_VALUE_1": "!gh auth git-credential",
    }


def agent_env(token_env: Optional[str]) -> dict:
    if not token_env:
        return {}
    token = os.environ.get("AGENT_TOKEN", "").strip() or os.environ.get(token_env, "").strip()
    if not token:
        raise MissingToken(f"no agent token: set AGENT_TOKEN or {token_env}")
    return {token_env: token}


class Gh:
    def __init__(self, binary: str = "gh"):
        self.binary = binary

    def run(self, *args: str, ok: tuple = (0,), stdin: Optional[str] = None) -> str:
        proc = subprocess.run([self.binary, *args], capture_output=True, text=True, input=stdin)
        if proc.returncode not in ok:
            raise GhError(f"gh {' '.join(args)}: {proc.stderr.strip() or proc.stdout.strip()}")
        return proc.stdout

    def json(self, *args: str, ok: tuple = (0,)):
        out = self.run(*args, ok=ok).strip()
        return json.loads(out) if out else None

    def default_branch(self, repo: str) -> str:
        return self.json("repo", "view", repo, "--json", "defaultBranchRef")["defaultBranchRef"]["name"]

    def issues(self, repo: str) -> list:
        rows = self.json(
            "issue", "list", "-R", repo, "--state", "open", "--limit", "300", "--json",
            "number,title,body,labels,createdAt,url,closedByPullRequestsReferences,blockedBy",
        ) or []
        issues = []
        for r in rows:
            blockers = (r.get("blockedBy") or {}).get("nodes") or []
            issues.append(m.Issue(
                repo=repo,
                number=r["number"],
                title=r["title"],
                body=r.get("body") or "",
                labels=frozenset(label["name"] for label in r.get("labels") or []),
                created_at=r["createdAt"],
                url=r.get("url", ""),
                linked_prs=tuple(p["number"] for p in r.get("closedByPullRequestsReferences") or [] if "number" in p),
                open_blockers=tuple(b.get("number", 0) for b in blockers if str(b.get("state", "OPEN")).upper() == "OPEN"),
            ))
        return issues

    def open_prs(self, repo: str) -> list:
        rows = self.json(
            "pr", "list", "-R", repo, "--state", "open", "--limit", "200", "--json",
            "number,title,url,author,isDraft,baseRefName,headRefName,headRefOid,createdAt,updatedAt,body",
        ) or []
        return [self._pr(repo, r) for r in rows]

    @staticmethod
    def _pr(repo: str, r: dict) -> m.PullRequest:
        return m.PullRequest(
            repo=repo, number=r["number"], title=r["title"], url=r["url"],
            author=(r.get("author") or {}).get("login", ""), draft=r["isDraft"],
            base=r["baseRefName"], head=r["headRefName"], head_sha=r["headRefOid"],
            created_at=r["createdAt"], updated_at=r["updatedAt"], body=r.get("body") or "",
        )

    def pr_for_head(self, repo: str, branch: str) -> Optional[m.PullRequest]:
        rows = self.json(
            "pr", "list", "-R", repo, "--state", "open", "--head", branch, "--json",
            "number,title,url,author,isDraft,baseRefName,headRefName,headRefOid,createdAt,updatedAt,body",
        ) or []
        return self._pr(repo, rows[0]) if rows else None

    def pr(self, repo: str, number: int) -> dict:
        return self.json("pr", "view", str(number), "-R", repo, "--json", "number,state,isDraft,baseRefName,headRefOid,url")

    def merged_since(self, repo: str, since: str) -> list:
        return self.json(
            "pr", "list", "-R", repo, "--state", "merged", "--search", f"merged:>={since}",
            "--json", "number,title,url,mergedAt,author,mergedBy,baseRefName,headRefOid",
        ) or []

    def checks(self, repo: str, number: int) -> list:
        rows = self.json("pr", "checks", str(number), "-R", repo, "--json", "name,bucket", ok=(0, 1, 8)) or []
        return [m.Check(r["name"], r["bucket"]) for r in rows]

    def branch_exists(self, repo: str, branch: str) -> bool:
        try:
            self.run("api", f"repos/{repo}/branches/{branch}")
            return True
        except GhError as e:
            if "404" in str(e) or "Not Found" in str(e):
                return False
            raise

    def merged_pr_for_head(self, repo: str, branch: str) -> Optional[int]:
        rows = self.json("pr", "list", "-R", repo, "--state", "merged", "--head", branch, "--json", "number") or []
        return rows[0]["number"] if rows else None

    def latest_push_gate(self, repo: str, branch: str) -> Optional[dict]:
        workflows = self.json("workflow", "list", "-R", repo, "--all", "--json", "name") or []
        if not any(w["name"] == "gate" for w in workflows):
            raise NoGateWorkflow(repo)
        rows = self.json(
            "run", "list", "-R", repo, "--branch", branch, "--event", "push", "--limit", "30",
            "--json", "workflowName,conclusion,status,url,createdAt",
        ) or []
        done = [r for r in rows if r.get("workflowName") == "gate" and r.get("status") == "completed"
                and r.get("conclusion") not in ("cancelled", "skipped")]
        return done[0] if done else None

    def find_open_issue(self, repo: str, title: str) -> Optional[int]:
        rows = self.json("issue", "list", "-R", repo, "--state", "open", "--search", f'"{title}" in:title', "--json", "number,title") or []
        return next((r["number"] for r in rows if r["title"] == title), None)

    def create_issue(self, repo: str, title: str, body: str, labels: list) -> str:
        args = ["issue", "create", "-R", repo, "--title", title, "--body", body]
        for label in labels:
            args += ["--label", label]
        return self.run(*args).strip()

    def issue_body(self, repo: str, number: int) -> str:
        return (self.json("issue", "view", str(number), "-R", repo, "--json", "body") or {}).get("body", "")

    def edit_issue_body(self, repo: str, number: int, body: str) -> None:
        self.run("issue", "edit", str(number), "-R", repo, "--body-file", "-", stdin=body)

    def pin_issue(self, repo: str, number: int) -> None:
        self.run("issue", "pin", str(number), "-R", repo)

    def close_issue(self, repo: str, number: int, comment: str) -> None:
        self.run("issue", "close", str(number), "-R", repo, "--comment", comment)

    def file(self, repo: str, path: str) -> Optional[str]:
        try:
            return self.run("api", f"repos/{repo}/contents/{path}", "-H", "Accept: application/vnd.github.raw")
        except GhError as e:
            if "404" in str(e) or "Not Found" in str(e):
                return None
            raise

    def label_issue(self, repo: str, number: int, label: str) -> None:
        self.run("issue", "edit", str(number), "-R", repo, "--add-label", label)

    def comment_issue(self, repo: str, number: int, body: str) -> None:
        self.run("issue", "comment", str(number), "-R", repo, "--body", body)

    def comment_pr(self, repo: str, number: int, body: str) -> None:
        self.run("pr", "comment", str(number), "-R", repo, "--body", body)

    def pr_ready(self, repo: str, number: int) -> None:
        self.run("pr", "ready", str(number), "-R", repo)

    def labels(self, repo: str) -> list:
        return self.json("label", "list", "-R", repo, "--limit", "300", "--json", "name,color,description") or []

    def upsert_label(self, repo: str, name: str, color: str, description: str) -> None:
        self.run("label", "create", name, "-R", repo, "--color", color, "--description", description, "--force")


class Runner:
    def __init__(self, cfg: Config):
        self.cfg = cfg

    @staticmethod
    def git(cwd: Path, *args: str, check: bool = True) -> str:
        proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
        if check and proc.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {proc.stderr.strip()}")
        return proc.stdout

    def ensure_checkout(self, repo: str, checkout: Path) -> None:
        if (checkout / ".git").exists() or not self.cfg.clone_missing:
            return
        checkout.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(["git", "clone", "--quiet", f"https://github.com/{repo}.git", str(checkout)],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"git clone {repo}: {proc.stderr.strip()}")

    def workspace(self, checkout: Path, branch: str, default: str) -> Path:
        path = resolve(self.cfg.worktrees) / checkout.name / branch.replace("/", "-")
        self.git(checkout, "fetch", "--quiet", "origin", default)
        resumed = bool(self.git(checkout, "ls-remote", "--heads", "origin", branch).strip())
        if resumed:
            self.git(checkout, "fetch", "--quiet", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            start = f"origin/{branch}" if resumed else f"origin/{default}"
            self.git(checkout, "worktree", "add", "--quiet", "--no-track", "-B", branch, str(path), start)
        return path

    def cleanup(self, checkout: Path, path: Path) -> None:
        self.git(checkout, "worktree", "remove", "--force", str(path), check=False)

    def session(self, command: list, prompt: str, cwd: Path, timeout_s: int) -> m.Session:
        proc = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            out, _ = proc.communicate(prompt, timeout=timeout_s)
            return m.parse_session(out, proc.returncode, False)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, _ = proc.communicate()
            return m.parse_session(out or "", -9, True)

    def verify(self, cwd: Path, timeout_s: int) -> tuple:
        if not (cwd / "scripts" / "verify.sh").exists():
            return False, "scripts/verify.sh is missing"
        try:
            proc = subprocess.run(["bash", "./scripts/verify.sh"], cwd=cwd, capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return False, f"timed out after {timeout_s // 60} minutes"
        tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-15:])
        return proc.returncode == 0, tail

    def head(self, cwd: Path) -> str:
        return self.git(cwd, "rev-parse", "HEAD").strip()

    def commits_without_trailer(self, cwd: Path, default: str, pattern: str) -> list:
        log = self.git(cwd, "log", f"origin/{default}..HEAD", "--format=%h%x00%B%x01")
        missing = []
        for entry in log.split("\x01"):
            if "\x00" not in entry:
                continue
            sha, body = entry.strip().split("\x00", 1)
            if not re.search(pattern, body):
                missing.append(sha)
        return missing

    def diff(self, cwd: Path, default: str, limit: int = 60000) -> str:
        text = self.git(cwd, "diff", f"origin/{default}...HEAD")
        return text if len(text) <= limit else text[:limit] + "\n[diff truncated]\n"


@dataclass
class JobRecord:
    repo: str
    issue: int
    title: str
    branch: str
    outcome: str = "pending"
    reason: str = ""
    attempts: int = 0
    pr: Optional[int] = None
    blocked_action: Optional[str] = None
    started_at: str = ""
    finished_at: str = ""


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def run_attempt(issue: m.Issue, branch: str, default: str, wt: Path, previous: Optional[str],
                cfg: Config, gh: Gh, runner: Runner) -> m.Attempt:
    session = runner.session(cfg.command("agent_command"), m.agent_prompt(issue, branch, previous), wt,
                             cfg.job_timeout_minutes * 60)
    blocked = m.blocked_action(session, cfg.blocked_patterns)
    pr = gh.pr_for_head(issue.repo, branch)
    number = pr.number if pr else None

    if m.hit_usage_limit(session, cfg.limit_patterns):
        return m.Attempt(m.Outcome.LIMITED, "the agent hit its usage limit", None, number)

    def failed(reason: str) -> m.Attempt:
        if blocked:
            return m.Attempt(m.Outcome.BLOCKED, f"the session hit a blocked action and did not finish ({reason})", blocked, number)
        return m.Attempt(m.Outcome.FAILED, reason, None, number)

    if session.timed_out:
        return failed(f"the agent session timed out after {cfg.job_timeout_minutes} minutes")
    if pr is None:
        return failed("no open PR from " + branch + (f"; the agent exited {session.exit_code}" if session.exit_code else ""))
    if runner.head(wt) != pr.head_sha:
        return failed("the PR head is not the local branch head (unpushed or diverged commits)")
    missing = runner.commits_without_trailer(wt, default, cfg.trailer_pattern)
    if missing:
        return failed("commits without an AI co-author trailer: " + ", ".join(missing))
    ok, tail = runner.verify(wt, cfg.verify_timeout_minutes * 60)
    if not ok:
        return failed("./scripts/verify.sh failed:\n" + tail)
    review = runner.session(cfg.command("review_command"), m.review_prompt(issue, runner.diff(wt, default)), wt,
                            cfg.review_timeout_minutes * 60)
    passed, reason = m.parse_review(review.text)
    if not passed:
        return failed("review FAIL: " + reason)
    return m.Attempt(m.Outcome.PASSED, "review PASS: " + reason, blocked, number)


@dataclass
class RunControl:
    deadline: Optional[dt.datetime] = None
    stopped: Optional[str] = None

    def stop_reason(self, attempt_minutes: int) -> Optional[str]:
        if self.stopped:
            return self.stopped
        if self.deadline and dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=attempt_minutes) > self.deadline:
            return "the run budget has no room for another attempt"
        return None


def attempt_minutes(cfg: Config) -> int:
    return cfg.job_timeout_minutes + cfg.verify_timeout_minutes + cfg.review_timeout_minutes


def run_job(issue: m.Issue, cfg: Config, gh: Gh, runner: Runner, decisions: list,
            control: Optional[RunControl] = None) -> JobRecord:
    control = control or RunControl()
    branch = m.branch_name(cfg.branch_template, issue)
    record = JobRecord(issue.repo, issue.number, issue.title, branch, started_at=now_iso())
    checkout = cfg.checkout(issue.repo)
    reason = control.stop_reason(attempt_minutes(cfg))
    if reason:
        record.outcome, record.reason, record.finished_at = "deferred", reason, now_iso()
        return record
    runner.ensure_checkout(issue.repo, checkout)
    if not (checkout / ".git").exists():
        record.outcome, record.reason = "skipped", f"no local checkout at {checkout}"
        record.finished_at = now_iso()
        return record
    default = gh.default_branch(issue.repo)
    wt = runner.workspace(checkout, branch, default)
    previous = None
    total = cfg.max_retries + 1
    try:
        for n in range(1, total + 1):
            reason = control.stop_reason(attempt_minutes(cfg)) if n > 1 else None
            if reason:
                record.outcome, record.reason = "deferred", reason
                break
            attempt = run_attempt(issue, branch, default, wt, previous, cfg, gh, runner)
            record.attempts, record.pr, record.reason = n, attempt.pr, attempt.reason
            step = m.next_step(attempt, n, cfg.max_retries)
            if attempt.blocked_action:
                record.blocked_action = attempt.blocked_action
            if step == "ready":
                gh.pr_ready(issue.repo, attempt.pr)
                record.outcome = "passed"
                if attempt.blocked_action:
                    decisions.append(decision(issue, "denied_but_finished", attempt.blocked_action, attempt.reason))
                break
            if step == "stop":
                control.stopped = "the agent hit its usage limit earlier in this run"
                record.outcome = "limited"
                break
            if step == "blocked":
                gh.label_issue(issue.repo, issue.number, "blocked")
                gh.comment_issue(issue.repo, issue.number,
                                 f"The dispatcher stopped: an action was blocked by a permission rule or the safety classifier, so it will not retry.\n\n"
                                 f"Blocked action: `{attempt.blocked_action}`\n\nReason: {attempt.reason}")
                decisions.append(decision(issue, "blocked_action", attempt.blocked_action, attempt.reason))
                record.outcome = "blocked"
                break
            if attempt.pr:
                gh.comment_pr(issue.repo, attempt.pr, f"Attempt {n} of {total} failed: {attempt.reason}")
            if step == "give_up":
                gh.label_issue(issue.repo, issue.number, "blocked")
                gh.comment_issue(issue.repo, issue.number, f"The dispatcher gave up after {total} attempts. Last failure: {attempt.reason}")
                record.outcome = "failed"
                break
            previous = attempt.reason
    finally:
        runner.cleanup(checkout, wt)
    record.finished_at = now_iso()
    return record


def decision(issue: m.Issue, kind: str, action: Optional[str], reason: str) -> dict:
    return {"at": now_iso(), "repo": issue.repo, "issue": issue.number, "kind": kind, "action": action, "reason": reason}


def ensure_red_main_issue(repo: str, default: str, cfg: Config, gh: Gh, dry_run: bool) -> Optional[dict]:
    run = gh.latest_push_gate(repo, default)
    if not run or run.get("conclusion") != "failure":
        return None
    existing = gh.find_open_issue(repo, cfg.red_main_title)
    if existing:
        return {"repo": repo, "run": run["url"], "issue": existing, "action": "already open"}
    if dry_run:
        return {"repo": repo, "run": run["url"], "issue": None, "action": "would open"}
    body = (f"The latest `gate` run on `{default}` failed: {run['url']}\n\n"
            "## Acceptance criteria\n\n- The next `gate` run on the default branch is green.\n\n"
            "## Verify\n\n./scripts/verify.sh")
    url = gh.create_issue(repo, cfg.red_main_title, body, ["p1", "ready"])
    return {"repo": repo, "run": run["url"], "issue": url, "action": "opened"}


def pr_entry(pr: m.PullRequest, verdict: m.GateVerdict, failing: list) -> dict:
    return {"repo": pr.repo, "number": pr.number, "title": pr.title, "url": pr.url, "author": pr.author,
            "draft": pr.draft, "base": pr.base, "gate": verdict.value, "failing": failing,
            "created_at": pr.created_at, "updated_at": pr.updated_at}


def build_state(cfg: Config, gh: Gh, issues: dict, prs: dict, defaults: dict, ran: list, queue: list,
                red_main: list, previous: dict, decisions: list, mode: str, now: dt.datetime) -> dict:
    since = (now - dt.timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    stuck_before = (now - dt.timedelta(days=cfg.stuck_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    reasons = {(d["repo"], d["issue"]): d["reason"] for d in previous.get("decisions", []) + decisions}
    for job in previous.get("history", []) + [asdict(j) for j in ran]:
        if job["outcome"] in ("failed", "blocked"):
            reasons[(job["repo"], job["issue"])] = job["reason"]
    state = {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "mode": mode,
        "ran": [asdict(j) for j in ran],
        "queue": [{"repo": i.repo, "issue": i.number, "title": i.title, "url": i.url,
                   "branch": m.branch_name(cfg.branch_template, i)} for i in queue],
        "open_prs": [], "merged_last_24h": [],
        "failed": [asdict(j) for j in ran if j.outcome == "failed"],
        "blocked": [], "waiting_for_approval": [],
        "red_gate": {"guard_only_needs_jhonny": [], "broken_needs_fix": []},
        "stuck_over_3_days": [], "base_merged_or_deleted": [], "unlabeled_issues": [],
        "main_red": red_main, "decisions": (previous.get("decisions", []) + decisions)[-200:],
        "history": (previous.get("history", []) + [asdict(j) for j in ran])[-100:],
        "errors": [],
    }
    for repo in [r for r in cfg.repo_names() if r in defaults]:
        for issue in issues.get(repo, []):
            if "blocked" in issue.labels:
                state["blocked"].append({"repo": repo, "issue": issue.number, "title": issue.title, "url": issue.url,
                                         "reason": reasons.get((repo, issue.number), "labeled blocked")})
            if not issue.labels:
                state["unlabeled_issues"].append({"repo": repo, "issue": issue.number, "title": issue.title, "url": issue.url})
        try:
            state["merged_last_24h"] += [dict(r, repo=repo, author=(r.get("author") or {}).get("login", ""))
                                         for r in gh.merged_since(repo, since)]
        except GhError as e:
            state["errors"].append(str(e))
        for pr in prs.get(repo, []):
            verdict, failing = m.gate_verdict(gh.checks(repo, pr.number))
            entry = pr_entry(pr, verdict, failing)
            state["open_prs"].append(entry)
            if verdict == m.GateVerdict.GUARD_ONLY:
                state["red_gate"]["guard_only_needs_jhonny"].append(entry)
            elif verdict == m.GateVerdict.BROKEN:
                state["red_gate"]["broken_needs_fix"].append(entry)
            elif verdict == m.GateVerdict.NEEDS_APPROVAL:
                state["waiting_for_approval"].append(entry)
            if pr.created_at < stuck_before:
                state["stuck_over_3_days"].append(entry)
            if pr.base != defaults[repo]:
                if not gh.branch_exists(repo, pr.base):
                    state["base_merged_or_deleted"].append(dict(entry, base_status="deleted"))
                elif gh.merged_pr_for_head(repo, pr.base):
                    state["base_merged_or_deleted"].append(dict(entry, base_status="merged"))
    return state


def approvals_path(cfg: Config) -> Path:
    return resolve(os.environ.get("BINAH_APPROVALS") or cfg.approvals)


def record_ok(path: Path, repo: str, number: int, head_sha: str, now: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps({"repo": repo, "pr": number, "head_sha": head_sha, "at": now}) + "\n")


def load_oks(path: Path) -> set:
    if not path.exists():
        return set()
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return {(r["repo"], r["pr"], r["head_sha"]) for r in rows}


def unapproved_bypasses(gh: Gh, merged: list, defaults: dict, no_gate: list, oks: set) -> tuple:
    found, errors = [], []
    for r in merged:
        repo = r["repo"]
        if repo in no_gate or r.get("baseRefName") != defaults.get(repo):
            continue
        try:
            verdict, failing = m.gate_verdict(gh.checks(repo, r["number"]))
        except GhError as e:
            errors.append(str(e))
            continue
        if verdict == m.GateVerdict.GREEN or (repo, r["number"], r.get("headRefOid")) in oks:
            continue
        found.append({"repo": repo, "number": r["number"], "title": r.get("title", ""), "url": r.get("url", ""),
                      "merged_at": r.get("mergedAt", ""), "merged_by": (r.get("mergedBy") or {}).get("login", ""),
                      "head_sha": r.get("headRefOid", ""), "gate": verdict.value, "failing": failing})
    return found, errors


@contextlib.contextmanager
def single_run(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        handle.write(str(os.getpid()))
        handle.flush()
        yield True


def dispatch(cfg: Config, gh: Gh, runner: Runner, dry_run: bool, full: bool, now: Optional[dt.datetime] = None,
             previous: Optional[dict] = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    state_path = resolve(cfg.state)
    if previous is None:
        previous = json.loads(state_path.read_text()) if state_path.exists() else {}
    control = RunControl(now + dt.timedelta(minutes=cfg.run_budget_minutes) if cfg.run_budget_minutes else None)
    defaults, issues, prs, red_main, no_gate, errors = {}, {}, {}, [], [], []
    for repo in cfg.repo_names():
        try:
            defaults[repo] = gh.default_branch(repo)
            try:
                red = ensure_red_main_issue(repo, defaults[repo], cfg, gh, dry_run)
                if red:
                    red_main.append(red)
            except NoGateWorkflow:
                no_gate.append(repo)
            issues[repo] = gh.issues(repo)
            prs[repo] = gh.open_prs(repo)
        except GhError as e:
            errors.append(str(e))
            defaults.pop(repo, None)
            issues.pop(repo, None)
            prs.pop(repo, None)
    queue = m.select([i for repo in issues for i in issues[repo]],
                     [p for repo in prs for p in prs[repo]], cfg.branch_template)
    batch = queue if full else queue[: cfg.max_jobs_per_run]
    decisions, ran = [], []
    if not dry_run and batch:
        with ThreadPoolExecutor(max_workers=max(1, cfg.concurrency)) as pool:
            ran = list(pool.map(lambda issue: run_job(issue, cfg, gh, runner, decisions, control), batch))
        for repo in {j.repo for j in ran}:
            issues[repo] = gh.issues(repo)
            prs[repo] = gh.open_prs(repo)
    state = build_state(cfg, gh, issues, prs, defaults, ran, queue if dry_run else queue[len(batch):],
                        red_main, previous, decisions, "dry-run" if dry_run else ("full" if full else "run"), now)
    state["repos_without_gate"] = no_gate
    state["unapproved_bypass"], bypass_errors = unapproved_bypasses(gh, state["merged_last_24h"], defaults, no_gate,
                                                                    load_oks(approvals_path(cfg)))
    state["errors"] = errors + state["errors"] + bypass_errors
    if dry_run:
        state["would_run"] = state["queue"][: len(batch)]
    else:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, indent=2) + "\n")
    return state


def status_memory(cfg: Config, gh: Gh) -> dict:
    target = cfg.status_issue
    number = gh.find_open_issue(target["repo"], target["title"])
    return status.memory(gh.issue_body(target["repo"], number)) if number else {}


def publish_status(cfg: Config, gh: Gh, state: dict, run_url: str) -> str:
    target = cfg.status_issue
    body = status.render(state, run_url)
    number = gh.find_open_issue(target["repo"], target["title"])
    if number:
        gh.edit_issue_body(target["repo"], number, body)
        return f"updated {target['repo']}#{number}"
    url = gh.create_issue(target["repo"], target["title"], body, [])
    gh.pin_issue(target["repo"], int(url.rstrip("/").rsplit("/", 1)[-1]))
    return f"created and pinned {url}"


def run_url() -> str:
    parts = [os.environ.get(k, "") for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")]
    return f"{parts[0]}/{parts[1]}/actions/runs/{parts[2]}" if all(parts) else ""


def check_drift(cfg: Config, gh: Gh, apply: bool) -> int:
    wanted = kit.templates(ROOT)
    failed = 0
    for repo in cfg.repo_names():
        if repo == cfg.kit_source:
            continue
        problems = []
        try:
            problems = kit.drift({path: gh.file(repo, path) for path in kit.WATCHED}, wanted)
            outcome = kit.reconcile(
                repo, problems,
                find=lambda: gh.find_open_issue(repo, kit.ISSUE_TITLE),
                body_of=lambda n: gh.issue_body(repo, n),
                create=lambda body: gh.create_issue(repo, kit.ISSUE_TITLE, body, []),
                edit=lambda n, body: gh.edit_issue_body(repo, n, body),
                close=lambda n: gh.close_issue(repo, n, "The kit matches `fleet/templates` again."),
                apply=apply)
        except GhError as e:
            failed += 1
            outcome = f"error: {e}"
        print(f"{repo}: {outcome}")
        for problem in problems:
            print(f"  - {problem}")
    if not apply:
        print("dry run: pass --apply to open, update or close the drift issues")
    return 1 if failed else 0


def label_plan(wanted: list, existing: list) -> list:
    have = {e["name"]: e for e in existing}
    plan = []
    for label in wanted:
        current = have.get(label["name"])
        if current is None:
            plan.append(("create", label))
        elif current.get("color", "").lower() != label["color"].lower() or (current.get("description") or "") != label["description"]:
            plan.append(("update", label))
    return plan


def sync_labels(cfg: Config, gh: Gh, apply: bool) -> int:
    wanted = json.loads(resolve(cfg.labels).read_text())
    changes = 0
    for repo in cfg.repo_names():
        plan = label_plan(wanted, gh.labels(repo))
        if not plan:
            print(f"{repo}: labels match")
        for action, label in plan:
            changes += 1
            verb = action if apply else f"would {action}"
            print(f"{repo}: {verb} {label['name']} ({label['color']}, {label['description']})")
            if apply:
                gh.upsert_label(repo, label["name"], label["color"], label["description"])
    if not apply and changes:
        print("dry run: pass --apply to write these changes")
    return 0


def merge_verdict(gh: Gh, repo: str, number: int) -> dict:
    pr = gh.pr(repo, number)
    decision_ = m.merge_guarded_decision(pr["state"], pr["isDraft"], pr["baseRefName"], gh.default_branch(repo),
                                         gh.checks(repo, number))
    return {"allowed": decision_.allowed, "reasons": list(decision_.reasons), "gate": decision_.verdict.value,
            "failing": list(decision_.failing), "head_sha": pr["headRefOid"], "url": pr.get("url", "")}


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(prog="dispatch.py")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="pick ready issues and run the agent on them")
    run.add_argument("--config")
    run.add_argument("--dry-run", action="store_true", help="read GitHub and print the plan and state; write nothing")
    run.add_argument("--full", action="store_true", help="run every ready issue, not only max_jobs_per_run")
    run.add_argument("--status-issue", action="store_true", help="read memory from and write state to the status issue")
    run.add_argument("--state-out", help="also write the state JSON to this path")
    labels = sub.add_parser("sync-labels", help="apply fleet/labels.json to every repo")
    labels.add_argument("--config")
    labels.add_argument("--apply", action="store_true")
    drift_cmd = sub.add_parser("drift", help="compare each fleet repo's kit files with fleet/templates")
    drift_cmd.add_argument("--config")
    drift_cmd.add_argument("--apply", action="store_true")
    verdict = sub.add_parser("verdict", help="print whether merge-guarded may merge a PR")
    verdict.add_argument("repo")
    verdict.add_argument("pr", type=int)
    record = sub.add_parser("record-ok", help="record Jhonny's ok for a PR head before merge-guarded merges it")
    record.add_argument("repo")
    record.add_argument("pr", type=int)
    record.add_argument("head_sha")
    args = parser.parse_args(argv)
    gh = Gh(os.environ.get("BINAH_GH", "gh"))

    if args.cmd == "verdict":
        result = merge_verdict(gh, args.repo, args.pr)
        print(json.dumps(result))
        return 0 if result["allowed"] else 3
    if args.cmd == "record-ok":
        record_ok(approvals_path(Config.load(None)), args.repo, args.pr, args.head_sha, now_iso())
        return 0
    cfg = Config.load(args.config)
    if args.cmd == "sync-labels":
        return sync_labels(cfg, gh, args.apply)
    if args.cmd == "drift":
        return check_drift(cfg, gh, args.apply)
    if not args.dry_run:
        try:
            os.environ.update(scoped_env(cfg.token_file))
            os.environ.update(agent_env(cfg.agent_token_env))
        except MissingToken as e:
            print(f"dispatch: {e}", file=sys.stderr)
            return 2
    use_status = args.status_issue and cfg.status_issue
    if args.status_issue and not cfg.status_issue:
        print("dispatch: --status-issue needs status_issue in the config", file=sys.stderr)
        return 2
    previous = status_memory(cfg, gh) if use_status else None
    with single_run(resolve(cfg.lock)) as acquired:
        if not acquired:
            print("dispatch: another run holds the lock; exiting", file=sys.stderr)
            return 0
        state = dispatch(cfg, gh, Runner(cfg), args.dry_run, args.full, previous=previous)
    if args.state_out:
        Path(args.state_out).write_text(json.dumps(state, indent=2) + "\n")
    if use_status:
        print("status issue: " + publish_status(cfg, gh, state, run_url()))
    if args.dry_run:
        print(json.dumps({"would_run": state["would_run"], "queue": state["queue"]}, indent=2))
    for job in state["ran"]:
        print(f"{job['repo']}#{job['issue']}: {job['outcome']} after {job['attempts']} attempt(s). {job['reason'].splitlines()[0] if job['reason'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
