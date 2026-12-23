"""Tests for the checks that turn SKILL.md lines into scripts: the apply guard (disabled nodes, trigger reads, the dumper route),
run_log saving read-only results and dropping the session token, the decision log's metrics line at a milestone, the file
guard's interpreter rule, child `.Named(` calls in the gate, the bulk dump variants, check-analyst's behavioural-edit rule,
build-packets' knownOpen and packet archive, final-audit's saved output and end-run's report check.

Run from the skill folder:  python -m unittest discover -s tests
Every case runs the real scripts as subprocesses against a throw-away project folder.
"""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)
PRINTER = "// @@NODES-PRINTER@@"   # the shared node printer of the UI dump templates

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
SKILL_DIR = HERE.parent
GUARD, LOG, DLOG, FGUARD, TOOL = (SCRIPTS / n for n in ("apply_guard.py", "run_log.py", "decision_log.py", "file_guard.py", "t2r_tools.py"))
APPLY = "mcp__servicestudio__applyModelApiCode"
SAVED = {"exceptionMessage": "", "mutatedOmlPath": "C:/tmp/abc-out.oml", "validationMessages": []}


def py(script, root, evt=None, args=()):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
    if Path(script).name == "t2r_tools.py":
        env["T2R_RUN_CONTROL"] = "1"   # what hook.sh's run_control route sets: reset-run and end-run refuse without it
    r = subprocess.run([sys.executable, str(script), *map(str, args)], input=json.dumps(evt) if evt is not None else "",
                       capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def tool(root, *args):
    rc, out, err = py(TOOL, root, None, args)
    try:
        body = json.loads(out) if out else None
    except ValueError:
        body = out
    return rc, body, err


def apply_evt(code, module="S", session=None):
    e = {"hook_event_name": "PreToolUse", "tool_name": APPLY, "tool_input": {"sessionToken": "t", "input": {"eSpaceName": module, "code": code}}}
    if session:
        e["session_id"] = session
    return e


class Project(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.run_ = run_of(self.root)
        self.run_.mkdir()

    def tearDown(self):
        self._t.cleanup()

    def log_rows(self, *rows):
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps({"agent": "manager", "t": time.time(), "ts": "x", **r}) + "\n")


class ApplyGuard(Project):
    MECH = {"tool": "Read", "in": {"file_path": "C:\\s\\reference\\model-api-mechanics.md"}}
    PROC = {"tool": "Read", "in": {"file_path": "/s/reference/manager-procedures.md", "offset": 10}}
    RECIPES = {"tool": "Read", "in": {"file_path": "/s/reference/widget-recipes.md"}}

    def setUp(self):
        super().setUp()
        # the run's one question was prepared and had nothing to ask, so the agent-launch checks below are the ones under test
        # (the question itself: test_nothing_to_ask_or_already_added_never_holds_a_round and tests/test_enforced_steps.py)
        (self.run_ / "startup-question.json").write_text(json.dumps({"ask": False, "items": []}))

    def guard(self, evt):
        return py(GUARD, self.root, evt)

    def test_the_first_apply_waits_for_the_mechanics_read(self):
        rc, _, err = self.guard(apply_evt('eSpace => { throw new Exception("x"); }'))
        self.assertEqual(rc, 2)
        self.assertIn("model-api-mechanics.md", err)
        self.log_rows(self.MECH)
        self.assertEqual(self.guard(apply_evt('eSpace => { throw new Exception("x"); }'))[0], 0)

    def test_a_read_for_another_run_of_the_same_session_counts(self):
        other = self.root / "t2r-runs" / "Producer_11111111" / "run"; other.mkdir(parents=True)
        row = lambda session: json.dumps({"agent": "manager", "ts": "x", "session": session, **self.MECH}) + "\n"
        (other / "decision-log.jsonl").write_text(row("another-session"))
        evt = {**apply_evt('eSpace => { throw new Exception("x"); }'), "session_id": "S-1"}
        self.assertEqual(self.guard(evt)[0], 2)                  # read in another session: no longer in the manager's context
        (other / "decision-log.jsonl").write_text(row("S-1"))
        self.assertEqual(self.guard(evt)[0], 0)                  # the producer's run of this session read it

    def test_a_style_block_waits_for_a_css_trial_of_the_newest_candidate(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        import style_block
        self.log_rows(self.MECH, self.PROC, self.RECIPES)
        code = style_block.build("T2RStyles", [("Common", "LayoutTopMenu")], ".popup-dialog { max-width: 640px; }")
        # no UI-fidelity CSS in the run (a producer run, or rules moved from a Traditional stylesheet): nothing to try, it goes in
        self.assertEqual(self.guard(apply_evt(code))[0], 0)
        (self.run_ / "returns").mkdir(exist_ok=True)
        (self.run_ / "returns" / "t2r-ui-fidelity-analyst-f1.json").write_text(json.dumps({"agentType": "t2r-ui-fidelity-analyst", "findings": [
            {"kind": "parity", "unit": "Popup", "proposedEdit": {"css": ".popup-dialog { max-width: 640px; }"}}]}))
        rc, _, err = self.guard(apply_evt(code))
        self.assertEqual(rc, 2)
        self.assertIn("[work left]", err)                       # no candidate: the analyst's CSS was never tried in the page
        self.assertIn("collect-css", err)
        td = self.run_ / "trial"; td.mkdir()
        (td / "candidate-1.css").write_text(".popup-dialog { max-width: 640px; }")
        rc, _, err = self.guard(apply_evt(code))
        self.assertEqual(rc, 2)
        self.assertIn("candidate-1.css was not tried", err)
        (td / "tried.jsonl").write_text(json.dumps({"at": time.time() + 1, "sha256": "x"}) + "\n")
        self.assertEqual(self.guard(apply_evt(code))[0], 0)      # tried since: it goes in
        self.assertEqual(self.guard(apply_evt('eSpace => { throw new Exception("x"); }'))[0], 0)   # any other lambda is not held

    def test_a_subagent_read_does_not_count(self):
        self.log_rows({**self.MECH, "agent": "t2r-logic-analyst"})
        self.assertEqual(self.guard(apply_evt("eSpace => { }"))[0], 2)

    def test_a_delete_waits_for_the_procedures_read(self):
        self.log_rows(self.MECH)
        code = 'eSpace => { eSpace.ServerActions.Named("A").Nodes.First().Delete(); }'
        rc, _, err = self.guard(apply_evt(code))
        self.assertEqual(rc, 2)
        self.assertIn("manager-procedures.md", err)
        self.log_rows(self.PROC)
        self.assertEqual(self.guard(apply_evt(code))[0], 0)

    def test_a_widget_lambda_waits_for_the_recipes_read_a_probe_included(self):
        # a real run never read widget-recipes.md: eight probes failed on names it lists as not existing, and the user was told a
        # Dropdown had no empty option although its recipe sets one
        self.log_rows(self.MECH)
        probe = 'eSpace => { var b = eSpace.MobileFlows.SelectMany(f => f.Nodes).OfType<IMobileBlock>().First(); throw new Exception("PROBE:" + b.Placeholders.Count()); }'
        rc, _, err = self.guard(apply_evt(probe))
        self.assertEqual(rc, 2)
        self.assertIn("widget-recipes.md", err)
        self.assertEqual(self.guard(apply_evt('eSpace => { throw new Exception("x"); }'))[0], 0)   # no widget work: not held
        self.log_rows({"tool": "Read", "in": {"file_path": "C:\\s\\reference\\widget-recipes.md"}})
        self.assertEqual(self.guard(apply_evt(probe))[0], 0)

    def test_after_the_first_apply_only_deletes_need_a_read(self):
        (self.run_ / "applies").mkdir()
        (self.run_ / "applies" / "1.json").write_text("{}")
        self.assertEqual(self.guard(apply_evt("eSpace => { }"))[0], 0)

    def test_disabling_a_node_is_blocked(self):
        self.log_rows(self.MECH, self.PROC)
        for code in ('eSpace => { n.IsDisabled = true; }', 'eSpace => { n . IsDisabled=true; }'):
            with self.subTest(code=code):
                rc, _, err = self.guard(apply_evt(code))
                self.assertEqual(rc, 2)
                self.assertIn("NodesNotShownInESpaceTree", err)
        self.assertEqual(self.guard(apply_evt('eSpace => { n.IsDisabled = false; }'))[0], 0)

    # an apply that only rewords a converter comment and switches its reminder off
    COMMENT_ONLY = ('eSpace => { var ca = eSpace.ClientActions.Named("GetApplicationName"); int m = 0; '
                    'foreach (var c in ca.GetAllDescendantsOfType<OutSystems.Model.Logic.Nodes.ICommentNode>().ToList()) { '
                    'if (c.Text != null && c.Text.Contains("Mock of server function")) { c.Text = "The name is fixed at conversion."; '
                    'c.IsReminder = false; m++; } } if (m == 0) { throw new Exception("none"); } }')

    def test_an_apply_that_only_edits_comments_is_blocked(self):
        self.log_rows(self.MECH, self.PROC, self.RECIPES)
        rc, _, err = self.guard(apply_evt(self.COMMENT_ONLY))
        self.assertEqual(rc, 2)
        self.assertIn("comment nodes", err)
        self.assertIn("left: <unit>", err)
        # the Text alone, or the reminder flag alone, is the same edit
        for code in (self.COMMENT_ONLY.replace("c.IsReminder = false; ", ""), self.COMMENT_ONLY.replace('c.Text = "The name is fixed at conversion."; ', "")):
            with self.subTest(code=code[-120:]):
                self.assertEqual(self.guard(apply_evt(code))[0], 2)

    def test_a_comment_edit_that_comes_with_a_real_change_is_not_blocked(self):
        self.log_rows(self.MECH, self.PROC, self.RECIPES)
        real = ('eSpace => { var blk = eSpace.MobileFlows.Named("Common").Nodes.OfType<IMobileBlock>().Named("ApplicationTitle"); '
                'foreach (var lk in blk.GetAllDescendantsOfType<ILink>()) { lk.OnClick.Arguments.First().SetValue("GetOwnerURLPath()"); } '
                'foreach (var c in eSpace.ClientActions.Named("GetEntryURL").GetAllDescendantsOfType<ICommentNode>()) { c.Text = "Not used"; } }')
        self.assertEqual(self.guard(apply_evt(real))[0], 0)

    def test_a_text_set_on_a_widget_is_no_comment_edit_because_a_filter_mentions_comment_nodes(self):
        # the guard must see that the object whose Text is set is a comment node, not only that ICommentNode is named somewhere
        self.log_rows(self.MECH, self.PROC, self.RECIPES)
        widget = ('eSpace => { var s = eSpace.MobileFlows.Named("Common").Nodes.OfType<IMobileScreen>().Named("Home"); '
                  'foreach (var w in s.GetAllDescendantsOfType<ITextWidget>().Where(x => !(x is ICommentNode))) { w.Text = "Hello"; } }')
        self.assertEqual(self.guard(apply_evt(widget))[0], 0)

    def test_the_comment_edit_is_blocked_whichever_way_the_comment_nodes_are_reached(self):
        self.log_rows(self.MECH, self.PROC)
        for label, code in {
                "ForEach": 'eSpace => { eSpace.ClientActions.Named("A").GetAllDescendantsOfType<ICommentNode>().ToList().ForEach(c => c.IsReminder = false); }',
                "OfType": 'eSpace => { foreach (var c in eSpace.ServerActions.Named("A").Nodes.OfType<ICommentNode>()) { c.Text = "x"; } }',
                "is-pattern": 'eSpace => { foreach (var n in eSpace.ServerActions.Named("A").Nodes) { if (n is ICommentNode cn) { cn.Text = "x"; } } }'}.items():
            with self.subTest(label):
                self.assertEqual(self.guard(apply_evt(code))[0], 2)
        # a comment node that is created is a change too
        self.assertEqual(self.guard(apply_evt('eSpace => { var a = eSpace.ClientActions.Named("A"); var c = a.CreateNode<ICommentNode>(); c.Text = "x"; }'))[0], 0)

    # a security proposal can set an attribute the entity does not have (`Owner.Id` where the table is keyed by user and item), and a solver can
    # rebind to a block the referenced module does not have (`CardSectioned` where OutSystemsUI has Card). Nothing the analysts were given said so.
    FACTS = {"modules": {"OutSystemsUI": {"entities": {}, "blocks": ["Card", "Tabs"], "clientActions": []},
                         "(local)": {"entities": {"Owner": {"UserId": "User Identifier", "ItemId": "Item Identifier"},
                                                  "Category": {"Id": "Integer", "Label": "Text"}}, "blocks": [], "clientActions": []}}}
    CARD = ('eSpace => { var osui = eSpace.References.Named("OutSystemsUI"); '
            'var b = osui.GetAllDescendantsOfType<IMobileBlockSignature>().First(x => x.Name == "%s"); }')
    ATTR = 'eSpace => { var a = eSpace.ServerActions.Named("S"); a.Nodes.OfType<IAssignNode>().First().Assignments.First().SetValue("%s"); }'

    def with_facts(self):
        (self.run_ / "facts.json").write_text(json.dumps(self.FACTS))
        self.log_rows(self.MECH, self.PROC, self.RECIPES)

    def test_a_block_a_reference_does_not_have_is_blocked_and_one_it_has_is_not(self):
        self.with_facts()
        rc, _, err = self.guard(apply_evt(self.CARD % "CardSectioned"))
        self.assertEqual(rc, 2)
        self.assertIn("OutSystemsUI has no unit or entity named 'CardSectioned'", err)
        self.assertIn("Card, Tabs", err)
        self.assertEqual(self.guard(apply_evt(self.CARD % "Card"))[0], 0)

    def test_an_attribute_an_entity_does_not_have_is_blocked_and_one_it_has_is_not(self):
        self.with_facts()
        rc, _, err = self.guard(apply_evt(self.ATTR % "GetX.List.Current.Owner.Id"))
        self.assertEqual(rc, 2)
        self.assertIn("entity Owner has no attribute 'Id'", err)
        self.assertIn("ItemId, UserId", err)
        for ok in ("GetX.List.Current.Owner.UserId", "Owner.ItemId = ItemId", "Entities.Category.First", "Category.Label",
                   "Unknown.Id", "Site.Name"):
            with self.subTest(ok):
                self.assertEqual(self.guard(apply_evt(self.ATTR % ok))[0], 0)

    def test_the_names_check_waits_for_facts_and_can_be_waived(self):
        self.log_rows(self.MECH, self.PROC, self.RECIPES)
        self.assertEqual(self.guard(apply_evt(self.CARD % "CardSectioned"))[0], 0)   # no facts.json: nothing to check against
        (self.run_ / "facts.json").write_text(json.dumps(self.FACTS))
        waived = "// t2r:names-ok this apply creates the block\n" + self.CARD % "CardSectioned"
        self.assertEqual(self.guard(apply_evt(waived))[0], 0)
        read_only = 'eSpace => { var osui = eSpace.References.Named("OutSystemsUI"); var b = osui.Blocks.First(x => x.Name == "CardSectioned"); throw new Exception("x"); }'
        self.assertEqual(self.guard(apply_evt(read_only))[0], 0)   # a read is not an edit

    def test_gen_facts_and_facts_from_read_make_the_file_the_guard_reads(self):
        c, code, err = tool(self.root, "gen-facts", "--print")
        self.assertEqual(c, 0, err)
        self.assertIn('o.Add("ENT " + r.Name', code)
        self.assertIn("IMobileBlockSignature", code)
        read = self.run_ / "reads-1.txt"
        read.write_text(json.dumps({"exceptionMessage": "ENT (System) User Id:User Identifier, Name:Text, Password:Text\n"
                                                         "BLK OutSystemsUI Card\nBLK OutSystemsUI Tabs\nCACT (System) ListAppend\nENT (local) Owner UserId:User Identifier"}))
        out = self.run_ / "facts.json"
        c, r, err = tool(self.root, "facts-from-read", "--result", read, "--out", out)
        self.assertEqual(c, 0, err)
        facts = json.loads(out.read_text())["modules"]
        self.assertEqual(facts["(System)"]["entities"]["User"], {"Id": "User Identifier", "Name": "Text", "Password": "Text"})
        self.assertEqual(facts["OutSystemsUI"]["blocks"], ["Card", "Tabs"])
        self.assertEqual(facts["(System)"]["clientActions"], ["ListAppend"])
        read.write_text(json.dumps({"exceptionMessage": "T2R-READ: nothing found"}))
        self.assertNotEqual(tool(self.root, "facts-from-read", "--result", read, "--out", out)[0], 0)

    def test_names_exist_says_the_same_on_the_command_line(self):
        facts = self.run_ / "facts.json"
        facts.write_text(json.dumps(self.FACTS))
        c, r, _ = tool(self.root, "names-exist", "--facts", facts, "--code", self.CARD % "CardSectioned")
        self.assertEqual((c, r["ok"]), (1, False))
        c, r, _ = tool(self.root, "names-exist", "--facts", facts, "--code", self.CARD % "Card")
        self.assertEqual((c, r), (0, {"problems": [], "ok": True}))

    def test_a_name_looked_up_in_a_collection_facts_does_not_list_is_not_checked(self):
        # facts.json holds blocks, client actions and entities: a server action, theme, structure or a parameter of a block is none of them
        facts = self.run_ / "facts.json"
        facts.write_text(json.dumps(self.FACTS))
        var = 'eSpace => { var osui = eSpace.References.Named("OutSystemsUI"); var x = osui.%s; }'
        for ok in ('ServerActions.Named("DoThing")', 'Themes.Named("OutSystemsUI")', 'Structures.Named("Anything")',
                   'Blocks.Named("Card").Parameters.Named("Anything")', 'Blocks.Named("Card")'):
            with self.subTest(ok):
                c, r, _ = tool(self.root, "names-exist", "--facts", facts, "--code", var % ok)
                self.assertEqual((c, r["problems"]), (0, []))
        for bad, name in (('Blocks.Named("CardSectioned")', "CardSectioned"), ('Entities.Named("Nope")', "Nope"),
                          ('ClientActions.First(a => a.Name == "Nope")', "Nope")):
            with self.subTest(bad):
                c, r, _ = tool(self.root, "names-exist", "--facts", facts, "--code", var % bad)
                self.assertEqual(c, 1)
                self.assertIn(name, r["problems"][0])

    def test_facts_from_read_takes_a_result_saved_as_text_blocks_or_a_string(self):
        text = "BLK OutSystemsUI Card\nBLK OutSystemsUI Tabs"
        for label, payload in (("blocks", [{"type": "text", "text": text}]), ("string", text)):
            with self.subTest(label):
                read = self.run_ / f"reads-{label}.txt"
                read.write_text(json.dumps(payload))
                out = self.run_ / f"facts-{label}.json"
                c, r, err = tool(self.root, "facts-from-read", "--result", read, "--out", out)
                self.assertEqual(c, 0, err)
                self.assertEqual(json.loads(out.read_text())["modules"]["OutSystemsUI"]["blocks"], ["Card", "Tabs"])

    def test_an_apply_from_a_session_that_does_not_own_the_run_is_blocked(self):
        (self.run_ / "module.json").write_text(json.dumps({"active": True, "session": "A", "name": "S"}))
        rc, _, err = self.guard(apply_evt("eSpace => { }", module="S", session="B"))
        self.assertEqual(rc, 2)
        self.assertIn("reset-run --resume", err)
        self.log_rows(self.MECH)
        self.assertEqual(self.guard(apply_evt("eSpace => { }", module="Other", session="B"))[0], 0)

    def test_nothing_is_checked_outside_an_active_run(self):
        (self.run_ / "module.json").write_text(json.dumps({"active": False}))
        self.assertEqual(self.guard(apply_evt("eSpace => { n.IsDisabled = true; }"))[0], 0)

    def test_an_agent_dispatch_never_names_a_model(self):
        # the model the user picked for the conversion runs every t2r agent, under any runtime, in a run or not
        for active in (True, False):
            (self.run_ / "module.json").write_text(json.dumps({"active": active}))
            for typ in ("t2r-security-analyst", "trad-to-reactive:t2r-runtime-tester"):
                with self.subTest(active=active, typ=typ):
                    rc, _, err = self.guard({"tool_name": "Agent", "tool_input": {"subagent_type": typ, "prompt": "x", "model": "opus"}})
                    self.assertEqual(rc, 2)
                    self.assertIn("session's model", err)
        rc = self.guard({"tool_name": "Agent", "tool_input": {"subagent_type": "general-purpose", "prompt": "x", "model": "opus"}})[0]
        self.assertEqual(rc, 0)   # not a t2r agent: not the skill's to decide
        rc = self.guard({"tool_name": "Agent", "tool_input": {"subagent_type": "t2r-security-analyst", "prompt": "x", "model": "inherit"}})[0]
        self.assertEqual(rc, 0)

    def dumper(self, entries, extra=""):
        lst = self.run_ / "dump-list.json"
        lst.write_text(json.dumps(entries))
        prompt = f"eSpaceName: S\nsessionToken: t\nlist: {lst}\nout: {self.run_ / 'dumps'}\nbatch 1{extra}"
        return self.guard({"tool_name": "Agent", "tool_input": {"subagent_type": "t2r-unit-dumper", "prompt": prompt}})

    def test_the_dumper_is_blocked_for_units_with_a_bulk_read(self):
        for kind in ("server", "block", "client", "screen"):
            with self.subTest(kind=kind):
                rc, _, err = self.dumper([{"kind": kind, "name": "U1"}])
                self.assertEqual(rc, 2)
                self.assertIn("gen-dump", err)

    def test_the_dumper_runs_with_a_logged_fallback(self):
        self.assertEqual(self.dumper([{"kind": "screen", "name": "Home"}], "\nT2R-DUMPER-FALLBACK: CS1061 on IMobileScreen")[0], 0)

    def launch(self, typ, transcript=None):
        evt = {"tool_name": "Agent", "tool_input": {"subagent_type": typ, "prompt": "T2R-PASS: behaviour\nscreens: A"}}
        if transcript is not None:
            evt["transcript_path"] = str(transcript)
        return self.guard(evt)

    def test_no_round_after_the_survey_starts_before_the_references_were_asked_for(self):
        (self.run_ / "missing-refs.json").write_text(json.dumps({"ask": "References to add in Service Studio: OutSystemsUI: Carousel"}))
        tr = self.root / "t.jsonl"
        quoted = {"type": "user", "message": {"role": "user", "content": "the skill says: send a line T2R-QUESTION: ..."}}
        tr.write_text(json.dumps(quoted) + "\n")
        for typ in ("t2r-logic-analyst", "t2r-solver", "t2r-runtime-tester"):
            rc, _, err = self.launch(typ, tr)
            self.assertEqual(rc, 2, typ)
            self.assertIn("T2R-QUESTION", err)
        self.assertEqual(self.launch("t2r-unit-dumper", tr)[0], 0)          # the survey's dumps go first
        asked = {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "text", "text": "T2R-QUESTION: three things only you can provide.\n1. References: OutSystemsUI"}]}}
        with open(tr, "a", encoding="utf-8") as f:
            f.write(json.dumps(asked) + "\n")
        self.assertEqual(self.launch("t2r-logic-analyst", tr)[0], 0)        # asked: the run goes on without the answer

    def test_the_question_line_may_start_a_later_text_block(self):
        (self.run_ / "missing-refs.json").write_text(json.dumps({"ask": "OutSystemsUI: Carousel"}))
        tr = self.root / "t.jsonl"
        tr.write_text(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "text", "text": "Survey done."}, {"type": "text", "text": "T2R-QUESTION: the references."}]}}) + "\n")
        self.assertEqual(self.launch("t2r-logic-analyst", tr)[0], 0)

    def test_nothing_to_ask_or_already_added_never_holds_a_round(self):
        (self.run_ / "startup-question.json").unlink()
        rc, _, err = self.launch("t2r-logic-analyst")                       # the question was never prepared: a round waits
        self.assertEqual(rc, 2)
        self.assertIn("startup-question", err)
        (self.run_ / "missing-refs.json").write_text(json.dumps({"ask": None}))
        (self.run_ / "startup-question.json").write_text(json.dumps({"ask": False, "items": []}))
        self.assertEqual(self.launch("t2r-logic-analyst")[0], 0)            # prepared, nothing to ask
        (self.run_ / "missing-refs.json").write_text(json.dumps({"ask": "OutSystemsUI: Carousel", "resolvedAt": "2026-12-10T22:20:00Z"}))
        self.assertEqual(self.launch("t2r-logic-analyst")[0], 0)

    def launch_tester(self, line):
        return self.guard({"tool_name": "Agent", "tool_input": {"subagent_type": "t2r-runtime-tester", "prompt": f"Pass 3\n{line}\nscreens: A"}})

    def passed_once(self):
        (self.run_ / "runtime-check.json").write_text(json.dumps({"passes": [{"at": 1, "keys": [], "mode": "behaviour"}]}))

    def scope(self, mode, at=None):
        (self.run_ / "runtime-scope.json").write_text(json.dumps({"mode": mode, "screens": ["A"], "at": at if at is not None else time.time() + 5}))

    def test_a_tester_call_says_which_pass_it_is(self):
        rc, _, err = self.launch_tester("")
        self.assertEqual(rc, 2)
        self.assertIn("T2R-PASS", err)
        self.assertEqual(self.launch_tester("T2R-PASS: behaviour")[0], 0)                 # the first pass needs no scope
        self.assertEqual(self.launch_tester("T2R-PASS: visual\nT2R-PASS: behaviour")[0], 2)

    def test_after_the_first_pass_the_scope_decides_and_must_follow_the_last_apply(self):
        self.passed_once()
        rc, _, err = self.launch_tester("T2R-PASS: behaviour")
        self.assertEqual(rc, 2)
        self.assertIn("runtime-scope", err)
        (self.run_ / "last-apply").write_text("x")
        self.scope("behaviour", at=time.time() - 3600)                             # taken before the last apply
        self.assertEqual(self.launch_tester("T2R-PASS: behaviour")[0], 2)
        self.scope("behaviour")
        self.assertEqual(self.launch_tester("T2R-PASS: behaviour")[0], 0)
        rc, _, err = self.launch_tester("T2R-PASS: visual")                              # a behaviour change is never a visual pass
        self.assertEqual(rc, 2)
        self.assertIn("full checks", err)

    def test_a_style_only_scope_is_a_visual_pass_unless_a_checkpoint_says_so(self):
        self.passed_once()
        self.scope("visual")
        self.assertEqual(self.launch_tester("T2R-PASS: visual")[0], 0)
        rc, _, err = self.launch_tester("T2R-PASS: behaviour")
        self.assertEqual(rc, 2)
        self.assertIn("checkpoint", err)
        self.assertEqual(self.launch_tester("T2R-PASS: behaviour checkpoint")[0], 0)

    def test_a_css_trial_or_a_probe_goes_at_any_time(self):
        self.passed_once()
        for line in ("T2R-PASS: css-trial", "T2R-PASS: probe"):
            self.assertEqual(self.launch_tester(line)[0], 0, line)

    def test_other_agents_are_not_checked(self):
        rc = self.guard({"tool_name": "Agent", "tool_input": {"subagent_type": "t2r-security-analyst", "prompt": "x"}})[0]
        self.assertEqual(rc, 0)


