from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "fleet" / "dispatch"))

import dispatch as d
import kit
import model as m
import status

REPO = "o/r"


def issue(number, labels=("ready",), created="2026-11-01T00:00:00Z", repo=REPO, linked=(), blockers=(), title=None):
    return m.Issue(repo, number, title or f"Issue {number}", "## Acceptance criteria\n- it works", frozenset(labels),
                   created, f"https://x/{number}", tuple(linked), tuple(blockers))


def pr(number, head="feature/x", base="main", body="", created="2026-12-01T00:00:00Z", sha="sha1", repo=REPO, draft=True):
    return m.PullRequest(repo, number, f"PR {number}", f"https://x/pull/{number}", "jesuisjony", draft, base, head, sha,
                         created, created, body)


def checks(**jobs):
    return [m.Check(name if name == "actionlint" else f"gate / {name}", bucket) for name, bucket in jobs.items()]


class FakeGh:
    def __init__(self):
        self.calls = []
        self.issues_by_repo = {REPO: []}
        self.prs_by_repo = {REPO: []}
        self.head_prs = {}
        self.checks_by_pr = {}
        self.push_gate = None
        self.open_issue_titles = {}
        self.branches = {"main"}
        self.merged_heads = {}
        self.label_sets = {REPO: []}
        self.merged = {}

    def default_branch(self, repo):
        return "main"

    def issues(self, repo):
        return list(self.issues_by_repo.get(repo, []))

    def open_prs(self, repo):
        return list(self.prs_by_repo.get(repo, []))

    def pr_for_head(self, repo, branch):
        return self.head_prs.get(branch)

    def merged_since(self, repo, since):
        return list(self.merged.get(repo, []))

    def checks(self, repo, number):
        return self.checks_by_pr.get(number, [])

    def branch_exists(self, repo, branch):
        return branch in self.branches

    def merged_pr_for_head(self, repo, branch):
        return self.merged_heads.get(branch)

    def latest_push_gate(self, repo, branch):
        return self.push_gate

    def find_open_issue(self, repo, title):
        return self.open_issue_titles.get(title)

    def create_issue(self, repo, title, body, labels):
        self.calls.append(("create_issue", repo, title, tuple(labels)))
        return "https://x/new"

    def label_issue(self, repo, number, label):
        self.calls.append(("label", number, label))

    def comment_issue(self, repo, number, body):
        self.calls.append(("comment_issue", number, body))

    def comment_pr(self, repo, number, body):
        self.calls.append(("comment_pr", number, body))

    def pr_ready(self, repo, number):
        self.calls.append(("ready", number))

    def labels(self, repo):
        return self.label_sets.get(repo, [])

    def upsert_label(self, repo, name, color, description):
        self.calls.append(("upsert_label", repo, name))

    def named(self, kind):
        return [c for c in self.calls if c[0] == kind]


def stream(result="done", denials=(), extra=()):
    lines = list(extra) + [json.dumps({"type": "result", "subtype": "success", "result": result,
                                       "permission_denials": list(denials)})]
    return m.parse_session("\n".join(lines), 0, False)


class FakeRunner:
    def __init__(self, gh, agent_sessions, reviews=(), verify=(), missing_trailer=(), make_pr=True, sha="sha1"):
        self.gh = gh
        self.agent_sessions = list(agent_sessions)
        self.reviews = list(reviews)
        self.verify_results = list(verify)
        self.missing_trailer = list(missing_trailer)
        self.make_pr = make_pr
        self.sha = sha
        self.prompts = []

    def ensure_checkout(self, repo, checkout):
        pass

    def workspace(self, checkout, branch, default):
        self.branch = branch
        return checkout

    def cleanup(self, checkout, path):
        pass

    def session(self, command, prompt, cwd, timeout_s):
        if "PASS: <reason>" in prompt:
            return stream(self.reviews.pop(0))
        self.prompts.append(prompt)
        session = self.agent_sessions.pop(0)
        if self.make_pr and not session.denials:
            self.gh.head_prs[self.branch] = pr(50, head=self.branch, sha=self.sha)
        return session

    def verify(self, cwd, timeout_s):
        return self.verify_results.pop(0) if self.verify_results else (True, "ok")

    def head(self, cwd):
        return self.sha

    def commits_without_trailer(self, cwd, default, pattern):
        return self.missing_trailer.pop(0) if self.missing_trailer else []

    def diff(self, cwd, default, limit=60000):
        return "+change"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        (base / "checkout" / ".git").mkdir(parents=True)
        data = dict(d.DEFAULTS)
        data.update({"repos": [{"repo": REPO, "path": str(base / "checkout")}],
                     "state": str(base / "state.json"), "lock": str(base / "lock"),
                     "max_retries": 2, "review_command": d.DEFAULTS["agent_command"]})
        self.cfg = d.Config(data)
        self.gh = FakeGh()
        self.base = base

    def tearDown(self):
        self.tmp.cleanup()

    def job(self, runner, target=None):
        decisions = []
        record = d.run_job(target or issue(7), self.cfg, self.gh, runner, decisions)
        return record, decisions


