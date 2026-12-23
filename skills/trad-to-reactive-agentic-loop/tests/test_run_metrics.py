"""Tests for run_metrics.py (time and tokens per stage) and for what decision_log.py records for it.

Run from the skill folder:  python -m unittest discover -s tests   (or: python tests/test_run_metrics.py)
Every case runs the real scripts as subprocesses against a throw-away project folder with synthetic logs and transcripts.
"""
import json, os, subprocess, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

HERE = Path(__file__).resolve().parent
SCRIPTS = next(p for p in [HERE, HERE.parent / "scripts"] if (p / "run_metrics.py").exists())
METRICS, LOG = SCRIPTS / "run_metrics.py", SCRIPTS / "decision_log.py"
T0 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=timezone.utc).timestamp()


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def usage(i=1, cc=0, cr=0, out=10, cc1h=0):
    return {"input_tokens": i, "cache_creation_input_tokens": cc, "cache_read_input_tokens": cr, "output_tokens": out,
            "cache_creation": {"ephemeral_1h_input_tokens": cc1h, "ephemeral_5m_input_tokens": cc - cc1h}}


def asst(mid, t, u, model="claude-test-1"):
    return json.dumps({"type": "assistant", "timestamp": iso(t), "uuid": mid + str(t), "message": {"id": mid, "model": model, "usage": u, "content": []}})