class RunLogReads(Project):
    def post(self, tool_input, response, module_json=None):
        if module_json:
            (self.run_ / "module.json").write_text(json.dumps(module_json))
        return py(LOG, self.root, {"tool_name": APPLY, "tool_input": tool_input, "tool_response": response})

    def test_a_read_only_result_is_saved_for_split_bulk(self):
        rc, out, err = self.post({"input": {"eSpaceName": "S"}}, {"mutatedOmlPath": "", "exceptionMessage": "### A\nN0 Start ->1"})
        self.assertEqual(rc, 0, err)
        saved = self.run_ / "reads" / "1.txt"
        self.assertEqual(json.loads(saved.read_text())["exceptionMessage"], "### A\nN0 Start ->1")
        self.assertIn(str(saved), json.loads(out)["hookSpecificOutput"]["additionalContext"])
        self.assertFalse((self.run_ / "applies").exists())
        c, r, _ = tool(self.root, "split-bulk", "--result", saved, "--out-dir", self.root / "d")
        self.assertEqual((c, r["units"]), (0, 1))

    def test_a_read_of_the_other_module_is_saved_too(self):
        rc, _, _ = self.post({"input": {"eSpaceName": "Trad"}}, {"mutatedOmlPath": "", "exceptionMessage": "### B"},
                             module_json={"name": "React"})
        self.assertEqual(rc, 0)
        self.assertTrue((self.run_ / "reads" / "1.txt").exists())

    def test_the_session_token_is_not_written_to_applies(self):
        tok = "00000000-aaaa-bbbb-cccc-111111111111"
        self.assertEqual(self.post({"sessionToken": tok, "input": {"eSpaceName": "S", "code": "eSpace => { }"}}, SAVED)[0], 0)
        text = (self.run_ / "applies" / "1.json").read_text()
        self.assertNotIn(tok, text)
        self.assertEqual(json.loads(text)["input"]["code"], "eSpace => { }")