class Selection(unittest.TestCase):
    def test_only_ready_unblocked_issues_without_open_linked_prs(self):
        issues = [
            issue(1),
            issue(2, labels=("ready", "blocked")),
            issue(3, labels=("p1",)),
            issue(4, linked=(90,)),
            issue(5, blockers=(1,)),
            issue(6),
            issue(8),
            issue(9),
            issue(10),
        ]
        prs = [pr(90), pr(91, body="Closes #6"), pr(92, head="agent/8-issue-8", draft=False),
               pr(93, head="agent/10-issue-10", body="Closes #10")]
        picked = [i.number for i in m.select(issues, prs, "agent/{issue}-{slug}")]
        self.assertEqual(picked, [1, 9, 10])

    def test_linked_pr_that_is_closed_does_not_block(self):
        picked = m.select([issue(4, linked=(90,))], [], "agent/{issue}-{slug}")
        self.assertEqual([i.number for i in picked], [4])

    def test_priority_then_oldest_across_repos(self):
        issues = [
            issue(1, ("ready", "p3"), "2026-01-01T00:00:00Z"),
            issue(2, ("ready",), "2025-01-01T00:00:00Z"),
            issue(3, ("ready", "p1"), "2026-06-01T00:00:00Z", repo="o/other"),
            issue(4, ("ready", "p1"), "2026-05-01T00:00:00Z"),
            issue(5, ("ready", "p2"), "2026-07-01T00:00:00Z"),
        ]
        self.assertEqual([i.number for i in m.select(issues, [], "agent/{issue}-{slug}")], [4, 3, 5, 1, 2])

    def test_branch_name(self):
        target = issue(12, title="Fix: the Login page (crashes) on iOS 18!")
        self.assertEqual(m.branch_name("agent/{issue}-{slug}", target), "agent/12-fix-the-login-page-crashes-on-ios-18")

    def test_prompt_has_the_required_lines(self):
        text = m.agent_prompt(issue(3), "agent/3-x", "review FAIL: no test")
        self.assertTrue(text.startswith("/pstack:poteto-mode\n"))
        for line in ("Verify: ./scripts/verify.sh", "'generated by poteto-mode'", "Do not merge.", "Closes #3",
                     "AI co-author trailer", "review FAIL: no test"):
            self.assertIn(line, text)


class Verdicts(unittest.TestCase):
    def test_gate_verdicts(self):
        cases = [
            (checks(verify="pass", guard="pass", approval="pass", gate="pass"), m.GateVerdict.GREEN),
            (checks(verify="pass", guard="fail", approval="pass", gate="fail"), m.GateVerdict.GUARD_ONLY),
            (checks(verify="fail", guard="fail", approval="pass", gate="fail"), m.GateVerdict.BROKEN),
            (checks(verify="pass", guard="pass", approval="fail", gate="fail"), m.GateVerdict.NEEDS_APPROVAL),
            (checks(verify="pass", guard="fail", approval="fail", gate="fail"), m.GateVerdict.NEEDS_APPROVAL),
            (checks(verify="pass", guard="fail", approval="pass", gate="fail", actionlint="fail"), m.GateVerdict.BROKEN),
            (checks(verify="pass", guard="fail", approval="pass", qa="fail", gate="fail"), m.GateVerdict.BROKEN),
            (checks(verify="pending", guard="fail", approval="pass"), m.GateVerdict.PENDING),
            (checks(verify="pass", guard="cancel", approval="pass", gate="fail"), m.GateVerdict.GUARD_ONLY),
            ([], m.GateVerdict.MISSING),
        ]
        for given, want in cases:
            self.assertEqual(m.gate_verdict(given)[0], want, given)

    def test_merge_guarded_refuses_a_base_that_is_not_the_default_branch(self):
        decision = m.merge_guarded_decision("OPEN", False, "feat/parent", "main",
                                            checks(verify="pass", guard="fail", approval="pass", gate="fail"))
        self.assertFalse(decision.allowed)
        self.assertIn("not the default branch main", decision.reasons[0])

    def test_merge_guarded_allows_guard_only_on_default_base(self):
        decision = m.merge_guarded_decision("OPEN", False, "main", "main",
                                            checks(verify="pass", guard="fail", approval="pass", gate="fail"))
        self.assertTrue(decision.allowed)


