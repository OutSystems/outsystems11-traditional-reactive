"""Tests for scripts/keep_going.py, the main agent's Stop hook: a turn may not end on a plan or a question while the run can still
fix something. Synthetic run folders in a temp dir; nothing live is called."""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
KEEP = SCRIPTS / "keep_going.py"


class KeepGoing(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.proj = Path(self._t.name) / "p"; self.run_ = run_of(self.proj); self.state = state_of(self.proj)
        self.home = Path(self._t.name) / "home"
        (self.run_ / "returns").mkdir(parents=True); self.state.mkdir()
        self.module(active=True, session="S1")
        self.spend(2)
        self.ledger([["a", "b"], ["a"]])

    def module(self, **kw):
        (self.run_ / "module.json").write_text(json.dumps({"key": "k-1", "name": "ModA", **kw}))

    def spend(self, n):
        (self.state / "gate-passes.log").write_text("".join(f"{k} {time.time() - 100:.3f}\n" for k in range(1, n + 1)))
        (self.run_ / "merges.log").write_text("m\tapplies=1\tmerged=true\n" * n)

    def ledger(self, h):
        (self.run_ / "ledger.json").write_text(json.dumps({"history": h}))

    def stop(self, message="Next I can fix the menu. Say if you want that.", **evt):
        payload = {"hook_event_name": "Stop", "session_id": "S1", "stop_hook_active": False, "last_assistant_message": message, **evt}
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.proj), "HOME": str(self.home), "USERPROFILE": str(self.home)}
        for k in ("COPILOT_HOOK_DIR", "COPILOT_CLI", "COPILOT_PROJECT_DIR"):
            env.pop(k, None)
        r = subprocess.run([sys.executable, str(KEEP)], input=json.dumps(payload) if isinstance(payload, dict) else payload,
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def test_a_plan_or_a_question_with_open_keys_and_merges_left_is_blocked(self):
        out = self.stop()
        self.assertEqual(out["decision"], "block")
        self.assertIn("1 fixable key(s) open (a)", out["reason"])
        self.assertIn("3 merge(s) are left", out["reason"])

    def test_before_the_first_merge_the_turn_does_not_end_on_a_question(self):
        # the ledger gets its first entry after pass 1: with none and no merge spent, the merge gate's reasons are still the run's work
        self.ledger([]); self.spend(0)
        out = self.stop("Decisions I need from you: 1. jQuery source ...")
        self.assertEqual(out["decision"], "block")
        self.assertIn("first merge has not happened", out["reason"])
        (self.run_ / "report.md").write_text("NOT started: the Traditional module is not open")
        self.assertIsNone(self.stop())                                # a run that never started has nothing to continue
        (self.run_ / "report.md").unlink()
        self.spend(1); self.ledger([["a"]])
        self.assertEqual(self.stop()["decision"], "block")            # after merge 1 the ledger decides
        self.ledger([[]])
        self.assertIsNone(self.stop())

    def test_outside_the_run_it_does_nothing(self):
        self.assertIsNone(self.stop(session_id="S2"))                 # another session's run
        self.assertIsNone(self.stop(agent_id="x", agent_type="t2r-logic-analyst"))   # a subagent's stop
        self.module(active=False, session="S1")
        self.assertIsNone(self.stop())                                # after end-run
        shutil.rmtree(self.run_)
        self.assertIsNone(self.stop())                                # no run

    def test_nothing_open_or_no_merge_left_lets_the_turn_end(self):
        self.ledger([["a"], []])
        self.assertIsNone(self.stop())
        self.ledger([["a"]] * 5)
        self.spend(5)                                                 # cap reached, no key closed: a stop, reported
        self.assertIsNone(self.stop())

    def test_a_key_past_its_attempt_budget_no_longer_holds_the_turn(self):
        self.spend(4)
        self.ledger([["vis:A|width", "b"], ["vis:A|width"], ["vis:A|width"], ["vis:A|width"]])   # a visible key, 4 passes > 2
        self.assertIsNone(self.stop())
        self.ledger([["b"], ["b"], ["vis:A|width"], ["vis:A|width"]])                           # 2 passes: still worked on
        self.assertIsNotNone(self.stop())

    def test_at_the_cap_of_a_segment_that_closed_a_key_it_points_to_the_automatic_segment(self):
        self.spend(5)
        self.ledger([["a", "b"], ["a", "b"], ["b", "c"], ["c"], ["c"]])   # "c" is still inside its attempt budget (3 passes)
        out = self.stop()
        self.assertIn("--follow-up --auto", out["reason"])

    def test_a_progress_stop_on_record_lets_the_turn_end(self):
        (self.state / "stops.log").write_text(f"{time.time():.3f} progress\n")
        self.assertIsNone(self.stop())

    def test_the_question_ends_the_turn_until_it_is_answered(self):
        # A message in the middle of a turn may reach the user only as narration (a real run sent its question four times as a
        # "thought"), so the run's one question is the final message of a turn, and the Stop hook lets that turn end.
        q = "I need two things before testing.\nT2R-QUESTION: the Reactive and Traditional URLs"
        self.assertIsNone(self.stop(q))
        asked = json.loads((self.state / "keep-going.json").read_text())["questionAt"]
        self.assertTrue(asked)
        self.assertIsNone(self.stop(q))                                # asked again before any answer: still the same question
        # the user answers: a prompt typed after the question, in one of the run's transcripts
        tx = self.home / ".claude" / "projects" / "p" / "s.jsonl"
        tx.parent.mkdir(parents=True)
        when = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(asked + 5))
        tx.write_text(json.dumps({"type": "user", "origin": {"kind": "human"}, "timestamp": when,
                                  "message": {"role": "user", "content": "user: tester, password: in chat"}}) + "\n")
        (self.run_ / "transcripts.jsonl").write_text(json.dumps({"transcript": str(tx)}) + "\n")
        second = self.stop(q)
        self.assertEqual(second["decision"], "block")                 # answered: asking again is not a second question
        self.assertIn("already asked", second["reason"])

    def test_a_running_agent_needs_a_waiting_line(self):
        (self.run_ / "returns" / "launch-ag1.json").write_text(json.dumps({"agentId": "ag1", "subagent_type": "t2r-logic-analyst"}))
        out = self.stop("I'll report when it finishes.")
        self.assertIn("T2R-WAITING: t2r-logic-analyst", out["reason"])
        self.assertIsNone(self.stop("T2R-WAITING: t2r-logic-analyst — then I apply its fixes and merge"))
        (self.run_ / "returns" / "t2r-logic-analyst-ag1.json").write_text("{}")   # it returned: no longer running
        self.assertEqual(self.stop("T2R-WAITING: t2r-logic-analyst")["decision"], "block")

    def test_a_stale_launch_is_not_running(self):
        lp = self.run_ / "returns" / "launch-ag2.json"
        lp.write_text(json.dumps({"agentId": "ag2", "subagent_type": "t2r-ui-analyst"}))
        old = time.time() - 3 * 3600
        os.utime(lp, (old, old))
        self.assertTrue(self.stop()["reason"].startswith("t2r run: 1 fixable key(s)"))   # not "still running"

    def test_the_loop_guard_releases_after_three_blocks_in_a_row(self):
        self.assertEqual(self.stop()["decision"], "block")
        self.assertEqual(self.stop(stop_hook_active=True)["decision"], "block")
        self.assertEqual(self.stop(stop_hook_active=True)["decision"], "block")
        self.assertIsNone(self.stop(stop_hook_active=True))
        st = json.loads((self.state / "keep-going.json").read_text())
        self.assertEqual((st["blocks"], st["released"][-1]["after"]), (0, 3))
        self.assertEqual(self.stop()["decision"], "block")            # a fresh stop starts the count again

    def test_the_message_is_read_from_the_transcript_when_the_event_has_none(self):
        tx = Path(self._t.name) / "t.jsonl"
        tx.write_text(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "text", "text": "T2R-QUESTION: which URL?"}]}}) + "\n")
        payload = {"hook_event_name": "Stop", "session_id": "S1", "stop_hook_active": False, "transcript_path": str(tx)}
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.proj), "HOME": str(self.home)}
        r = subprocess.run([sys.executable, str(KEEP)], input=json.dumps(payload), capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "")   # the run's one question ends the turn: nothing blocks it

    def transcript(self, outcomes):
        """A transcript of applyModelApiCode calls: each outcome is a guard name (refused by that PreToolUse guard) or None (ran)."""
        tx = Path(self._t.name) / "tx.jsonl"
        rows = []
        for i, o in enumerate(outcomes):
            rows.append({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": f"t{i}", "name": "mcp__servicestudio__applyModelApiCode", "input": {}}]}})
            body = (f'PreToolUse:mcp__servicestudio__applyModelApiCode hook error: [for d in "$X"; do bash "$s" {o} || exit 2; done]: '
                    f"{o}: this lambda changes behaviour (deletes something) after merge 1" if o else '{"mutatedOmlPath": "x"}')
            rows.append({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": f"t{i}", "is_error": bool(o), "content": body}]}})
        tx.write_text("".join(json.dumps(r) + "\n" for r in rows))
        return str(tx)

    def test_the_same_guard_refusing_the_last_two_mutations_lets_the_turn_end(self):
        self.assertIsNone(self.stop(transcript_path=self.transcript([None, "apply_guard", "apply_guard"])))
        self.assertEqual(self.stop(transcript_path=self.transcript([None, "apply_guard"]))["decision"], "block")   # one refusal: retry
        self.assertEqual(self.stop(transcript_path=self.transcript(["apply_guard", "apply_guard", None]))["decision"], "block")  # it got through
        self.assertEqual(self.stop(transcript_path=self.transcript(["file_guard", "apply_guard"]))["decision"], "block")   # different guards

    def test_merge_refusals_marked_work_left_are_never_a_stuck_gate(self):
        def tx(bodies):
            p = Path(self._t.name) / "tx-merge.jsonl"
            rows = []
            for i, body in enumerate(bodies):
                rows.append({"type": "assistant", "message": {"role": "assistant", "content": [
                    {"type": "tool_use", "id": f"m{i}", "name": "mcp__servicestudio__omlMerge", "input": {}}]}})
                rows.append({"type": "user", "message": {"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": f"m{i}", "is_error": True,
                     "content": f'PreToolUse:mcp__servicestudio__omlMerge hook error: [bash "$s" merge_gate || exit 2]: {body}'}]}})
            p.write_text("".join(json.dumps(r) + "\n" for r in rows))
            return str(p)
        work = "merge_gate: omlMerge blocked: [work left] returns/x.json (t2r-logic-analyst) holds 2 `error` finding(s)"
        self.assertEqual(self.stop(transcript_path=tx([work, work]))["decision"], "block")   # open findings: the manager's work
        stuck = work.replace("[work left] ", "")
        self.assertIsNone(self.stop(transcript_path=tx([stuck, stuck])))                      # the same refusal unmarked, twice: stuck

    def prompt_transcript(self, text):
        p = Path(self._t.name) / "tx-prompt.jsonl"
        p.write_text(json.dumps({"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": text}}) + "\n")
        return str(p)

    def test_only_an_order_to_stop_disables_the_hook(self):
        self.assertIsNone(self.stop(transcript_path=self.prompt_transcript("stop")))
        self.assertIsNone(self.stop(transcript_path=self.prompt_transcript("Please pause the run now")))
        for keep in ["Run it unattended and don't stop to ask me anything", "wait for the tests before you report",
                     "Fix the open findings, merge, publish and run the runtime test; if the login fails, stop and report"]:
            out = self.stop(transcript_path=self.prompt_transcript(keep))
            self.assertEqual((out or {}).get("decision"), "block", keep)

    def test_bad_input_never_blocks(self):
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.proj)}
        r = subprocess.run([sys.executable, str(KEEP)], input="not json", capture_output=True, text=True, env=env)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ""))

    def test_hook_sh_runs_it(self):
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("no bash")
        payload = json.dumps({"hook_event_name": "Stop", "session_id": "S1", "last_assistant_message": "Shall I proceed?"})
        r = subprocess.run([bash, str(SCRIPTS / "hook.sh"), "keep_going"], input=payload, capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.proj), "HOME": str(self.home)})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["decision"], "block")

    def test_it_is_wired_in_the_frontmatter(self):
        fm = (HERE.parent / "SKILL.md").read_text(encoding="utf-8").split("\n---", 1)[0]
        stop = fm.split("\n  Stop:\n", 1)[1]
        self.assertIn('bash "$s" keep_going || exit 0', stop)