class MetricsLine(Project):
    def test_a_merged_merge_keeps_the_brief_line_for_the_log_and_hands_it_back(self):
        self.log_rows({"tool": "mcp__s__listOpenModules", "event": "PostToolUse"})
        rc, out, err = py(DLOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "mcp__s__omlMerge", "tool_input": {},
                                            "tool_response": {"merged": True, "message": "ok"}})
        self.assertEqual(rc, 0, err)
        rows = [json.loads(l) for l in (self.run_ / "milestones.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)
        line = rows[0]["text"]
        self.assertTrue(line.startswith("metrics: To first merge"), line)
        self.assertIsInstance(rows[0]["t"], float)
        self.assertIn(line, json.loads(out)["hookSpecificOutput"]["additionalContext"])
        self.assertFalse((self.run_ / "changelog.md").exists())     # the change log stays the manager's own account

    def test_other_calls_add_no_line(self):
        self.log_rows({"tool": "mcp__s__listOpenModules", "event": "PostToolUse"})
        rc, out, _ = py(DLOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Read", "tool_input": {"file_path": "x"}})
        self.assertEqual((rc, out), (0, ""))
        self.assertFalse((self.run_ / "changelog.md").exists())


class InterpreterRule(Project):
    def bash(self, cmd):
        return py(FGUARD, self.root, {"tool_name": "Bash", "tool_input": {"command": cmd}})[0]

    def test_the_word_node_in_an_argument_is_not_an_interpreter(self):
        self.assertEqual(self.bash('bash hook.sh t2r_tools build-packets --run-dir t2r-runs/M_1/run --note "the JS node was removed"'), 0)

    def test_interpreters_in_a_command_position_still_count(self):
        for cmd in ('python -c "import os; os.remove(\'t2r-runs/M_1/run/merges.log\')"', "cd x && python3 y.py t2r-runs/M_1/run/applies/1.json",
                    "env A=1 node x.js t2r-runs/M_1/run/last-apply", 'bash -c "py -I x t2r-runs/M_1/run/applies"', "timeout 5 python x t2r-runs/M_1/run",
                    "cat t2r-runs/M_1/run/last-apply | python -"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.bash(cmd), 2)

    TOOL = "/u/.claude/skills/trad-to-reactive-agentic-loop/scripts/t2r_tools.py"

    def test_the_skills_own_tool_run_by_python_is_read_as_the_hook_sh_form(self):
        # a run asked the user to type these with `!` after the interpreter rule blocked them
        for cmd in (f'python3 {self.TOOL} dump-refresh --run-dir "/p/t2r-runs/M_1/run" 2>&1 | head -c 3000',
                    f'python3 "{self.TOOL}" leak-check --run-dir /p/t2r-runs/M_1/run', f"python {self.TOOL} split-bulk --out-dir t2r-runs/M_1/run/dumps/reactive"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.bash(cmd), 0)

    def test_the_own_tool_form_does_not_open_other_writes(self):
        for cmd in (f"python3 {self.TOOL} x > t2r-runs/M_1/run/ledger.json", f"python3 {self.TOOL} x; python3 -c pass t2r-runs/M_1/run",
                    "python3 /tmp/trad-to-reactive-agentic-loop/scripts/t2r_tools.py.bak t2r-runs/M_1/run", "python3 /tmp/t2r_tools.py t2r-runs/M_1/run"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.bash(cmd), 2)
        _, _, err = py(FGUARD, self.root, {"tool_name": "Bash", "tool_input": {"command": "python3 x.py t2r-runs/M_1/run"}})
        self.assertIn("hook.sh t2r_tools", err)

    def test_final_audit_json_is_protected(self):
        rc = py(FGUARD, self.root, {"tool_name": "Write", "tool_input": {"file_path": str(self.run_ / "final-audit.json")}})[0]
        self.assertEqual(rc, 2)


class ChildNamed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SCRIPTS))
        import merge_gate, t2r_tools
        cls.g, cls.t = merge_gate, t2r_tools

    def kind(self, code, units=("Unit1", "Block1", "Other", "jquery")):
        k, hit, why = self.g.classify_apply([code], list(units), self.t.fastpath, self.t._scan, self.t.covers)
        return k, sorted(hit), why

    def test_names_inside_a_unit_keep_the_apply_precise(self):
        code = ('eSpace => { var u1 = eSpace.ServerActions.Named("Unit1"); u1.LocalVariables.Named("Var1").SetDefaultValue("1");'
                ' var b = eSpace.MobileFlows.Named("F").Nodes.OfType<IMobileBlock>().Named("Block1"); b.ScreenActions.Named("Go").Name = "Go2";'
                ' b.InputParameters.Named("P").IsMandatory = false; }')
        self.assertEqual(self.kind(code)[:2], ("precise", ["Block1", "Unit1"]))

    def test_names_off_a_node_handle_stay_wide(self):
        code = 'eSpace => { var a = eSpace.ServerActions.Named("Unit1"); var n = a.Nodes.First(); n.Action.InputParameters.Named("p").Delete(); }'
        self.assertEqual(self.kind(code)[0], "wide")

    def test_a_script_is_a_unit(self):
        self.assertEqual(self.kind('eSpace => { eSpace.Scripts.Named("jquery").Public = true; }')[:2], ("precise", ["jquery"]))


class BulkVariants(unittest.TestCase):
    def test_client_actions_use_the_client_collection(self):
        c, body, _ = tool(SKILL_DIR, "gen-dump", "--names", "Fmt", "--client")
        self.assertEqual(c, 0)
        self.assertIn('eSpace.ClientActions.FirstOrDefault(x => x.Name == nm)', body)
        self.assertNotIn("eSpace.ServerActions", body)

    def test_the_screen_variant_swaps_every_block_construct(self):
        c, body, _ = tool(SKILL_DIR, "gen-dump-ui", "--names", "Home", "--screens")
        self.assertEqual(c, 0)
        self.assertNotRegex(body, r"IMobileBlock")               # IMobileBlockInstanceWidget (a block on the screen) stays
        self.assertNotIn("OnParametersChanged", body)
        self.assertNotIn("blk.Events", body)
        self.assertIn("blk.AnonymousAccess", body)
        c, trad, _ = tool(SKILL_DIR, "gen-dump-ui", "--names", "Home", "--screens", "--traditional")
        self.assertEqual(c, 0)
        self.assertNotRegex(trad, r"IWebBlock\b")
        self.assertIn("fl.Nodes.OfType<IWebScreen>()", trad)
        self.assertIn("blk.Roles.Select(r => r.Name)", trad)

    def test_scripts_dump_by_name_and_end_in_a_throw(self):
        c, body, _ = tool(SKILL_DIR, "gen-dump-scripts", "--names", "jquery,Helpers")
        self.assertEqual(c, 0)
        self.assertIn('new[] { "jquery", "Helpers" }', body)
        self.assertIn("s.JavaScript", body)
        self.assertIn('throw new Exception(o.Count == 0 ? "T2R-READ: nothing found" : string.Join("\\n", o));', body)


class TraditionalSurvey(unittest.TestCase):
    # the shape the lambda throws on a Traditional module, cut down
    RESULT = ("### TRADSURVEY\n"
              "SCREEN|Flow1|Screen1|R0|in=0 var=4 act=4 w=61 n=53 agg=0 sql=0 js=0 calls=ListItems,ListSort blocks=Layout,Menu\n"
              "SCREEN|Flow2|Screen2|R1|in=0 var=1 act=2 w=20 n=30 agg=1 sql=2 js=0 calls= blocks=Layout\n"
              "BLOCK|Common|Menu||in=1 var=0 act=0 w=12 n=0 agg=0 sql=0 js=0 calls= blocks=<unresolved>\n"
              "SERVER||MaskValue||in=1 out=1 n=4 agg=0 sql=0 js=1 calls=<null>\n"
              "SCRIPT||jquery||\n"
              "ROLESET|R0|Items_List\n"
              "ROLESET|R1|Admin,Data_Load\n")

    def test_one_read_only_lambda_walks_only_the_modules_own_flows(self):
        c, body, _ = tool(SKILL_DIR, "gen-enum", "--traditional")
        self.assertEqual(c, 0)
        self.assertTrue(body.startswith("eSpace => {") and body.rstrip().endswith("}"))
        for part in ("eSpace.WebFlows", "IWebScreen", "IWebBlock", "ROLESET", "eSpace.ServerActions", "eSpace.Scripts", "throw new Exception"):
            self.assertIn(part, body)
        self.assertNotIn("System.", body)                             # the host rejects the token

    def test_the_result_becomes_traditional_json_and_leaves_units_json_alone(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "r.json").write_text(json.dumps({"exceptionMessage": self.RESULT, "mutatedOmlPath": ""}))
            c, r, err = tool(t, "enum-to-units", "--traditional", "--result", t / "r.json", "--run-dir", t / "run")
            self.assertEqual(c, 0, err)
            self.assertEqual((r["screens"], r["blocks"], r["serverActions"], r["scripts"], r["roleSets"]), (2, 1, 1, 1, 2))
            d = json.loads((t / "run" / "traditional.json").read_text())
            self.assertFalse((t / "run" / "units.json").exists())
            u = d["units"]["Screen1"]
            self.assertEqual((u["kind"], u["flow"], u["roles"]), ("screen", "Flow1", "R0"))
            self.assertEqual((u["fingerprint"]["w"], u["fingerprint"]["calls"], u["fingerprint"]["blocks"]), (61, ["ListItems", "ListSort"], ["Layout", "Menu"]))
            self.assertEqual(d["roleSets"]["R1"], ["Admin", "Data_Load"])
            self.assertEqual(sorted(d["flagged"]), ["MaskValue", "Menu", "Screen2"])
            self.assertIn("calls an action that no longer exists", d["flagged"]["MaskValue"])
            self.assertNotIn("fingerprint", d["units"]["jquery"])

    def test_a_failed_lambda_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "r.json").write_text(json.dumps({"exceptionMessage": "CS1061", "mutatedOmlPath": ""}))
            self.assertEqual(tool(t, "enum-to-units", "--traditional", "--result", t / "r.json", "--run-dir", t / "run")[0], 2)