class Sessions(unittest.TestCase):
    def test_review_parsing(self):
        self.assertEqual(m.parse_review("PASS: meets all criteria"), (True, "meets all criteria"))
        self.assertEqual(m.parse_review("Thinking...\n**FAIL** - no test for empty input"), (False, "no test for empty input"))
        self.assertFalse(m.parse_review("looks good")[0])

    def test_denials_from_the_result_and_the_stream(self):
        denial = {"tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "gh pr merge 5"}}
        self.assertEqual(m.blocked_action(stream(denials=[denial]), []), "Bash: gh pr merge 5")
        system = json.dumps({"type": "system", "subtype": "permission_denied", "tool_name": "Bash",
                             "tool_input": {"command": "git push origin main"}})
        self.assertEqual(m.blocked_action(stream(extra=[system]), []), "Bash: git push origin main")

    def test_classifier_text_counts_as_blocked(self):
        line = json.dumps({"type": "user", "content": "Permission for this action was denied by the Claude Code auto mode classifier."})
        found = m.blocked_action(stream(extra=[line]), d.DEFAULTS["blocked_patterns"])
        self.assertIn("auto mode classifier", found)
        self.assertIsNone(m.blocked_action(stream(), d.DEFAULTS["blocked_patterns"]))


class Jobs(Base):
    def test_pass_on_first_attempt_marks_the_pr_ready(self):
        runner = FakeRunner(self.gh, [stream()], reviews=["PASS: all criteria met"])
        record, decisions = self.job(runner)
        self.assertEqual((record.outcome, record.attempts, record.pr), ("passed", 1, 50))
        self.assertEqual(self.gh.named("ready"), [("ready", 50)])
        self.assertEqual(self.gh.named("label"), [])
        self.assertEqual(decisions, [])

    def test_review_fail_comments_on_the_pr_and_retries(self):
        runner = FakeRunner(self.gh, [stream(), stream()], reviews=["FAIL: no test for empty input", "PASS: fixed"])
        record, _ = self.job(runner)
        self.assertEqual((record.outcome, record.attempts), ("passed", 2))
        self.assertEqual(len(self.gh.named("comment_pr")), 1)
        self.assertIn("review FAIL: no test for empty input", self.gh.named("comment_pr")[0][2])
        self.assertIn("review FAIL: no test for empty input", runner.prompts[1])

    def test_last_retry_failure_labels_blocked_with_the_reason(self):
        red = (False, "FAIL test-widget.sh")
        runner = FakeRunner(self.gh, [stream(), stream(), stream()], verify=[red, red, red])
        record, _ = self.job(runner)
        self.assertEqual((record.outcome, record.attempts), ("failed", 3))
        self.assertEqual(self.gh.named("label"), [("label", 7, "blocked")])
        self.assertIn("gave up after 3 attempts", self.gh.named("comment_issue")[0][2])
        self.assertIn("verify.sh failed", self.gh.named("comment_issue")[0][2])
        self.assertEqual(len(self.gh.named("comment_pr")), 3)
        self.assertEqual(self.gh.named("ready"), [])

    def test_blocked_action_stops_without_retry(self):
        denial = {"tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "gh secret set TOKEN"}}
        runner = FakeRunner(self.gh, [stream(denials=[denial]), stream()], reviews=["PASS: x"])
        record, decisions = self.job(runner)
        self.assertEqual((record.outcome, record.attempts), ("blocked", 1))
        self.assertEqual(len(runner.agent_sessions), 1)
        self.assertEqual(self.gh.named("label"), [("label", 7, "blocked")])
        comment = self.gh.named("comment_issue")[0][2]
        self.assertIn("gh secret set TOKEN", comment)
        self.assertIn("will not retry", comment)
        self.assertEqual(decisions[0]["kind"], "blocked_action")
        self.assertEqual(decisions[0]["action"], "Bash: gh secret set TOKEN")

    def test_commit_without_ai_trailer_fails_the_attempt(self):
        runner = FakeRunner(self.gh, [stream(), stream()], reviews=["PASS: ok"], missing_trailer=[["abc123"]])
        record, _ = self.job(runner)
        self.assertEqual((record.outcome, record.attempts), ("passed", 2))
        self.assertIn("commits without an AI co-author trailer: abc123", self.gh.named("comment_pr")[0][2])

    def test_no_local_checkout_is_skipped_without_an_attempt(self):
        self.cfg.data["repos"] = [{"repo": REPO, "path": str(self.base / "missing")}]
        record, _ = self.job(FakeRunner(self.gh, []))
        self.assertEqual((record.outcome, record.attempts), ("skipped", 0))


class RedMain(Base):
    def test_failed_push_gate_opens_one_p1_ready_issue(self):
        self.gh.push_gate = {"conclusion": "failure", "url": "https://x/run/1"}
        found = d.ensure_red_main_issue(REPO, "main", self.cfg, self.gh, False)
        self.assertEqual(found["action"], "opened")
        self.assertEqual(self.gh.named("create_issue"), [("create_issue", REPO, "main is red", ("p1", "ready"))])

    def test_existing_issue_is_not_duplicated(self):
        self.gh.push_gate = {"conclusion": "failure", "url": "https://x/run/1"}
        self.gh.open_issue_titles["main is red"] = 31
        found = d.ensure_red_main_issue(REPO, "main", self.cfg, self.gh, False)
        self.assertEqual((found["action"], found["issue"]), ("already open", 31))
        self.assertEqual(self.gh.named("create_issue"), [])

    def test_green_or_dry_run_writes_nothing(self):
        self.gh.push_gate = {"conclusion": "success", "url": "u"}
        self.assertIsNone(d.ensure_red_main_issue(REPO, "main", self.cfg, self.gh, False))
        self.gh.push_gate = {"conclusion": "failure", "url": "u"}
        self.assertEqual(d.ensure_red_main_issue(REPO, "main", self.cfg, self.gh, True)["action"], "would open")
        self.assertEqual(self.gh.named("create_issue"), [])


class State(Base):
    def test_state_lists(self):
        now = dt.datetime(2026, 12, 3, 12, tzinfo=dt.timezone.utc)
        self.gh.issues_by_repo[REPO] = [issue(1, labels=()), issue(2, labels=("blocked",))]
        self.gh.prs_by_repo[REPO] = [
            pr(10, created="2026-11-20T00:00:00Z"),
            pr(11, base="feat/gone"),
            pr(12, base="feat/done"),
            pr(13),
        ]
        self.gh.branches.add("feat/done")
        self.gh.merged_heads["feat/done"] = 9
        self.gh.checks_by_pr = {
            10: checks(verify="pass", guard="fail", approval="pass", gate="fail"),
            11: checks(verify="fail", guard="pass", approval="pass", gate="fail"),
            12: checks(verify="pass", guard="pass", approval="fail", gate="fail"),
            13: checks(verify="pass", guard="pass", approval="pass", gate="pass"),
        }
        previous = {"decisions": [{"repo": REPO, "issue": 2, "reason": "blocked: gh secret set"}]}
        state = d.build_state(self.cfg, self.gh, {REPO: self.gh.issues(REPO)}, {REPO: self.gh.open_prs(REPO)},
                              {REPO: "main"}, [], [], [], previous, [], "run", now)
        nums = lambda key: [e["number"] for e in state[key]]
        self.assertEqual([e["number"] for e in state["red_gate"]["guard_only_needs_jhonny"]], [10])
        self.assertEqual([e["number"] for e in state["red_gate"]["broken_needs_fix"]], [11])
        self.assertEqual(nums("waiting_for_approval"), [12])
        self.assertEqual(nums("stuck_over_3_days"), [10])
        self.assertEqual([(e["number"], e["base_status"]) for e in state["base_merged_or_deleted"]], [(11, "deleted"), (12, "merged")])
        self.assertEqual([e["issue"] for e in state["unlabeled_issues"]], [1])
        self.assertEqual(state["blocked"][0]["reason"], "blocked: gh secret set")
        self.assertEqual(len(state["open_prs"]), 4)

    def test_dry_run_writes_nothing(self):
        self.gh.issues_by_repo[REPO] = [issue(1)]
        state = d.dispatch(self.cfg, self.gh, FakeRunner(self.gh, []), True, False)
        self.assertEqual([q["issue"] for q in state["would_run"]], [1])
        self.assertEqual(self.gh.calls, [])
        self.assertFalse((self.base / "state.json").exists())

    def test_repo_without_gate_and_failing_repo_do_not_stop_the_run(self):
        other = "o/broken"
        self.cfg.data["repos"].append({"repo": other, "path": "/nowhere"})
        self.gh.issues_by_repo[REPO] = [issue(1)]

        def no_gate(repo, branch):
            raise d.NoGateWorkflow(repo)

        def broken_issues(repo):
            if repo == other:
                raise d.GhError("gh issue list: HTTP 502")
            return [issue(1)]

        self.gh.latest_push_gate = no_gate
        self.gh.issues = broken_issues
        state = d.dispatch(self.cfg, self.gh, FakeRunner(self.gh, []), True, False)
        self.assertEqual(state["repos_without_gate"], [REPO, other])
        self.assertEqual(state["errors"], ["gh issue list: HTTP 502"])
        self.assertEqual([q["issue"] for q in state["would_run"]], [1])

    def test_lock_allows_one_run(self):
        lock = self.base / "lock"
        with d.single_run(lock) as first:
            with d.single_run(lock) as second:
                self.assertTrue(first)
                self.assertFalse(second)


class UnapprovedBypass(Base):
    def merged(self, number, base="main", sha="h1"):
        return {"number": number, "title": f"PR {number}", "url": "u", "mergedAt": "2026-12-03T10:00:00Z",
                "mergedBy": {"login": "jesuisjony"}, "baseRefName": base, "headRefOid": sha, "author": {"login": "a"}}

    def run_state(self, oks=()):
        path = self.base / "approvals.jsonl"
        for repo, number, sha in oks:
            d.record_ok(path, repo, number, sha, "2026-12-03T09:00:00Z")
        self.cfg.data["approvals"] = str(path)
        return d.dispatch(self.cfg, self.gh, FakeRunner(self.gh, []), True, False,
                          now=dt.datetime(2026, 12, 3, 12, tzinfo=dt.timezone.utc))

    def setUp(self):
        super().setUp()
        self.gh.merged[REPO] = [self.merged(20), self.merged(21), self.merged(22), self.merged(23, base="feat/x"),
                                self.merged(24, sha="h2")]
        self.gh.checks_by_pr = {
            20: checks(verify="pass", guard="pass", approval="pass", gate="pass"),
            21: checks(verify="pass", guard="fail", approval="pass", gate="fail"),
            22: checks(verify="fail", guard="pass", approval="pass", gate="fail"),
            23: checks(verify="fail", guard="fail", approval="pass", gate="fail"),
            24: checks(verify="pass", guard="fail", approval="pass", gate="fail"),
        }

    def test_non_green_merges_to_main_without_an_ok_are_flagged(self):
        state = self.run_state()
        self.assertEqual([(e["number"], e["gate"]) for e in state["unapproved_bypass"]],
                         [(21, "guard_only"), (22, "broken"), (24, "guard_only")])
        self.assertEqual(state["unapproved_bypass"][0]["merged_by"], "jesuisjony")

    def test_an_ok_counts_only_for_the_same_head_commit(self):
        state = self.run_state(oks=[(REPO, 21, "h1"), (REPO, 24, "h1")])
        self.assertEqual([e["number"] for e in state["unapproved_bypass"]], [22, 24])

    def test_repo_without_gate_is_not_flagged(self):
        self.gh.push_gate = None
        self.gh.latest_push_gate = lambda repo, branch: (_ for _ in ()).throw(d.NoGateWorkflow(repo))
        self.assertEqual(self.run_state()["unapproved_bypass"], [])


class HostedRuns(Base):
    def limited(self):
        return m.parse_session("You've hit your session limit. Usage limit reached.", 1, False)

    def test_usage_limit_stops_the_run_without_comments_labels_or_retries(self):
        self.gh.issues_by_repo[REPO] = [issue(1), issue(2)]
        self.cfg.data["max_jobs_per_run"] = 2
        runner = FakeRunner(self.gh, [self.limited()], make_pr=False)
        state = d.dispatch(self.cfg, self.gh, runner, False, False)
        self.assertEqual([(j["issue"], j["outcome"]) for j in state["ran"]], [(1, "limited"), (2, "deferred")])
        self.assertEqual(self.gh.calls, [])

    def test_no_attempt_starts_without_room_in_the_run_budget(self):
        self.gh.issues_by_repo[REPO] = [issue(1)]
        self.cfg.data["run_budget_minutes"] = 30
        state = d.dispatch(self.cfg, self.gh, FakeRunner(self.gh, []), False, False)
        self.assertEqual(state["ran"][0]["outcome"], "deferred")
        self.assertEqual(self.gh.calls, [])

    def test_token_from_env_wins_over_the_file(self):
        tmp = Path(self.tmp.name) / "token"
        tmp.write_text("from-file")
        with unittest.mock.patch.dict("os.environ", {"GH_TOKEN": "from-env"}):
            self.assertEqual(d.scoped_env(str(tmp))["GH_TOKEN"], "from-env")
        with unittest.mock.patch.dict("os.environ", {"GH_TOKEN": ""}):
            self.assertEqual(d.scoped_env(str(tmp))["GH_TOKEN"], "from-file")

    def test_agent_token_comes_from_agent_token_or_the_named_variable(self):
        with unittest.mock.patch.dict("os.environ", {"AGENT_TOKEN": "", "CLAUDE_CODE_OAUTH_TOKEN": ""}):
            with self.assertRaises(d.MissingToken):
                d.agent_env("CLAUDE_CODE_OAUTH_TOKEN")
            self.assertEqual(d.agent_env(None), {})
        with unittest.mock.patch.dict("os.environ", {"AGENT_TOKEN": "grok", "XAI_API_KEY": ""}):
            self.assertEqual(d.agent_env("XAI_API_KEY"), {"XAI_API_KEY": "grok"})


class StatusIssue(unittest.TestCase):
    def state(self, history=3):
        return {"generated_at": "t", "mode": "run", "open_prs": [{}] * 4,
                "unapproved_bypass": [{"repo": "o/r", "number": 5, "title": "x", "url": "u", "gate": "guard_only",
                                       "failing": ["gate / guard"]}],
                "queue": [{"repo": "o/r", "issue": 7, "title": "next", "url": "u7"}],
                "decisions": [{"reason": "d"}], "history": [{"issue": i} for i in range(history)]}

    def test_body_lists_sections_and_round_trips_memory(self):
        body = status.render(self.state(), "https://run")
        self.assertIn("## Unapproved bypass (1)", body)
        self.assertIn("[r#5](u) x (gate: guard_only; failing: gate / guard)", body)
        self.assertIn("## Queue (1)", body)
        self.assertNotIn("## Blocked", body)
        self.assertEqual(status.memory(body), {"decisions": [{"reason": "d"}], "history": [{"issue": i} for i in range(3)]})

    def test_body_stays_under_the_issue_limit(self):
        big = self.state(history=100)
        big["history"] = [{"reason": "x" * 2000}] * 100
        big["queue"] = [{"repo": "o/r", "issue": i, "title": "t" * 200, "url": "u"} for i in range(500)]
        self.assertLess(len(status.render(big)), status.BODY_LIMIT)

    def test_unreadable_memory_is_empty(self):
        self.assertEqual(status.memory("no memory here"), {})
        self.assertEqual(status.memory("<!-- memory -->\n```json\n{bad\n```"), {})


class KitDrift(unittest.TestCase):
    wanted = {kit.GATE_CALLER: "uses: x@v1\n    with:\n      setup: none\n", kit.AUTOMERGE_CALLER: "uses: y@v1\n"}
    good = {kit.GATE_CALLER: "uses: x@v1\n    with:\n      setup: python\n", kit.AUTOMERGE_CALLER: "uses: y@v1\n",
            kit.GUARD_PATHS: ".github/**\n", kit.AGENTS: "# A\n\n## Verify\n\n./scripts/verify.sh\n\n## Next\n"}

    def test_matching_kit_with_its_own_setup_is_in_step(self):
        self.assertEqual(kit.drift(self.good, self.wanted), [])

    def test_each_kind_of_drift_is_named(self):
        files = dict(self.good, **{kit.GATE_CALLER: "uses: x@main\n    with:\n      setup: none\n",
                                   kit.AUTOMERGE_CALLER: None, kit.GUARD_PATHS: None,
                                   kit.AGENTS: "## Verify\n\nnpm test\n\n## Other\n./scripts/verify.sh\n"})
        problems = kit.drift(files, self.wanted)
        self.assertEqual(len(problems), 4)
        self.assertIn("differs", problems[0])

    def test_reconcile_opens_updates_and_closes_once(self):
        calls = []
        def run(problems, existing, body=""):
            return kit.reconcile("o/r", problems, lambda: existing, lambda n: body,
                                 lambda b: calls.append(("create", b)) or "url", lambda n, b: calls.append(("edit", n)),
                                 lambda n: calls.append(("close", n)), True)
        self.assertEqual(run(["p"], None), "drift; opened url")
        self.assertEqual(run(["p"], 3, kit.issue_body(["p"]) + "\n"), "drift; #3 already current")
        self.assertEqual(run(["q"], 3, kit.issue_body(["p"])), "drift; updated #3")
        self.assertEqual(run([], 3), "in step; closed #3")
        self.assertEqual(run([], None), "in step")
        self.assertEqual([c[0] for c in calls], ["create", "edit", "close"])

    def test_templates_pin_v1(self):
        wanted = kit.templates(ROOT)
        self.assertIn("gate.yml@v1", wanted[kit.GATE_CALLER])
        self.assertIn("binah-ref: v1", wanted[kit.GATE_CALLER])
        self.assertIn("automerge.yml@v1", wanted[kit.AUTOMERGE_CALLER])


class ScopedToken(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.config = self.tmp / "config.json"
        self.config.write_text(json.dumps({"repos": [], "token_file": str(self.tmp / "token"),
                                           "lock": str(self.tmp / "lock"), "state": str(self.tmp / "state.json")}))

    def test_live_run_without_a_token_refuses_and_writes_nothing(self):
        self.assertEqual(d.main(["run", "--config", str(self.config)]), 2)
        self.assertFalse((self.tmp / "state.json").exists())
        self.assertFalse((self.tmp / "lock").exists())

    def test_token_reaches_gh_and_replaces_the_git_credential_helper(self):
        (self.tmp / "token").write_text("t0ken\n")
        env = d.scoped_env(str(self.tmp / "token"))
        self.assertEqual(env["GH_TOKEN"], "t0ken")
        keys = [env[f"GIT_CONFIG_KEY_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))]
        values = [env[f"GIT_CONFIG_VALUE_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))]
        self.assertEqual(set(keys), {"credential.https://github.com.helper"})
        self.assertEqual(values, ["", "!gh auth git-credential"])


class Labels(unittest.TestCase):
    def test_plan_creates_missing_and_updates_changed_only(self):
        wanted = [{"name": "p1", "color": "b60205", "description": "Do first"},
                  {"name": "ready", "color": "0e8a16", "description": "Ready"},
                  {"name": "blocked", "color": "24292f", "description": "Waiting"}]
        existing = [{"name": "p1", "color": "B60205", "description": "Do first"},
                    {"name": "ready", "color": "ffffff", "description": "Ready"},
                    {"name": "bug", "color": "d73a4a", "description": "x"}]
        self.assertEqual([(a, l["name"]) for a, l in d.label_plan(wanted, existing)], [("update", "ready"), ("create", "blocked")])

    def test_dry_run_writes_nothing_and_apply_writes(self):
        gh = FakeGh()
        cfg = d.Config(dict(d.DEFAULTS, repos=[{"repo": REPO, "path": "/x"}]))
        d.sync_labels(cfg, gh, False)
        self.assertEqual(gh.named("upsert_label"), [])
        d.sync_labels(cfg, gh, True)
        self.assertEqual(len(gh.named("upsert_label")), 8)


if __name__ == "__main__":
    unittest.main()