class Metrics(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.run_ = run_of(self.root)
        self.run_.mkdir()
        self.tr = self.root / "sess.jsonl"

    def tearDown(self):
        self._t.cleanup()

    def log(self, rows):
        out = []
        for i, (dt, tool, inp, resp, extra) in enumerate(rows):
            r = {"ts": iso(T0 + dt)[:19] + "Z", "t": T0 + dt, "event": "PostToolUse", "tool": tool, "agent": "manager", "in": inp, "out": resp, "failed": False, **extra}
            if i == 0:
                r["transcript"] = str(self.tr)
            out.append(json.dumps(r))
        (self.run_ / "decision-log.jsonl").write_text("\n".join(out) + "\n", encoding="utf-8")

    def run_metrics(self, *args, end=None):
        end = iso(T0 + 3000) if end is None else end
        r = subprocess.run([sys.executable, str(METRICS), "--run-dir", str(self.run_), "--end", end, *args], capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        return r.returncode, r.stdout, r.stderr

    def standard(self):
        """Start at 0 s; merge 1 at 600; publish at 700; runtime tester returns at 1000; merge 2 at 1300; publish at 1400; tester at 1700; final audit at 1900."""
        self.log([
            (0, "Bash", {"command": "bash hook.sh t2r_tools reset-run"}, "", {}),
            (600, "mcp__servicestudio__omlMerge", {}, '{"merged": true, "message": "ok"}', {}),
            (650, "mcp__servicestudio__omlMerge", {}, '{"merged": false, "message": "rejected"}', {}),
            (700, "mcp__servicestudio__omlPublish", {}, '{"status": "success"}', {}),
            (800, "Agent", {"subagent_type": "t2r-runtime-tester"}, '{"status": "async_launched"}', {}),   # a launch closes nothing
            (1000, "Bash", {"command": "bash hook.sh t2r_tools check-runtime --results r"}, '{"verdict": "pass"}', {"t2r": ["check-runtime"]}),
            (1300, "mcp__servicestudio__omlMerge", {}, '{"merged": true}', {}),
            (1400, "mcp__servicestudio__omlPublish", {}, '{"status": "success"}', {}),
            (1700, "Bash", {"command": "bash hook.sh t2r_tools check-runtime --results r"}, '{"verdict": "pass"}', {"t2r": ["check-runtime"]}),
            (1900, "Bash", {"command": "bash hook.sh t2r_tools final-audit --units u --return r"}, '{"pass": true}', {}),
        ])

    def test_a_long_final_audit_command_still_closes_its_stage_and_end_run_stops_the_clock(self):
        long_cmd = "bash \"" + "C:/x" * 200 + "/hook.sh\" t2r_tools final-audit --units u --return r"   # shortened in the log
        self.log([
            (0, "Bash", {"command": "bash hook.sh t2r_tools reset-run"}, "", {}),
            (600, "mcp__servicestudio__omlMerge", {}, '{"merged": true}', {}),
            (900, "Bash", {"command": {"len": len(long_cmd), "sha256": "x", "head": long_cmd[:160]}}, '{"pass": true}', {"t2r": ["final-audit"]}),
            (1000, "Bash", {"command": "bash hook.sh t2r_tools end-run"}, '{"ended": true}', {"t2r": ["end-run"]}),
            (2500, "Read", {"file_path": "x"}, "", {}),
        ])
        rc, out, _ = self.run_metrics("--json")
        rep = json.loads(out)
        self.assertEqual([s["label"] for s in rep["stages"]], ["To first merge", "Final security audit", "Wrap-up and report"])
        self.assertEqual(round(rep["seconds"]), 1000)          # the audit session after end-run is not part of the run

    def test_idle_time_and_another_modules_run_are_in_no_stage(self):
        A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
        (self.run_ / "module.json").write_text(json.dumps({"key": A}))
        self.log([
            (0, "Bash", {"command": "bash hook.sh t2r_tools reset-run --module-key " + A}, "", {"t2r": ["reset-run"]}),
            (600, "mcp__servicestudio__omlMerge", {}, '{"merged": true}', {}),
            (700, "mcp__servicestudio__applyModelApiCode", {}, "{}", {}),
            (6000, "Bash", {"command": "bash hook.sh t2r_tools reset-run --module-key " + A}, "", {"t2r": ["reset-run"]}),   # back from B
            (6300, "mcp__servicestudio__applyModelApiCode", {}, "{}", {}),
            (6400, "Agent", {"subagent_type": "t2r-runtime-tester"}, '{"status": "async_launched"}', {}),
            (6500, "Bash", {"command": "node drive.js"}, "", {}),
            (7000, "mcp__servicestudio__omlMerge", {}, '{"merged": true}', {}),
        ])
        other = self.root / "t2r-runs" / B / "run"
        other.mkdir(parents=True)
        (other / "module.json").write_text(json.dumps({"key": B}))
        (other / "decision-log.jsonl").write_text("\n".join(json.dumps({"t": T0 + t, "tool": "Bash", "agent": "manager"}) for t in (3000, 3500, 4000)) + "\n")
        self.tr.write_text("\n".join([asst("a1", T0 + 650, usage(1, 0, 0, 9)), asst("b1", T0 + 3600, usage(1, 0, 0, 1000)),
                                      asst("a2", T0 + 6900, usage(1, 0, 0, 9))]) + "\n", encoding="utf-8")
        rep = json.loads(self.run_metrics("--json", end=iso(T0 + 7000))[1])
        fix = next(s for s in rep["stages"] if s["label"] == "Fixes to merge 2")
        # 600..7000 is 6400 s: 3000..4000 was B's run, 700..3000 and 4000..6000 nobody worked, so 1100 s remain
        self.assertEqual(round(fix["seconds"]), 1100)
        self.assertEqual(fix["usage"]["output_tokens"], 18)                      # B's 1000 output tokens are not in it
        self.assertEqual(round(rep["excluded"]["other"]["seconds"]), 1000)
        self.assertEqual(rep["excluded"]["other"]["usage"]["output_tokens"], 1000)
        self.assertEqual(round(rep["excluded"]["idle"]["seconds"]), 4300)
        self.assertEqual(fix["contains"], ["1 runtime-tester", "1 browser script"])
        out = self.run_metrics(end=iso(T0 + 7000))[1]
        self.assertIn("Idle, in no stage", out)
        self.assertIn("Another module's run, in no stage", out)

    def test_a_resume_after_end_run_reopens_the_run_and_the_time_between_is_in_no_stage(self):
        self.log([
            (0, "Bash", {"command": "bash hook.sh t2r_tools reset-run"}, "", {"t2r": ["reset-run"]}),
            (600, "mcp__servicestudio__omlMerge", {}, '{"merged": true}', {}),
            (700, "Bash", {"command": "bash hook.sh t2r_tools end-run"}, '{"ended": true}', {"t2r": ["end-run"]}),
            (1200, "Bash", {"command": "bash hook.sh t2r_tools reset-run --resume"}, "", {"t2r": ["reset-run"]}),
            (1300, "mcp__servicestudio__applyModelApiCode", {}, "{}", {}),
        ])
        rep = json.loads(self.run_metrics("--json", end=iso(T0 + 1400))[1])
        self.assertEqual(round(rep["seconds"]), 1400)
        last = rep["stages"][-1]
        self.assertEqual((last["label"], round(last["seconds"]), last["contains"]), ("Since the last milestone (open)", 300, ["1 apply"]))
        self.assertEqual(round(rep["excluded"]["idle"]["seconds"]), 500)       # 700..1200: the run was ended

    def test_stage_boundaries_and_times(self):
        self.standard()
        rc, out, _ = self.run_metrics("--json")
        self.assertEqual(rc, 0)
        rep = json.loads(out)
        got = [(s["label"], round(s["seconds"])) for s in rep["stages"]]
        self.assertEqual(got, [("To first merge", 600), ("Publish 1", 100), ("Runtime test 1", 300), ("Fixes to merge 2", 300), ("Publish 2", 100),
                               ("Runtime test 2", 300), ("Final security audit", 200), ("Wrap-up and report", 0)])
        self.assertEqual(round(rep["seconds"]), 3000)
        self.assertEqual(round(rep["excluded"]["idle"]["seconds"]), 1100)       # 1900..3000: no call, no message for over 15 minutes
        self.assertEqual(round(sum(s["seconds"] for s in rep["stages"]) + rep["excluded"]["idle"]["seconds"]), 3000)  # they tile the run
        self.assertEqual(rep["byKind"]["runtime"]["count"], 2)
        self.assertEqual(round(rep["byKind"]["runtime"]["seconds"]), 600)

    def test_a_subagent_call_is_not_a_manager_call(self):
        # the subagents log their own calls (decision_log.py); the stages, counts and silences stay the manager's
        self.standard()
        base = json.loads(self.run_metrics("--json")[1])
        rows = (self.run_ / "decision-log.jsonl").read_text(encoding="utf-8").splitlines()
        extra = [json.dumps({"ts": iso(T0 + dt)[:19] + "Z", "t": T0 + dt, "event": "PostToolUse", "tool": tool, "agent": "t2r-runtime-tester",
                             "agentId": "a1", "in": {}, "out": out, "failed": False})
                 for dt, tool, out in ((2200, "Bash", ""), (2300, "mcp__servicestudio__omlMerge", '{"merged": true}'))]
        (self.run_ / "decision-log.jsonl").write_text("\n".join(rows + extra) + "\n", encoding="utf-8")
        rep = json.loads(self.run_metrics("--json")[1])
        self.assertEqual([(s["label"], round(s["seconds"])) for s in rep["stages"]], [(s["label"], round(s["seconds"])) for s in base["stages"]])
        self.assertEqual(round(rep["excluded"]["idle"]["seconds"]), round(base["excluded"]["idle"]["seconds"]))

    def test_a_refused_merge_is_not_a_milestone(self):
        self.standard()
        rep = json.loads(self.run_metrics("--json")[1])
        self.assertEqual(sum(1 for s in rep["stages"] if s["kind"] in ("first_merge", "fix_merge")), 2)

    def test_tokens_are_counted_once_per_message_and_split_by_stage_and_agent(self):
        self.standard()
        lines = [
            asst("m1", T0 + 100, usage(2, 1000, 5000, 50)), asst("m1", T0 + 100.2, usage(2, 1000, 5000, 50)),  # the same message again
            asst("m2", T0 + 650, usage(1, 0, 2000, 30)),  # between merge 1 and publish 1
            asst("m3", T0 + 800, usage(1, 0, 3000, 70)),  # runtime test 1
            asst("m4", T0 + 2500, usage(1, 0, 100, 5)),  # wrap-up
            asst("m0", T0 - 50, usage(9, 9, 9, 9)),  # before the run: not counted
        ]
        self.tr.write_text("\n".join(lines) + "\n", encoding="utf-8")
        sub = self.root / "sess" / "subagents"
        sub.mkdir(parents=True)
        (sub / "agent-a1.jsonl").write_text(asst("s1", T0 + 850, usage(4, 400, 8000, 90)) + "\n", encoding="utf-8")
        (sub / "agent-a1.meta.json").write_text(json.dumps({"agentType": "t2r-runtime-tester"}), encoding="utf-8")
        rep = json.loads(self.run_metrics("--json")[1])
        by = {s["label"]: s["usage"] for s in rep["stages"]}
        self.assertEqual((by["To first merge"]["input_tokens"], by["To first merge"]["output_tokens"], by["To first merge"]["cache_read_input_tokens"]), (2, 50, 5000))
        self.assertEqual(by["Publish 1"]["all_tokens"], 1 + 2000 + 30)
        rt = by["Runtime test 1"]
        self.assertEqual(rt["all_tokens"], (1 + 3000 + 70) + (4 + 400 + 8000 + 90))
        self.assertEqual(set(rt["byAgent"]), {"manager", "t2r-runtime-tester"})
        self.assertEqual(rt["byAgent"]["t2r-runtime-tester"]["output_tokens"], 90)
        self.assertEqual(rep["total"]["calls"], 5)
        self.assertEqual(rep["total"]["all_tokens"], sum(s["usage"]["all_tokens"] for s in rep["stages"]))

    def test_the_report_is_tokens_and_time_only(self):
        self.standard()
        self.tr.write_text(asst("m1", T0 + 100, usage(10, 20, 30, 5)) + "\n", encoding="utf-8")
        rc, out, _ = self.run_metrics()
        self.assertEqual(rc, 0)
        low = out.lower()
        self.assertNotIn("$", out)
        self.assertNotIn("cost", low)
        self.assertNotIn("price", low)
        self.assertIn("| **Total** |", out)
        self.assertEqual(self.run_metrics("--prices", "x")[0], 2)  # not an option

    def test_missing_transcript_still_reports_time(self):
        self.standard()
        rc, out, _ = self.run_metrics()
        self.assertEqual(rc, 0)
        self.assertIn("To first merge", out)
        self.assertIn("no token usage could be read", out)
        self.assertIn("n/a", out)

    def test_no_log_is_an_error(self):
        rc, _, err = self.run_metrics()
        self.assertEqual(rc, 2)
        self.assertIn("no decision log", err)

    def test_a_merge_and_publish_result_logged_as_escaped_json_still_close_their_stages(self):
        # the real decision log stores the MCP result as a text block whose JSON quotes are escaped
        merged = json.dumps([{"type": "text", "text": json.dumps({"merged": True, "message": "All of the agent's changes were merged."})}])
        published = json.dumps([{"type": "text", "text": json.dumps({"status": "success", "messages": []})}])
        self.log([(0, "Bash", {"command": "bash hook.sh t2r_tools reset-run"}, "", {}),
                  (600, "mcp__servicestudio__omlMerge", {}, merged, {}),
                  (700, "mcp__servicestudio__omlPublish", {}, published, {})])
        rep = json.loads(self.run_metrics("--json")[1])
        self.assertEqual([(s["label"], round(s["seconds"])) for s in rep["stages"]][:2], [("To first merge", 600), ("Publish 1", 100)])
        self.assertIn("success", json.dumps(rep["stages"][1]))
        refused = json.dumps([{"type": "text", "text": json.dumps({"merged": False, "message": "busy"})}])
        self.log([(0, "Bash", {"command": "bash hook.sh t2r_tools reset-run"}, "", {}),
                  (600, "mcp__servicestudio__omlMerge", {}, refused, {})])
        rep = json.loads(self.run_metrics("--json")[1])
        self.assertNotIn("To first merge", [s["label"] for s in rep["stages"]])

    def test_brief_names_the_last_finished_stage_and_the_run_so_far(self):
        self.standard()
        self.tr.write_text(asst("m1", T0 + 100, usage(10, 0, 0, 5)) + "\n", encoding="utf-8")
        rc, out, _ = self.run_metrics("--brief", end=iso(T0 + 1100))
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("metrics: Runtime test 1 (judged) took 5m 00s"), out)
        self.assertIn("Run so far: 18m 20s", out)
        self.assertEqual(out.count("\n"), 1)

    def test_save_writes_metrics_json_and_the_text_comes_from_it(self):
        self.standard()
        self.run_metrics("--save")
        self.assertTrue((self.run_ / "metrics.json").is_file())
        self.assertFalse((self.run_ / "metrics.md").exists())          # one copy: the report and migration/summary.md render metrics.json
        sys.path.insert(0, str(SCRIPTS))
        import run_metrics
        self.assertIn("| **Total** |", run_metrics.saved_markdown(self.run_))

    def test_same_input_gives_the_same_report(self):
        self.standard()
        self.tr.write_text(asst("m1", T0 + 100, usage(10, 0, 0, 5)) + "\n", encoding="utf-8")
        self.assertEqual(self.run_metrics()[1], self.run_metrics()[1])

    def test_a_second_session_is_found_through_transcripts_jsonl(self):
        self.standard()
        tr2 = self.root / "sess2.jsonl"
        tr2.write_text(asst("n1", T0 + 1500, usage(7, 0, 0, 3)) + "\n", encoding="utf-8")
        (self.run_ / "transcripts.jsonl").write_text(json.dumps({"session": "b", "transcript": str(tr2), "t": T0 + 1400}) + "\n", encoding="utf-8")
        rep = json.loads(self.run_metrics("--json")[1])
        self.assertEqual(rep["total"]["all_tokens"], 10)


class DecisionLogFeedsMetrics(unittest.TestCase):
    def test_the_hook_writes_t_and_registers_each_session_once(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (run_of(root)).mkdir()
            evt = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_use_id": "a", "session_id": "s1", "transcript_path": "C:/x/s1.jsonl", "tool_input": {}, "tool_response": "ok"}
            env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
            for e in (evt, {**evt, "tool_use_id": "b"}, {**evt, "tool_use_id": "c", "agent_type": "t2r-ui-analyst", "transcript_path": "C:/x/sub.jsonl"},
                      {**evt, "tool_use_id": "d", "session_id": "s2", "transcript_path": "C:/x/s2.jsonl"}):
                self.assertEqual(subprocess.run([sys.executable, str(LOG)], input=json.dumps(e), capture_output=True, text=True, env=env).returncode, 0)
            rows = [json.loads(l) for l in (run_of(root) / "decision-log.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertTrue(all(isinstance(r["t"], float) for r in rows))
            reg = [json.loads(l) for l in (run_of(root) / "transcripts.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([(r["session"], r["transcript"]) for r in reg], [("s1", "C:/x/s1.jsonl"), ("s2", "C:/x/s2.jsonl")])


if __name__ == "__main__":
    unittest.main()