class BehaviouralEdits(unittest.TestCase):
    PACKET = {"role": "logic-errors", "units": [{"name": "A"}], "ruleFiles": ["reference/rules/README.md"]}

    def ca(self, finding, role="logic-errors"):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "p.json"; p.write_text(json.dumps({**self.PACKET, "role": role}))
            r = Path(t) / "r.json"
            r.write_text(json.dumps({"role": role, "auditedUnits": ["A"], "findings": [{"unit": "A", "severity": "error", "ruleCite": "x", **finding}]}))
            return tool(t, "check-analyst", "--packet", p, "--return", r)[:2]

    def test_a_behavioural_lambda_needs_traditional_evidence(self):
        for lam in ('eSpace => { n.Delete(); }', 'eSpace => { v.SetDefaultValue("1"); }', 'eSpace => { s.Roles.Add(r); }',
                    'eSpace => { n.Action = eSpace.ServerActions.Named("B"); }'):
            with self.subTest(lam=lam):
                c, r = self.ca({"proposedEdit": {"description": "d", "modelApiLambda": lam}})
                self.assertEqual(c, 2)
                self.assertIn("traditionalEvidence", " ".join(r["reasons"]))
                self.assertEqual(self.ca({"proposedEdit": {"description": "d", "modelApiLambda": lam},
                                          "traditionalEvidence": "the Traditional action calls B here"})[0], 0)

    def test_a_question_instead_of_an_edit_passes(self):
        self.assertEqual(self.ca({"needsTraditional": "what did the Traditional action do?"})[0], 0)

    def test_mechanical_edits_and_other_roles_need_no_evidence(self):
        self.assertEqual(self.ca({"proposedEdit": {"description": "d", "modelApiLambda": 'eSpace => { p.DataType = eSpace.TextType; }'}})[0], 0)
        self.assertEqual(self.ca({"proposedEdit": {"description": "d", "modelApiLambda": "eSpace => { n.Delete(); }"}}, role="security")[0], 0)

    def test_a_description_marked_behavioural_needs_evidence(self):
        self.assertEqual(self.ca({"proposedEdit": {"description": "remove the node", "editKind": "behavioural"}})[0], 2)