class Halt(unittest.TestCase):
    """is_halt: the user's newest prompt turns the Stop hook off only when it is an order to stop now."""
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SCRIPTS))
        import keep_going
        cls.kg = keep_going

    def test_orders_to_stop(self):
        for p in ["stop", "Stop!", "STOP.", "please stop now", "pause the run", "hold on", "Hold off for now", "halt", "wait.",
                  "Wait a moment", "ok, stop here", "can you stop here", "Stop. I want to look at the merged module myself before you "
                  "change anything else, I will tell you when to go on"]:
            self.assertTrue(self.kg.is_halt(p), p)

    def test_mentions_that_are_no_order(self):
        for p in ["don't stop to ask me", "Do not stop until the report is written", "never stop for questions", "no need to wait for me",
                  "continue without stopping", "wait for the tests", "Wait until the publish is done, then test", "go on and don't pause",
                  "why did it stop?", "stop asking me questions and keep going", "stop when the tests pass", "", "keep going",
                  "Fix the open findings, merge, publish and run the runtime test; if the login fails, stop and report",
                  "I don’t want you to stop", "no need to wait for my answer", "don't stop to ask me the question"]:
            self.assertFalse(self.kg.is_halt(p), p)

    def test_asking_the_agent_to_wait_for_the_answer_is_a_stop(self):
        # the user's words in a real run, typed while the agent worked: the Stop hook kept the turn going twice
        for p in ["You're posting the question as a thought, but not stopping to ask the question and waiting for my answer",
                  "stop and ask me the question", "wait for my answer", "actually ask the question"]:
            self.assertTrue(self.kg.is_halt(p), p)

    def test_a_message_typed_while_the_agent_works_is_the_newest_prompt(self):
        import t2r_extra
        att = {"type": "attachment", "timestamp": "2026-12-18T13:27:27.290Z", "attachment": {
            "type": "queued_command", "prompt": "wait for my answer", "origin": {"kind": "human"}}}
        self.assertEqual(t2r_extra._entry_text(att, False), ("human", "wait for my answer"))
        self.assertIsNone(t2r_extra._entry_text({**att, "attachment": {**att["attachment"], "origin": {"kind": "peer"}}}, False))


if __name__ == "__main__":
    unittest.main()