class PacketsAndReport(Project):
    def packets(self):
        units = self.root / "units.json"; units.write_text(json.dumps({"units": ["A", "jquery"]}))
        paths = self.root / "paths.json"
        paths.write_text(json.dumps({"A": {"kind": "server", "path": "d/A.txt"}, "jquery": {"kind": "script", "path": "d/jquery.txt"}}))
        return tool(self.root, "build-packets", "--run-dir", self.run_, "--units", units, "--paths", paths, "--module", "R",
                    "--traditional", "T", "--skill-dir", SKILL_DIR)

    def test_known_open_comes_from_the_ledger_and_the_advisory_findings(self):
        (self.run_ / "ledger.json").write_text(json.dumps({"history": [["pub|x"], ["val|y"]]}))
        (self.run_ / "returns").mkdir()
        (self.run_ / "returns" / "t2r-logic-analyst-a1.json").write_text(json.dumps({"role": "logic-errors", "findings": [
            {"unit": "A", "severity": "warning", "ruleCite": "topics/x.md#y"}, {"unit": "A", "severity": "error", "ruleCite": "z"}]}))
        c, _, err = self.packets()
        self.assertEqual(c, 0, err)
        pk = json.loads((self.run_ / "packet-security.json").read_text())
        self.assertEqual(pk["knownOpen"], ["val|y", "A|topics/x.md#y"])
        self.assertEqual([u["kind"] for u in pk["units"]], ["serverAction", "script"])

    def test_a_new_packet_keeps_the_previous_one(self):
        self.assertEqual(self.packets()[0], 0)
        self.assertEqual(self.packets()[0], 0)
        self.assertEqual(len(list((self.run_ / "packets").glob("packet-security.*.json"))), 1)

    def final(self):
        (self.run_ / "units.json").write_text(json.dumps({"units": ["A"]}))
        u = self.run_ / "units-final.json"; u.write_text(json.dumps({"units": [], "reviewApplies": []}))
        return tool(self.root, "final-audit", "--units", u, "--run-dir", self.run_)

    def test_final_audit_saves_its_output(self):
        c, body, _ = self.final()
        saved = json.loads((self.run_ / "final-audit.json").read_text())
        self.assertEqual((c, saved["exitCode"], saved["output"]), (0, 0, body))

    def full_report(self):
        m = {"start": 0, "end": 3640, "seconds": 3640, "calls": 3, "stages": [], "excluded": {}, "byKind": {}, "total": {}, "notes": [],
             "longestGaps": []}
        (self.run_ / "metrics.json").write_text(json.dumps(m))
        return ("# Run report\n## Security sign-off\n```\n{\n  \"pass\": true,\n  \"reasons\": []\n}\n```\nexit code 0\n"
                "## Time and tokens\n| **Total** | **1h 00m 40s** | n/a | n/a | n/a | n/a | n/a |\n## Unused units left in place\nnone\n## Decisions taken for you\n-\n"
                "## Needs manual attention\nnone\n## Lookup discipline\n3 of 3\n## Audit effort\none targeted audit\n")

    def test_end_run_needs_the_report(self):
        c, body, _ = tool(self.root, "end-run")
        self.assertEqual((c, body["ended"]), (2, False))
        self.assertIn("report.md", body["reasons"][0])
        self.assertNotEqual(json.loads((self.run_ / "module.json").read_text()).get("active") if (self.run_ / "module.json").exists() else None, False)

    def test_end_run_lists_what_the_report_lacks(self):
        self.final()
        (self.run_ / "report.md").write_text("# Run report\n## Security sign-off\nall good\n")
        c, body, _ = tool(self.root, "end-run")
        self.assertEqual(c, 2)
        text = " ".join(body["reasons"])
        for want in ("Time and tokens", "final-audit output", "exit code", "metrics.json"):
            self.assertIn(want, text)

    def test_end_run_accepts_a_complete_report(self):
        self.final()
        (self.run_ / "report.md").write_text(self.full_report())
        c, body, _ = tool(self.root, "end-run")
        self.assertEqual(c, 2)                                    # no report.html yet
        self.assertIn("report.html", " ".join(body["reasons"]))
        (self.run_ / "report.html").write_text("<!doctype html>")
        c, body, err = tool(self.root, "end-run")
        self.assertEqual((c, body["ended"]), (0, True), err)

    def test_the_metrics_total_row_must_be_unchanged(self):
        self.final()
        (self.run_ / "report.md").write_text(self.full_report().replace("| Total | 1h 00m 40s |\n## Unused", "| Total | about an hour |\n## Unused"))
        self.assertEqual(tool(self.root, "end-run")[0], 2)

    def test_skipping_the_check_records_why(self):
        c, body, _ = tool(self.root, "end-run", "--skip-report-check", "the session ran out of context")
        self.assertEqual(c, 0)
        m = json.loads((self.run_ / "module.json").read_text())
        self.assertEqual((m["active"], m["reportCheckSkipped"]["reason"]), (False, "the session ran out of context"))



GATE, EXTRA = SCRIPTS / "merge_gate.py", SCRIPTS / "t2r_extra.py"
MERGE = "mcp__servicestudio__omlMerge"


class Probe(Project):
    def merge(self, path, session=None, nested=True):
        ti = {"input": {"eSpaceName": "S", "mutatedOmlPath": path}} if nested else {"eSpaceName": "S", "mutatedOmlPath": path}
        e = {"hook_event_name": "PreToolUse", "tool_name": MERGE, "tool_input": ti}
        if session:
            e["session_id"] = session
        return py(GATE, self.root, e)

    def test_the_probe_is_blocked_even_when_the_gate_would_allow_a_merge_and_counts_nothing(self):
        # an ended run lets every real merge through; the probe is still blocked, so it always proves the hook runs
        (self.run_ / "module.json").write_text(json.dumps({"active": False}))
        self.assertEqual(self.merge("C:/x/out.oml")[0], 0)
        for path, nested in (("C:/p/t2r-runs/M_1/run/probe-does-not-exist.oml", True), ("C:\\p\\t2r-runs\\M_1\\run\\PROBE-DOES-NOT-EXIST.oml", False)):
            with self.subTest(path=path):
                rc, _, err = self.merge(path, nested=nested)
                self.assertEqual(rc, 2)
                self.assertIn("probe: the merge gate is wired", err)
        self.assertFalse((state_of(self.root)).exists())


class Clusters(unittest.TestCase):
    def test_dumps_without_nodes_are_never_clustered(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for n in ("ScreenA", "ScreenB", "BlockC"):          # non-server dumps parse to no nodes
                (d / f"{n}.txt").write_text(f"### {n}\nflow=F public=False\nWIDGETS\n  Container x\n")
            for n in ("GetA", "GetB"):                           # two identical server actions
                (d / f"{n}.txt").write_text(f"### {n}\nfolder= public=False function=False\nN0 Start ->1\nN1 End\n")
            c, r, _ = tool(d, "unit-clusters", "--dumps", d)
            self.assertEqual(c, 0)
            self.assertEqual([(x["representative"], x["same"]) for x in r["clusters"]], [("GetA", ["GetB"])])


class DumpEvidence(Project):
    def setUp(self):
        super().setUp()
        self.dumps = self.root / "dumps"
        res = self.root / "r.txt"
        res.write_text(json.dumps({"exceptionMessage": "### A\nfolder= public=False function=False\nN0 Start ->1\nN1 End\n"
                                                       "### Home\nflow=F public=False\nWIDGETS\n", "mutatedOmlPath": ""}))
        c, _, err = tool(self.root, "split-bulk", "--result", res, "--out-dir", self.dumps)
        assert c == 0, err
        (self.run_ / "units.json").write_text(json.dumps({"units": ["A", "Home", "jquery"]}))
        (self.dumps / "jquery.txt").write_text("### jquery\nSCRIPT public=False requires=\n/* by hand */\n")
        self.paths = self.root / "paths.json"
        self.paths.write_text(json.dumps({"A": {"kind": "server", "path": str(self.dumps / "A.txt")},
                                          "Home": {"kind": "screen", "path": str(self.dumps / "Home.txt")},
                                          "jquery": {"kind": "script", "path": str(self.dumps / "jquery.txt")}}))
        (self.run_ / "traditional.json").write_text(json.dumps({"units": {"Home": {"kind": "screen", "flow": "F", "roles": "R0"}},
                                                                "roleSets": {"R0": ["Admin", "Registered"]}}))

    def packets(self, *extra):
        return tool(self.root, "build-packets", "--run-dir", self.run_, "--units", self.run_ / "units.json", "--paths", self.paths,
                    "--module", "R", "--traditional", "T", "--skill-dir", SKILL_DIR, *extra)

    def test_packets_carry_role_sets_and_name_the_dumps_no_tool_wrote(self):
        c, r, err = self.packets()
        self.assertEqual(c, 0, err)
        pk = json.loads((self.run_ / "packet-security.json").read_text())
        self.assertEqual(pk["traditionalRoles"], {"Home": ["Admin", "Registered"]})
        self.assertEqual((pk["unverifiedDumps"], r["unverifiedDumps"]), (["jquery"], ["jquery"]))

    def test_a_dump_edited_after_split_bulk_is_refused(self):
        (self.dumps / "A.txt").write_text("### A\nfolder= public=False function=False\nN0 Start ->1\nN1 End\n/* checksum only */\n")
        c, _, err = self.packets()
        self.assertEqual(c, 2)
        self.assertIn("edited after split-bulk", err)

    def test_a_delta_packet_refuses_a_dump_older_than_the_apply_that_changed_its_unit(self):
        (self.run_ / "applies").mkdir()
        time.sleep(0.05)
        (self.run_ / "applies" / "1.json").write_text(json.dumps({"input": {"code": 'eSpace => { eSpace.ServerActions.Named("A").Description = "x"; }'}}))
        c, _, err = self.packets("--scope", "delta")
        self.assertEqual(c, 2)
        self.assertIn("older than the last apply", err)
        self.assertEqual(self.packets()[0], 2)                  # a whole packet too: only changed units need a fresh dump
        res = self.root / "r2.txt"
        res.write_text(json.dumps({"exceptionMessage": "### A\nfolder= public=False function=False\nN0 Start ->1\nN1 End\n", "mutatedOmlPath": ""}))
        tool(self.root, "split-bulk", "--result", res, "--out-dir", self.dumps)
        self.assertEqual(self.packets("--scope", "delta")[0], 0)  # A dumped again; Home and jquery were never changed


class CopyIntoRunFolder(Project):
    def bash(self, cmd):
        return py(FGUARD, self.root, {"tool_name": "Bash", "tool_input": {"command": cmd}})[0]

    def test_manager_files_may_be_copied_into_the_run_folder_but_hook_files_may_not(self):
        self.assertEqual(self.bash("cp paths-fix.json units-fix.json t2r-runs/M_1/run/"), 0)
        self.assertEqual(self.bash("cp x/merges.log t2r-runs/M_1/run/"), 2)
        self.assertEqual(self.bash("cp x.json t2r-runs/M_1/run/applies/"), 2)

    def test_reads_are_hook_owned(self):
        rc = py(FGUARD, self.root, {"tool_name": "Write", "tool_input": {"file_path": str(self.run_ / "reads" / "4.txt")}})[0]
        self.assertEqual(rc, 2)


class Credentials(Project):
    def survey(self, sets):
        (self.run_ / "traditional.json").write_text(json.dumps({"units": {"Home": {"kind": "screen", "roles": "R0"},
                                                                          "Menu": {"kind": "block"}}, "roleSets": {"R0": sets}}))

    def test_needs_login_reads_the_traditional_role_sets(self):
        c, r, _ = tool(self.root, "needs-login", "--run-dir", self.run_)
        self.assertEqual((c, r["needsLogin"]), (0, "unknown"))
        self.survey(["Anonymous", "Registered"])
        self.assertFalse(tool(self.root, "needs-login", "--run-dir", self.run_)[1]["needsLogin"])
        self.survey(["Registered"])
        r = tool(self.root, "needs-login", "--run-dir", self.run_)[1]
        self.assertEqual((r["needsLogin"], r["screensNeedingLogin"], r["credentialsGiven"]), (True, ["Home"], False))

    def test_the_test_accounts_come_from_the_environment_by_name_only(self):
        sys.path.insert(0, str(SCRIPTS))
        import t2r_extra
        env = {"T2R_TEST_USER": "u", "T2R_TEST_PASSWORD": "p", "T2R_TEST_USER_MANAGER": "m", "T2R_TEST_PASSWORD_MANAGER": "q",
               "T2R_TEST_USER_VIEWER": "c"}                                 # no password for VIEWER: not an account
        self.assertEqual(t2r_extra.test_accounts(env), {"default": True, "roles": ["MANAGER"]})
        self.assertEqual(t2r_extra.test_accounts({}), {"default": False, "roles": []})
        self.survey(["Registered"])
        r = subprocess.run([sys.executable, str(TOOL), "needs-login", "--run-dir", str(self.run_)], capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), "T2R_TEST_USER": "secret-u", "T2R_TEST_PASSWORD": "secret-p"})
        body = json.loads(r.stdout)
        self.assertEqual((body["credentialsGiven"], body["testAccountsInEnvironment"]["default"]), (True, True))
        self.assertNotIn("secret-", r.stdout)

    def test_permissions_check_names_the_write_tools_no_settings_file_allows(self):
        home = Path(self.root) / "home"
        (home / ".claude").mkdir(parents=True)
        (Path(self.root) / ".claude").mkdir(exist_ok=True)
        base = ("permissions-check", "--home", str(home), "--project-dir", str(self.root))
        c, r, _ = tool(self.root, *base)
        self.assertEqual((c, r["ask"], r["allowed"], len(r["missing"])), (0, True, [], 4))
        (home / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": ["mcp__servicestudio__applyModelApiCode"]}}))
        r = tool(self.root, *base)[1]
        self.assertEqual((r["allowed"], r["missing"]), (["applyModelApiCode"], ["mcp__servicestudio__omlMerge", "mcp__servicestudio__startOmlEditSession",
                                                      "mcp__servicestudio__addDependency"]))
        (Path(self.root) / ".claude" / "settings.local.json").write_text(json.dumps({"permissions": {"allow": ["mcp__servicestudio__*"]}}))
        r = tool(self.root, *base)[1]
        self.assertEqual((r["ask"], r["missing"], len(r["checked"])), (False, [], 2))
        (Path(self.root) / ".claude" / "settings.local.json").write_text(json.dumps({"permissions": {"defaultMode": "bypassPermissions"}}))
        (home / ".claude" / "settings.json").write_text("not json")
        self.assertFalse(tool(self.root, *base)[1]["ask"])

    def test_permissions_check_reads_claude_settings_only_under_claude_code(self):
        # another runtime's permissions are not in .claude/settings*.json: under it nothing is asked for
        home = Path(self.root) / "home"
        (home / ".claude").mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_PROJECT_DIR")}
        for extra in ({"COPILOT_CLI": "1", "CLAUDECODE": "1"}, {}):
            with self.subTest(extra=extra):
                r = subprocess.run([sys.executable, str(TOOL), "permissions-check", "--home", str(home), "--project-dir", str(self.root)],
                                   capture_output=True, text=True, env={**env, **extra, "T2R_PROJECT_DIR": str(self.root)})
                body = json.loads(r.stdout)
                self.assertEqual((r.returncode, body["ask"], body["missing"], body["runtime"]), (0, False, [], "copilot" if extra else "other"))
                self.assertIn("not Claude Code", body["note"])

    def test_permissions_check_lets_deny_and_ask_rules_win_over_allow(self):
        home = Path(self.root) / "home"
        (home / ".claude").mkdir(parents=True)
        (Path(self.root) / ".claude").mkdir(exist_ok=True)
        base = ("permissions-check", "--home", str(home), "--project-dir", str(self.root))
        (home / ".claude" / "settings.json").write_text(json.dumps({"permissions": {
            "allow": ["mcp__servicestudio__*"], "deny": ["mcp__servicestudio__omlMerge"], "ask": ["mcp__servicestudio__applyModelApiCode"]}}))
        c, r, _ = tool(self.root, *base)
        self.assertEqual(c, 0)
        self.assertEqual((r["allowed"], r["denied"], r["asked"], r["missing"], r["ask"]),
                         (["startOmlEditSession", "addDependency"], ["mcp__servicestudio__omlMerge"], ["mcp__servicestudio__applyModelApiCode"], [], True))
        self.assertIn("note", r)
        # a server-wide deny rule in the project settings names every tool, whatever the user's allow and bypass mode say
        (Path(self.root) / ".claude" / "settings.local.json").write_text(json.dumps({"permissions": {
            "deny": ["mcp__servicestudio"], "defaultMode": "bypassPermissions"}}))
        r = tool(self.root, *base)[1]
        self.assertEqual((r["allowed"], len(r["denied"]), r["asked"], r["ask"]), ([], 4, [], True))
        # a server-wide ask rule (the wildcard form) puts every tool in asked
        (Path(self.root) / ".claude" / "settings.local.json").write_text(json.dumps({"permissions": {"ask": ["mcp__servicestudio__*"]}}))
        (home / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": ["mcp__servicestudio"]}}))
        r = tool(self.root, *base)[1]
        self.assertEqual((r["allowed"], r["denied"], len(r["asked"]), r["missing"]), ([], [], 4, []))

    def test_the_t2r_tools_subcommands_of_a_long_command_are_kept(self):
        cmd = "bash \"" + "C:/very/long/path" * 40 + "/hook.sh\" t2r_tools final-audit --units u --return r"
        py(DLOG, self.root, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "tool_response": "{}"})
        row = json.loads((self.run_ / "decision-log.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        self.assertIsInstance(row["in"]["command"], dict)        # shortened
        self.assertEqual(row["t2r"], ["final-audit"])


class LogicShards(Project):
    def test_a_security_finding_in_one_logic_shard_is_not_hidden_by_a_later_clean_shard(self):
        (self.run_ / "units.json").write_text(json.dumps({"units": ["A", "B"]}))
        (self.run_ / "ledger.json").write_text(json.dumps({"history": []}))
        rd = self.run_ / "returns"
        rd.mkdir()
        (rd / "t2r-logic-analyst-s1.json").write_text(json.dumps({"agentType": "t2r-logic-analyst", "shard": "1/2", "capturedBy": "hook",
            "findings": [{"unit": "A", "severity": "security", "defect": "leak"}]}))
        time.sleep(0.05)
        (rd / "t2r-logic-analyst-s2.json").write_text(json.dumps({"agentType": "t2r-logic-analyst", "shard": "2/2", "capturedBy": "hook", "findings": []}))
        time.sleep(0.05)
        (self.run_ / "security-1.json").write_text(json.dumps({"role": "security", "auditedUnits": ["A", "B"], "findings": [], "capturedBy": "hook"}))
        rc, _, err = py(GATE, self.root, {"hook_event_name": "PreToolUse", "tool_name": MERGE, "tool_input": {"input": {"eSpaceName": "S", "mutatedOmlPath": "C:/o.oml"}}})
        self.assertEqual(rc, 2)
        self.assertIn("t2r-logic-analyst-s1.json", err)


class ProjectFromInsideTheRunFolder(Project):
    def test_a_command_run_from_inside_the_run_folder_finds_the_project(self):
        r = subprocess.run([sys.executable, str(TOOL), "status"], capture_output=True, text=True, cwd=self.run_,
                           env={k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"})
        self.assertEqual(r.returncode, 0, r.stderr)



class TrimmedResults(Project):
    VAL = [{"id": "W1", "type": "Warning", "message": "old", "ownerKey": "k1", "ownerPath": "/a"},
           {"id": "E1", "type": "Error", "message": "broken", "ownerKey": "k2", "ownerPath": "/b"}]

    def post(self, resp, inp=None, env=None):
        e = {"tool_name": APPLY, "tool_input": inp or {"input": {"eSpaceName": "S", "code": "eSpace => { }"}}, "tool_response": resp}
        r = subprocess.run([sys.executable, str(LOG)], input=json.dumps(e), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root), **(env or {})})
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else {}

    def test_a_saving_apply_shows_errors_and_new_warnings_only_and_keeps_the_full_result(self):
        out = self.post({**SAVED, "validationMessages": self.VAL})
        shown = out["updatedMCPToolOutput"]
        self.assertEqual([v["id"] for v in shown["validationMessages"]], ["E1"])
        self.assertEqual(shown["validationSummary"]["otherMessages"], 1)
        self.assertTrue((self.run_ / "apply-results" / "1.json").exists())
        new = self.VAL + [{"id": "W2", "type": "Warning", "message": "fresh", "ownerKey": "k3", "ownerPath": "/c"}]
        shown = self.post({**SAVED, "validationMessages": new})["updatedMCPToolOutput"]
        self.assertEqual([v["id"] for v in shown["validationSummary"]["newSinceLastResult"]], ["W2"])

    def test_a_large_read_shows_a_summary_and_a_small_one_shows_whole(self):
        big = "### A\n" + "x" * 5000 + "\n### B NOT FOUND\n"
        shown = self.post([{"type": "text", "text": json.dumps({"mutatedOmlPath": "", "exceptionMessage": big, "validationMessages": self.VAL})}])
        obj = json.loads(shown["updatedMCPToolOutput"][0]["text"])
        self.assertIn("reads", obj["exceptionMessage"])
        self.assertIn("Not found: ['B']", obj["exceptionMessage"])
        self.assertLess(len(obj["exceptionMessage"]), 1200)
        self.assertEqual(len((self.run_ / "reads" / "1.txt").read_text()), len(json.dumps({"mutatedOmlPath": "", "exceptionMessage": big, "validationMessages": self.VAL})))
        small = self.post({"mutatedOmlPath": "", "exceptionMessage": "### A\nshort"})["updatedMCPToolOutput"]
        self.assertEqual(small["exceptionMessage"], "### A\nshort")

    def test_a_stack_trace_that_repeats_the_probe_text_is_cut(self):
        big = "### A\n" + "x" * 5000
        trace = "System.Exception: " + big.replace("\n", "\r\n") + "\r\n   at Submission#0.b__0_0(IESpace eSpace) in :line 359\r\n" \
                + "   at OutSystems.Model.API.Undo.Run()\r\n   at Other.Frame()"
        resp = {"mutatedOmlPath": "", "exceptionMessage": big, "exceptionStackTrace": trace}
        obj = self.post(resp)["updatedMCPToolOutput"]
        st = obj["exceptionStackTrace"]
        self.assertLess(len(st), 400)
        self.assertIn("[repeats exceptionMessage]", st)
        self.assertIn(":line 359", st)
        self.assertNotIn("Other.Frame", st)
        self.assertIn(str(self.run_ / "reads" / "1.txt"), st)
        self.assertEqual(json.loads((self.run_ / "reads" / "1.txt").read_text())["exceptionStackTrace"], trace)   # whole on disk
        short = self.post({"mutatedOmlPath": "", "exceptionMessage": "boom", "exceptionStackTrace": "System.Exception: boom\n   at X"})
        self.assertEqual(short["updatedMCPToolOutput"]["exceptionStackTrace"], "System.Exception: boom\n   at X")

    def test_full_results_when_the_user_asks(self):
        out = self.post({**SAVED, "validationMessages": self.VAL}, env={"T2R_FULL_RESULTS": "1"})
        self.assertNotIn("updatedMCPToolOutput", out)


class UnmergedCap(Project):
    """Service Studio refuses every apply after 20 saving ones without a merge: run_log warns from the 15th, counting from the last
    merge that took and the start of the edit session."""
    post = TrimmedResults.post

    def apply(self):
        return self.post(dict(SAVED), inp={"input": {"eSpaceName": "S", "code": "eSpace => { eSpace.Name = eSpace.Name; }"}})

    def test_the_warning_starts_at_15_and_counts_from_the_merge_and_the_session(self):
        notes = [(self.apply() or {}).get("additionalContext") or "" for _ in range(16)]
        self.assertFalse(any("saving applies since the last merge" in n for n in notes[:14]))
        self.assertIn("15 saving applies since the last merge", notes[14])
        self.assertIn("4 left", notes[15])
        (self.run_ / "merges.log").write_text("2026-01-01T00:00:00Z\tapplies=16\tmerged=true\n")
        self.assertNotIn("since the last merge", (self.apply() or {}).get("additionalContext") or "")
        (self.run_ / "merges.log").write_text("")
        (self.run_ / "edit-sessions.json").write_text(json.dumps({"S": {"open": True, "run": True, "startApply": 10}}))
        self.assertNotIn("since the last merge", (self.apply() or {}).get("additionalContext") or "")   # 8 since the session start
        (self.run_ / "edit-sessions.json").write_text(json.dumps({"S": {"open": True, "run": True, "startApply": 0}}))
        for _ in range(2):
            n = (self.apply() or {}).get("additionalContext") or ""
        self.assertIn("refuses every apply, read-only ones too, until omlMerge", n)


class CreatedUnits(Project):
    post = TrimmedResults.post
    CODE = ('eSpace => { var a = eSpace.CreateServerAction("NewAct"); '
            'var s = eSpace.MobileFlows.Named("Main").CreateNode<IMobileScreen>(@"NewScr"); '
            'var c = eSpace.CreateClientAction(); c.Name = "NewClient"; a.CreateScreenAction("NotAUnit"); }')

    def setUp(self):
        super().setUp()
        (self.run_ / "units.json").write_text(json.dumps({"units": ["A"]}))
        (self.run_ / "unit-kinds.json").write_text(json.dumps({"A": "server"}))
        (self.run_ / "screens.json").write_text(json.dumps([]))
        (self.run_ / "ledger.json").write_text(json.dumps({"history": []}))

    def test_an_apply_registers_the_units_it_creates(self):
        out = self.post(dict(SAVED), inp={"input": {"eSpaceName": "S", "code": self.CODE}})
        doc = json.loads((self.run_ / "units.json").read_text())
        self.assertEqual(sorted(doc["units"]), ["A", "NewAct", "NewClient", "NewScr"])
        self.assertEqual(doc["createdByApply"], {"NewAct": 1, "NewScr": 1, "NewClient": 1})
        self.assertEqual(json.loads((self.run_ / "unit-kinds.json").read_text())["NewScr"], "screen")
        self.assertEqual(json.loads((self.run_ / "screens.json").read_text()), ["NewScr"])
        self.assertIn("createdByApply: 1", out["additionalContext"])
        self.post(dict(SAVED), inp={"input": {"eSpaceName": "S", "code": self.CODE}})       # a second apply adds nothing twice
        self.assertEqual(json.loads((self.run_ / "units.json").read_text())["createdByApply"]["NewAct"], 1)

    def test_the_audit_of_the_merge_that_created_a_unit_covers_it_and_a_refresh_keeps_the_mark(self):
        self.post(dict(SAVED), inp={"input": {"eSpaceName": "S", "code": self.CODE}})
        c, r, _ = tool(self.root, "changed-units", "--run-dir", self.run_)
        self.assertIn("NewAct", r["units"])                       # the next merge's audit must read it: no refresh needed
        time.sleep(0.05)
        (self.run_ / "security-1.json").write_text(json.dumps({"role": "security", "auditedUnits": ["NewAct", "NewScr", "NewClient"],
                                                                "findings": [], "capturedBy": "hook", "reviewedApplies": [1]}))
        enum = self.root / "enum.txt"
        enum.write_text("### ENUM\nSERVER||A\nSERVER||NewAct\nSCREEN|Main|NewScr\nCLIENT||NewClient\n")
        self.assertEqual(tool(self.root, "enum-to-units", "--result", enum, "--run-dir", self.run_)[0], 0)
        self.assertEqual(json.loads((self.run_ / "units.json").read_text())["createdByApply"]["NewScr"], 1)
        c, r, _ = tool(self.root, "changed-units", "--run-dir", self.run_, "--since-whole")
        self.assertEqual((c, r["units"]), (0, []))
        self.assertEqual(sorted(r["alreadyAudited"]), ["NewAct", "NewClient", "NewScr"])


class EarliestWholeAudit(Project):
    def test_a_targeted_audit_that_covers_every_unit_is_not_taken_for_the_whole_audit(self):
        (self.run_ / "units.json").write_text(json.dumps({"units": ["A", "B"]}))
        (self.run_ / "ledger.json").write_text(json.dumps({"history": []}))
        ap = self.run_ / "applies"
        ap.mkdir()
        (ap / "1.json").write_text(json.dumps({"input": {"code": 'eSpace => { foreach (var s in eSpace.ServerActions) s.Description = "x"; }'}}))
        time.sleep(0.05)
        whole = {"role": "security", "auditedUnits": ["A", "B"], "findings": [], "capturedBy": "hook", "reviewedApplies": [1]}
        (self.run_ / "security-1.prev1.json").write_text(json.dumps(whole))
        time.sleep(0.05)
        (ap / "2.json").write_text(json.dumps({"input": {"code": 'eSpace => { eSpace.ServerActions.Named("A").Description = "y"; }'}}))
        (self.run_ / "last-apply").write_text("x")
        time.sleep(0.05)
        (self.run_ / "security-1.json").write_text(json.dumps({**whole, "reviewedApplies": []}))   # targeted, covers A and B too
        rc, _, err = py(GATE, self.root, {"hook_event_name": "PreToolUse", "tool_name": MERGE, "tool_input": {"input": {"eSpaceName": "S", "mutatedOmlPath": "C:/o.oml"}}})
        self.assertEqual(rc, 0, err)


class RoleGates(unittest.TestCase):
    DUMPS = {
        "Detail_SaveSrv": "### Detail_SaveSrv\nfolder=ExposedToClientSide public=False function=False\nIN UserId:User Identifier\n"
                          "N0 Start ->1\nN1 AGGREGATE GetUser max=1 src=User filters=User.Id = UserId joins= sorts= calc= groups= ->2\nN2 End\n",
        "Items_GetListSrv": "### Items_GetListSrv\nfolder=ExposedToClientSide public=False function=False\nN0 Start ->1\nN1 End\n",
        "Login_DoSrv": "### Login_DoSrv\nfolder=ExposedToClientSide public=False function=False\nN0 Start ->1\nN1 End\n",
        "Reports_RunSrv": "### Reports_RunSrv\nfolder=ExposedToClientSide public=False function=False\nN0 Start ->1\nN1 End\n",
        "OrphanSrv": "### OrphanSrv\nfolder=ExposedToClientSide public=False function=False\nN0 Start ->1\nN1 End\n",
    }
    TRAD = {"units": {"Detail": {"kind": "screen", "roles": "R0"}, "Items": {"kind": "screen", "roles": "R0"},
                      "Login": {"kind": "screen", "roles": "R1"}, "Reports": {"kind": "screen", "roles": "R2"}},
            "roleSets": {"R0": ["Registered"], "R1": ["Anonymous", "Registered"], "R2": ["Manager", "Registered"]}}

    def test_the_gates_copy_the_traditional_roles(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "server").mkdir()
            for n, d in self.DUMPS.items():
                (t / "server" / f"{n}.txt").write_text(d)
            (t / "trad.json").write_text(json.dumps(self.TRAD))
            c, r, _ = tool(t, "scan", "--dumps", t, "--out-dir", t / "scan", "--traditional-json", t / "trad.json")
            self.assertEqual(c, 1)
            self.assertIn({"class": "id-input-unscoped", "unit": "Detail_SaveSrv"}, [{k: f[k] for k in ("class", "unit")} for f in r["findings"]])
            plan = json.loads((t / "scan" / "gate-plan.json").read_text())
            cond = {n: plan["conds"][k]["cond"] for n, k in plan["entries"]}
            self.assertEqual(cond["Detail_SaveSrv"], "GetUserId() <> NullIdentifier()")   # Registered: a sign-in, never a new role
            self.assertIsNone(cond["OrphanSrv"])                                # no Traditional screen accounts for it
            self.assertEqual(cond["Items_GetListSrv"], "GetUserId() <> NullIdentifier()")
            self.assertEqual(cond["Reports_RunSrv"], "CheckManagerRole()")
            self.assertNotIn("Login_DoSrv", cond)                              # an anonymous screen gets no gate
            self.assertEqual([x["action"] for x in plan["skipped"]], ["Login_DoSrv"])
            c, _, err = tool(t, "gen-gate", "--plan", t / "scan" / "gate-plan.json")
            self.assertEqual(c, 2)
            self.assertIn("no role condition chosen", err)

    def test_the_exception_message_is_an_expression_text(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "plan.json").write_text(json.dumps({"conds": {"G": {"cond": "CheckManagerRole()", "deny": "raise"}}, "entries": [["A", "G"]]}))
            for extra in ((), ("--scoped",)):
                with self.subTest(extra=extra):
                    c, body, _ = tool(t, "gen-gate", "--plan", t / "plan.json", "--message", "Not authorized.", *extra)
                    self.assertEqual(c, 0)
                    self.assertIn('SetExceptionMessage("\\"Not authorized.\\"")', body)


class DumpAll(Project):
    def setUp(self):
        super().setUp()
        (self.run_ / "unit-kinds.json").write_text(json.dumps({"Items": "screen", "Menu": "block", "GetX": "server", "Fmt": "client", "jq": "script"}))
        (self.run_ / "traditional.json").write_text(json.dumps({"units": {"Items": {"kind": "screen"}, "Menu": {"kind": "block"}, "GetX": {"kind": "server"}}}))

    def test_one_lambda_per_module_that_the_restricted_sandbox_accepts(self):
        for trad in (False, True):
            with self.subTest(traditional=trad):
                c, code, _ = tool(self.root, "gen-dump-all", "--run-dir", self.run_, "--print", *(("--traditional",) if trad else ()))
                self.assertEqual(c, 0)
                self.assertTrue(code.startswith("eSpace => {") and code.rstrip().endswith("}"))
                sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
                import sandbox_check
                self.assertEqual(sandbox_check.violations(code), [])          # no delegate variable, loop or try (sandbox_check.py)
                self.assertNotIn("Func<", code)
                self.assertEqual(code.count(PRINTER), 1)                         # one node printer serves every screen and block action
                self.assertIn("jobs.Add((o.Count, a.Nodes.ToList()));", code)
                for k in ("block", "screen", "server", "script") + (() if trad else ("client",)):
                    self.assertIn(f'o.Add("kind={k}");', code)
                self.assertNotIn("System.", code)
                if not trad:
                    for m in ("a.OnAfterFetch.Destination", "ah.Tag", "inp.InputType", "tb.OnSort.Destination", "im.Width"):
                        self.assertIn(m, code)
        c, code, _ = tool(self.root, "gen-dump-all", "--run-dir", self.run_, "--names", "GetX", "--print")
        self.assertIn('new string[] { "GetX" }', code)
        self.assertIn("new string[] {  }", code)

    def test_split_bulk_files_each_kind_in_its_own_folder(self):
        res = self.root / "r.txt"
        res.write_text(json.dumps({"mutatedOmlPath": "", "exceptionMessage": "### GetX\nkind=server\nfolder= public=False function=False\nN0 Start ->1\n"
                                                                             "### Items\nkind=screen\nflow=F public=False\nWIDGETS\n"}))
        c, r, _ = tool(self.root, "split-bulk", "--result", res, "--out-dir", self.root / "dumps")
        self.assertEqual((c, r["byKind"]), (0, {"server": 1, "screen": 1}))
        txt = (self.root / "dumps" / "server" / "GetX.txt").read_text()
        self.assertTrue(txt.startswith("### GetX\nfolder="))
        self.assertTrue((self.root / "dumps" / "screen" / "Items.txt").exists())


if __name__ == "__main__":
    unittest.main()
