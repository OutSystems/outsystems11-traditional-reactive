"""Tests for what the audit has to read: read-only applies are not logged, the gate scopes a precise apply to the units it names
(local loops allowed), `t2r_tools changed-units` / `apply-summary`, the shard split, sharded Security returns, and the capture of a
subagent's SubagentHandback report.

Run from the skill folder:  python -m unittest discover -s tests   (or: python tests/test_audit_scope.py)
Every case runs the real scripts as subprocesses against a throw-away project folder.
"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = next(p for p in [HERE, HERE.parent / "scripts"] if (p / "merge_gate.py").exists())
sys.path.insert(0, str(HERE))
from test_merge_gate import GateCase, LOGIN, INERT, APPLY, OMLMERGE, w, shrinking  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)

CAPTURE, TOOL = SCRIPTS / "capture_return.py", SCRIPTS / "t2r_tools.py"
SAVED = {"exceptionMessage": "", "mutatedOmlPath": "C:/tmp/abc-out.oml", "validationMessages": []}
NOTHING = {"exceptionMessage": "dump", "mutatedOmlPath": "", "validationMessages": [{"id": "stale", "type": "Error"}]}


def code(text):
    return {"eSpaceName": "S", "code": text}


def tool(root, *args):
    r = subprocess.run([sys.executable, str(TOOL), *map(str, args)], capture_output=True, text=True,
                       env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)})
    try:
        body = json.loads(r.stdout) if r.stdout.strip() else None
    except ValueError:
        body = r.stdout
    return r.returncode, body


class ReadOnlyApplies(GateCase):
    def applies(self):
        d = self.run_ / "applies"
        return sorted(p.name for p in d.glob("*.json")) if d.is_dir() else []

    def test_an_apply_that_saved_nothing_is_not_logged_in_any_result_shape(self):
        shapes = [NOTHING,
                  [{"type": "text", "text": json.dumps(NOTHING)}],
                  {"content": [{"type": "text", "text": json.dumps(NOTHING)}]},
                  json.dumps(NOTHING),
                  {"mutatedOmlPath": "", "compilationErrors": ["CS1002"]}]
        for shape in shapes:
            with self.subTest(shape=str(shape)[:50]):
                self.post(APPLY, code('eSpace => { throw new Exception("dump"); }'), shape)
        self.assertEqual(self.applies(), [])
        self.assertFalse((self.run_ / "last-apply").exists())

    def test_an_apply_that_saved_a_snapshot_or_whose_result_is_unknown_is_logged(self):
        self.post(APPLY, LOGIN, SAVED)
        self.post(APPLY, LOGIN, {"exceptionMessage": ""})        # no mutatedOmlPath field at all
        self.post(APPLY, LOGIN, "garbled")                        # a result nobody can read
        self.post(APPLY, LOGIN)                                   # no result at all
        self.assertEqual(self.applies(), ["1.json", "2.json", "3.json", "4.json"])
        self.assertTrue((self.run_ / "last-apply").exists())

    def test_text_that_only_looks_like_an_empty_snapshot_field_never_hides_a_saved_apply(self):
        fake = 'a mutatedOmlPath": "" b'
        self.post(APPLY, LOGIN, {"mutatedOmlPath": "C:/tmp/real.oml", "validationMessages": [{"detail": fake}]})
        self.post(APPLY, LOGIN, {"mutatedOmlPath": "C:/tmp/real.oml", "exceptionMessage": fake})
        self.post(APPLY, LOGIN, 'prefix {"mutatedOmlPath":"", "x": 1}')                       # not an object
        self.post(APPLY, LOGIN, {"mutatedOmlPath": "", "validationMessages": []})            # empty path, no reason given
        self.assertEqual(self.applies(), ["1.json", "2.json", "3.json", "4.json"])

    def spilled(self, name, body, as_dict=False):
        d = self.root / "tool-results"
        d.mkdir(exist_ok=True)
        f = d / name
        f.write_text(json.dumps([{"type": "text", "text": json.dumps(body)}]), encoding="utf-8")
        msg = f"Error: result (72,563 characters across 1 line) exceeds maximum allowed tokens. Output has been saved to {f}.\nFormat: Plain text"
        return {"content": msg} if as_dict else msg

    def test_a_result_the_host_saved_to_a_file_is_read_there(self):
        code_ = code('eSpace => { throw new Exception("dump"); }')
        self.post(APPLY, code_, self.spilled("mcp-servicestudio-applyModelApiCode-1792.txt", NOTHING))
        self.post(APPLY, code_, self.spilled("mcp-servicestudio-applyModelApiCode-1793.txt", NOTHING, as_dict=True))
        self.assertEqual(self.applies(), [])                      # both read-only: not logged
        self.post(APPLY, code_, self.spilled("mcp-servicestudio-applyModelApiCode-1794.txt", SAVED))
        self.assertEqual(self.applies(), ["1.json"])              # the file holds a snapshot path: logged

    def test_a_saved_file_with_another_name_or_no_file_is_never_trusted(self):
        code_ = code('eSpace => { throw new Exception("dump"); }')
        self.post(APPLY, code_, self.spilled("notes.txt", NOTHING))
        self.post(APPLY, code_, f"Output has been saved to {self.root / 'mcp-servicestudio-applyModelApiCode-1.txt'}")   # does not exist
        self.assertEqual(self.applies(), ["1.json", "2.json"])

    def test_a_dump_after_the_security_audit_does_not_make_the_audit_stale(self):
        self.at_merge(2)
        time.sleep(0.05)
        self.post(APPLY, code('eSpace => { foreach (var s in eSpace.Screens) { } throw new Exception("dump"); }'), NOTHING)
        self.allow("a read-only dump after the audit")

    def test_the_same_dump_with_an_unreadable_result_still_makes_it_stale(self):
        self.at_merge(2)
        time.sleep(0.05)
        self.post(APPLY, code('eSpace => { foreach (var s in eSpace.Screens) { } throw new Exception("dump"); }'))
        self.deny("an apply whose result is unknown counts", "older than the last applyModelApiCode")


class ApplyScope(GateCase):
    def fresh(self):
        """Back to a run with nothing logged, so several scripts can be tried in one test."""
        shutil.rmtree(self.run_)
        shutil.rmtree(self.state, ignore_errors=True)
        self.run_.mkdir()
        self.fresh_state()

    def scoped(self, text, audited):
        self.fresh()
        self.at_merge(2)
        self.apply_then_verdict(code(text), auditedUnits=audited)

    def test_a_loop_over_the_nodes_of_a_named_unit_touches_only_that_unit(self):
        self.scoped('eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.ToList()) { n.Delete(); } }', ["Login"])
        self.allow("Login only")

    def test_where_select_and_tolist_on_a_named_unit_are_local(self):
        self.scoped('eSpace => { var a = eSpace.Screens.Named("Login"); var xs = a.Widgets.Where(x => x.Name != null).Select(x => x).ToList(); xs[0].Delete(); }', ["Login"])
        self.allow("Login only")

    def test_reading_what_a_node_points_at_stays_local(self):
        self.scoped('eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>().Where(n => n.Action != null && n.Action.Name == "GetThing")) n.SetArgumentValue(p, "1"); }', ["Login"])
        self.allow("reading n.Action.Name is not a change to another unit")

    def test_comparing_and_setting_what_a_node_points_at_stays_local(self):
        self.scoped('eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>().Where(n => n.Action != null && n.Action.Name.StartsWith("Get"))) n.SetArgumentValue(n.Action.InputParameters.Named("p"), "1"); }', ["Login"])
        self.allow("compare Action.Name, use its parameter as an argument key")
        self.scoped('eSpace => { var a = eSpace.Screens.Named("Login"); var d = a.Nodes.OfType<IDestinationNode>().First(); d.Destination = other; }', ["Login"])
        self.allow("set where a node points")

    def test_the_module_parameter_may_have_any_name_or_type(self):
        self.scoped('es => { es.Screens.Named("Login").Title = "t"; }', ["Login"])
        self.allow("param es")
        self.scoped('(OutSystems.Model.IESpace eSpace) => { eSpace.Screens.Named("Login").Title = "t"; }', ["Login"])
        self.allow("typed param")

    def test_walking_a_collection_touches_every_unit(self):
        self.scoped('eSpace => { eSpace.Screens.Named("Login").Title = "t"; foreach (var s in eSpace.Screens) s.AddRole(r); }', ["Login"])
        self.deny("a walk over eSpace.Screens", "reviewedApplies")

    def test_an_alias_of_the_module_touches_every_unit(self):
        self.scoped('eSpace => { var e = eSpace; eSpace.Screens.Named("Login").Title = "t"; foreach (var s in e.Screens) s.AddRole(r); }', ["Login"])
        self.deny("var e = eSpace", "reviewedApplies")

    def test_leaving_the_named_unit_touches_every_unit(self):
        for text in ('eSpace => { var a = eSpace.Screens.Named("Login"); foreach (var s in a.GetESpace().Screens) s.AddRole(r); }',
                     'eSpace => { var a = eSpace.Screens.Named("Login"); foreach (var s in a.Flow.Nodes) s.Delete(); }',
                     'eSpace => { var a = eSpace.Screens.Named("Login"); a.Parent.Delete(); }',
                     'eSpace => { var a = eSpace.Screens.Named("Login"); Services.ModelServices.GetObject(k).Delete(); }'):
            with self.subTest(text=text[:60]):
                self.scoped(text, ["Login"])
                self.deny("escapes the named unit", "reviewedApplies")

    def test_changing_a_unit_through_a_node_touches_every_unit(self):
        for text in ('eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) n.Action.CreateInputParameter("X"); }',
                     'eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) n.Action.InputParameters.Named("p").Delete(); }',
                     'eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) n.Action.Description = "x"; }',
                     'eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) { var t = n.Action; t.Nodes.ToList().ForEach(x => x.Delete()); } }',
                     'eSpace => { var a = eSpace.ServerActions.Named("Login"); var b = a.Nodes.OfType<IExecuteServerActionNode>().First().Action; b.Delete(); }',
                     'eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) ((IServerAction)n.Action).Delete(); }',
                     'eSpace => { var a = eSpace.ServerActions.Named("Login"); foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) n.Callee.Delete(); }'):
            with self.subTest(text=text[-60:]):
                self.scoped(text, ["Login"])
                self.deny("changes the unit n.Action points at", "reviewedApplies")

    def test_ways_to_change_another_unit_that_a_pattern_list_would_miss_all_count_as_every_unit(self):
        head = 'eSpace => { var a = eSpace.ServerActions.Named("Login"); '
        for body in ('foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) { var t = n.Action; t.Delete(); } }',
                     'a.Nodes.OfType<IExecuteServerActionNode>().Select(n => n.Action).ToList().ForEach(c => c.Delete()); }',
                     'foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) n.Action?.Delete(); }',
                     'foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) n.Action.Nodes[0].Delete(); }',
                     'foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) n.Action.Nodes.Where(x => x.IsFoo()).First().Delete(); }',
                     'foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) n.Action.IsPublic |= true; }',
                     'foreach (var n in a.Nodes.OfType<IExecuteServerActionNode>()) n.Definition.Delete(); }',
                     'foreach (var n in a.Nodes) n.Screen.Delete(); }',
                     'foreach (var n in a.Nodes) n.GetType().GetProperty("Action").GetValue(n); }',
                     'Action<dynamic> k = c => c.Delete(); foreach (var n in a.Nodes) k(n.Action); }',
                     'var s = Services; s.Foo(); }',
                     'foreach (var s in \\u0065Space.Screens.ToList()) s.Delete(); }'):
            with self.subTest(body=body[:70]):
                self.scoped(head + body, ["Login"])
                self.deny("a way to reach another unit", "reviewedApplies")

    def test_only_unit_collections_name_a_unit(self):
        for text in ('eSpace => { eSpace.Roles.Named("Admin").IsPublic = true; var x = "Login"; }',
                     'eSpace => { eSpace.Entities.Named("Header").IsPublic = true; }',
                     'eSpace => { eSpace.MobileFlows.Named("Login").IsPublic = true; }'):
            with self.subTest(text=text[:60]):
                self.scoped(text, ["Login", "Header"])
                self.deny("Roles, entities and flows are not units", "reviewedApplies")

    def test_a_wide_apply_is_allowed_once_its_lambda_is_reviewed_and_its_named_units_audited(self):
        self.scoped('eSpace => { eSpace.Roles.Named("Admin").IsPublic = true; var x = "Login"; }', ["Header"])
        self.verdict(self.passes() + 1, auditedUnits=["Header"], reviewedApplies=[1])
        self.deny("Login is a literal of the wide apply", "Login")
        self.verdict(self.passes() + 1, auditedUnits=["Login"], reviewedApplies=[1])
        self.allow("no module-wide audit: the named unit plus the reviewed lambda")

    def test_a_two_parameter_header_or_a_raw_string_is_not_trusted(self):
        for text in ('(eSpace, x) => { eSpace.Screens.Named("Login").Title = "t"; }',
                     'eSpace => { eSpace.Screens.Named("Login").Title = """a"b"""; foreach (var s in eSpace.Screens) s.Delete(); }'):
            with self.subTest(text=text[:40]):
                self.scoped(text, ["Login"])
                self.deny("header or raw string", "reviewedApplies")

    def test_a_module_property_names_no_unit_and_counts_as_every_unit(self):
        self.scoped("eSpace => { eSpace.UseDefaultThemeExceptionHandler = true; }", [])
        self.deny("a module-level property", "reviewedApplies")

    def test_a_name_in_a_variable_or_an_interpolated_string_still_counts_as_every_unit(self):
        for text in ('eSpace => { var n = "Login"; eSpace.Screens.Named(n).Title = "t"; }', 'eSpace => { eSpace.Screens.Named($"Log{x}").Title = "t"; }'):
            with self.subTest(text=text[:50]):
                self.scoped(text, ["Login"])
                self.deny("not a literal", "reviewedApplies")


class ChangedUnits(GateCase):
    def run_tool(self):
        return tool(self.root, "changed-units")

    def test_before_the_first_merge_only_the_changed_units_need_the_audit(self):
        c, r = self.run_tool()
        self.assertEqual((c, r["nextMerge"], r["units"]), (0, 1, []))   # no module-wide audit: nothing changed, nothing to audit

    def test_a_precise_apply_names_its_units_and_a_wide_one_says_why(self):
        self.at_merge(2)
        self.post(APPLY, LOGIN, SAVED)
        c, r = self.run_tool()
        self.assertEqual((c, r["nextMerge"], r["units"]), (0, 2, ["Login"]))
        self.assertEqual((r["applies"][0]["kind"], r["applies"][0]["units"]), ("precise", ["Login"]))
        self.post(APPLY, code('eSpace => { eSpace.Screens.Named("Login").Title = "t"; foreach (var s in eSpace.Screens) s.AddRole(r); }'), SAVED)
        c, r = self.run_tool()
        self.assertEqual((r["units"],), (["Login"],))
        wide = r["applies"][1]
        self.assertEqual((wide["kind"], wide["units"]), ("wide", ["Login"]))
        self.assertIn("uses `eSpace`", wide["reasons"][0])
        self.assertEqual([x["apply"] for x in r["reviewApplies"]], [2])
        self.assertTrue(r["reviewApplies"][0]["path"].endswith("2.json"))

    def test_a_wide_apply_that_names_no_unit_is_reviewed_by_its_lambda(self):
        self.post(APPLY, code('eSpace => { foreach (var s in eSpace.Screens) s.AddRole(r); }'), SAVED)
        c, r = self.run_tool()
        self.assertEqual((r["nextMerge"], r["units"]), (1, []))   # it names no unit: the lambda is what the audit reads
        self.assertEqual([x["apply"] for x in r["reviewApplies"]], [1])

    def test_a_screen_reached_through_its_flow_is_precise(self):
        self.at_merge(2)
        self.post(APPLY, code('eSpace => { eSpace.MobileFlows.Named("MainFlow").Nodes.OfType<IMobileScreen>().Named("Login").Title = "t"; }'), SAVED)
        c, r = self.run_tool()
        self.assertEqual((r["applies"][0]["kind"], r["units"], r["reviewApplies"]), ("precise", ["Login"], []))

    def test_widget_edits_are_listed_for_the_ui_passes_and_logic_edits_are_not(self):
        self.at_merge(2)
        logic = 'eSpace => { var a = eSpace.ServerActions.Named("Login"); var g = a.Nodes.OfType<IIfNode>().First(); g.Label = "Role gate"; g.SetCondition("x"); }'
        self.post(APPLY, code(logic), SAVED)
        _, r = self.run_tool()
        self.assertEqual((r["uiTouched"], r["uiApplies"]), ([], []))
        for k, text in enumerate(('eSpace => { var s = eSpace.Screens.Named("Login"); foreach (var b in s.GetAllDescendantsOfType<ServiceStudio.Plugin.NRWidgets.IButton>()) b.Style = "btn"; }',
                                  'eSpace => { var s = eSpace.MobileFlows.Named("Common").Nodes.OfType<IMobileBlock>().Named("Header"); s.Widgets.First().Delete(); }',
                                  'eSpace => { var s = eSpace.Screens.Named("Login"); var l = s.CreateWidget<ILink>(); l.OnClick.Destination = d; }'), 2):
            self.post(APPLY, code(text), SAVED)
            _, r = self.run_tool()
            self.assertIn(k, r["uiApplies"], text[:60])
        self.assertEqual(r["uiTouched"], ["Header", "Login"])
        self.post(APPLY, code('eSpace => { var a = eSpace.ServerActions.Named("Login"); a.Description = "set b.Style = x and CreateWidget"; }'), SAVED)
        _, r = self.run_tool()
        self.assertNotIn(5, r["uiApplies"], "a widget word in a string literal is not a widget edit")

    def test_a_fast_path_apply_touches_nothing(self):
        self.at_merge(2)
        self.post(APPLY, INERT, SAVED)
        c, r = self.run_tool()
        self.assertEqual((r["applies"][0]["kind"], r["units"]), ("fastpath", []))

    def test_style_only_applies_are_marked_for_a_visual_pass(self):
        self.at_merge(2)
        edits = [(INERT, True),                                                                                       # a width
                 (code('eSpace => { eSpace.Themes.Named("T").StyleSheet += ".a { color: red; }"; }'), True),           # theme CSS
                 (code('eSpace => { var w = eSpace.GetAllDescendantsOfType<IContainer>().First(x => x.Name == "Box"); w.Visible = "False"; }'), False),
                 (code('eSpace => { var w = eSpace.GetAllDescendantsOfType<IButton>().First(x => x.Name == "Go"); w.Label = "Send"; }'), False),
                 (LOGIN, False)]
        for c, _ in edits:
            self.post(APPLY, c, SAVED)
        _, r = self.run_tool()
        self.assertEqual([x["styleOnly"] for x in r["applies"]], [want for _, want in edits], r["applies"])

    def test_style_only_reads_what_a_fast_path_apply_assigns(self):
        sys.path.insert(0, str(SCRIPTS))
        import t2r_tools
        so = t2r_tools.style_only
        w = 'eSpace => { var w = eSpace.GetAllDescendantsOfType<IButton>().First(x => x.Name == "Go"); %s }'
        self.assertTrue(so(w % 'w.Width = "200"; w.MarginTop = "8";', ["fast-path whitelist"]))
        self.assertTrue(so(w % 'w.SetStyleClasses("btn btn-primary");', ["inert-ui"]))
        self.assertTrue(so(w % 'w.Style += " wide"; w.Width = "1";', ["inert-ui"]))         # a compound write to a style property is still style
        self.assertTrue(so(w % 'if (w.Width == "1") { w.Height = "2"; }', ["inert-ui"]))     # a comparison is no write
        for edit in ('w.Label = "Send";', 'w.Name = "Send";', 'w.IsDefault = true;', 'w.Enabled = "False";', 'w.SetValue("x");',
                     'var c = w.CreateWidget<IContainer>(); c.Width = "1";',
                     'w.Width = "200"; w.Name += "2";', 'w.Width = "200"; w.Label ??= "x";', 'w.Width = "1"; w.Order -= 1;',
                     'w.Width = "1"; w.Count++;', 'w.Width = "1"; ++w.Count;', 'w.Width = "1"; w.Flags |= 2;'):
            self.assertFalse(so(w % edit, ["inert-ui"]), edit)
        self.assertTrue(so("", ["css-only style block"]))
        self.assertFalse(so("", ["css-only", "converter leftovers"]))
        self.assertFalse(so(w % 'w.Width = "200";', ["converter leftovers"]))

    def test_a_read_only_apply_is_not_in_the_list(self):
        self.at_merge(2)
        self.post(APPLY, LOGIN, NOTHING)
        c, r = self.run_tool()
        self.assertEqual((r["applies"], r["units"]), ([], []))

    def test_it_agrees_with_the_gate(self):
        self.at_merge(2)
        self.apply_then_verdict(code('eSpace => { eSpace.Screens.Named("Login").Title = "t"; foreach (var s in eSpace.Screens) s.AddRole(r); }'), auditedUnits=["Login"])
        _, r = self.run_tool()
        # Login was audited clean after the apply; the lambda was not reviewed: that review is all either of them still asks for
        self.assertEqual((r["units"], r["alreadyAudited"], [x["apply"] for x in r["reviewApplies"]]), ([], ["Login"], [1]))
        self.deny("the gate also wants the lambda reviewed", "reviewedApplies")
        time.sleep(0.05)
        self.verdict(self.passes() + 2, auditedUnits=[], reviewedApplies=[1])
        self.allow("the gate and changed-units agree: a review-only return is enough")
        _, r = self.run_tool()
        self.assertEqual((r["units"], r["reviewApplies"]), ([], []))

    def test_a_unit_changed_again_after_its_audit_needs_the_next_audit_and_only_that_one(self):
        # A fix loop must not re-read every unit changed since the last merge in each round for one or two new applies. The units an earlier
        # clean audit read after their last change, and the lambdas it reviewed, are left out.
        self.at_merge(2)
        self.apply_then_verdict(LOGIN, auditedUnits=["Login"])
        _, r = self.run_tool()
        self.assertEqual((r["units"], r["alreadyAudited"]), ([], ["Login"]))
        self.post(APPLY, code('eSpace => { eSpace.Screens.Named("Header").Title = "t"; }'), SAVED)
        _, r = self.run_tool()
        self.assertEqual((r["units"], r["alreadyAudited"]), (["Header"], ["Login"]))   # Login is not read again, Header is new
        self.post(APPLY, LOGIN, SAVED)
        _, r = self.run_tool()
        self.assertEqual(sorted(r["units"]), ["Header", "Login"])   # changed again after its audit: audited again


    def test_a_retry_of_merge_one_is_still_merge_one(self):
        self.state.mkdir(exist_ok=True)
        (self.state / "gate-passes.log").write_text(f"1 {time.time():.3f}\n")
        time.sleep(0.05)
        self.post(OMLMERGE, response={"merged": False})                       # allowed, then refused by the host
        _, r = self.run_tool()
        self.assertEqual((r["nextMerge"],), (1,))


class RuntimeScope(unittest.TestCase):
    """runtime-scope: the screens a pass re-tests, and a visual pass when every apply since the last pass is style-only."""

    def scope(self, changed, saved=None):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            if saved is not None:
                run_of(t).mkdir()
            blk = t / "Header.txt"; blk.write_text("### Header\nWIDGETS\n", encoding="utf-8")
            scr = t / "Home.txt"; scr.write_text("### Home\nWIDGETS\n  WebBlockInstanceWidget H src=Header args=\n", encoding="utf-8")
            files = {"units.json": {"units": ["Home", "Login", "Header", "GetUser"]}, "screens.json": ["Home", "Login"],
                     "changed.json": changed, "paths.json": {"Home": {"kind": "screen", "path": str(scr)}, "Header": {"kind": "block", "path": str(blk)}}}
            for n, v in files.items():
                (t / n).write_text(json.dumps(v), encoding="utf-8")
            (t / "dumps").mkdir()
            r = tool(t, "runtime-scope", "--units", t / "units.json", "--screens", t / "screens.json", "--changed", t / "changed.json",
                     "--dumps", t / "dumps", "--paths", t / "paths.json")
            if saved is not None:
                saved.update(json.loads((run_of(t) / "runtime-scope.json").read_text()))
            return r

    def test_a_theme_css_change_is_a_visual_pass_of_every_screen(self):
        c, r = self.scope({"units": [], "uiTouched": [], "applies": [{"apply": 3, "kind": "fastpath", "reasons": ["css-only"], "styleOnly": True}]})
        self.assertEqual((c, r["mode"], r["screens"]), (0, "visual", ["Home", "Login"]))

    def test_a_style_edit_of_a_block_is_a_visual_pass_of_the_screens_that_use_it(self):
        c, r = self.scope({"units": [], "uiTouched": ["Header"], "applies": [{"apply": 3, "kind": "fastpath", "reasons": ["inert-ui"], "styleOnly": True}]})
        self.assertEqual((r["mode"], r["screens"]), ("visual", ["Home"]))

    def test_the_scope_is_saved_for_the_tester_launch_check(self):
        saved = {}
        self.scope({"units": [], "uiTouched": [], "applies": [{"apply": 3, "kind": "fastpath", "reasons": ["css-only"], "styleOnly": True}]}, saved)
        self.assertEqual((saved["mode"], saved["screens"]), ("visual", ["Home", "Login"]))
        self.assertLessEqual(saved["at"], time.time())

    def test_one_apply_that_is_not_style_only_makes_it_a_behaviour_pass(self):
        rows = [{"apply": 3, "kind": "fastpath", "reasons": ["css-only"], "styleOnly": True},
                {"apply": 4, "kind": "precise", "units": ["Header"], "reasons": [], "styleOnly": False}]
        c, r = self.scope({"units": ["Header"], "uiTouched": [], "applies": rows})
        self.assertEqual((r["mode"], r["screens"]), ("behaviour", ["Home"]))
        self.assertEqual(self.scope({"units": [], "applies": []})[1]["mode"], "behaviour")     # nothing changed: nothing to retest


class RuntimeScopeReach(unittest.TestCase):
    """A changed screen is re-tested with the screens that open it themselves, not with every screen that places a menu linking to it,
    and never because another screen shows its name as text."""

    def test_a_label_or_a_menu_link_does_not_reach_a_changed_screen(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            dumps = {
                "Menu": ("block", "### Menu\nWIDGETS\n  Link Menu_Projects onclick=Projects args= ext=\n    Text text=\"Projects\" class= ext=\n"),
                "Layout": ("block", "### Layout\nWIDGETS\n  WebBlockInstance  src=Menu args=\n"),
                "Customers": ("screen", "### Customers\nWIDGETS\n  WebBlockInstance Layout src=Layout args=\n"),
                "Dashboard": ("screen", "### Dashboard\nWIDGETS\n  WebBlockInstance Layout src=Layout args=\n  Text text=\"Projects\" class= ext=\n"),
                "Tasks": ("screen", "### Tasks\nWIDGETS\n  Link Open onclick=Projects args= ext=\n"),
                "Projects": ("screen", "### Projects\nWIDGETS\n  WebBlockInstance Layout src=Layout args=\n"),
            }
            paths = {}
            for n, (kind, text) in dumps.items():
                (t / f"{n}.txt").write_text(text, encoding="utf-8")
                paths[n] = {"kind": kind, "path": str(t / f"{n}.txt")}
            files = {"units.json": {"units": list(dumps)}, "screens.json": ["Customers", "Dashboard", "Tasks", "Projects"],
                     "paths.json": paths, "changed.json": {"units": ["Projects"], "applies": [{"apply": 17, "reasons": [], "styleOnly": False}]}}
            for n, v in files.items():
                (t / n).write_text(json.dumps(v), encoding="utf-8")
            (t / "dumps").mkdir()
            c, r = tool(t, "runtime-scope", "--units", t / "units.json", "--screens", t / "screens.json", "--changed", t / "changed.json",
                        "--dumps", t / "dumps", "--paths", t / "paths.json")
            self.assertEqual((c, r["screens"]), (0, ["Tasks", "Projects"]))   # Tasks opens it itself; the menu's link and the label do not count
            files["changed.json"] = {"units": ["Menu"], "applies": [{"apply": 18, "reasons": [], "styleOnly": False}]}
            (t / "changed.json").write_text(json.dumps(files["changed.json"]))
            c, r = tool(t, "runtime-scope", "--units", t / "units.json", "--screens", t / "screens.json", "--changed", t / "changed.json",
                        "--dumps", t / "dumps", "--paths", t / "paths.json")
            # a changed block still reaches every screen placing it, and a screen that opens one of those itself (a popup opens inside it)
            self.assertEqual(r["screens"], ["Customers", "Dashboard", "Tasks", "Projects"])


class ApplySummary(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.d = Path(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def spill(self, obj, shape="raw"):
        p = self.d / "spill.json"
        if shape == "raw":
            p.write_text(json.dumps(obj))
        elif shape == "blocks":
            p.write_text(json.dumps([{"type": "text", "text": json.dumps(obj)}]))
        elif shape == "wrapped":
            p.write_text(json.dumps({"result": json.dumps(obj)}))
        return p

    def test_a_throw_says_nothing_was_saved_and_the_validation_block_is_stale(self):
        for shape in ("raw", "blocks", "wrapped"):
            with self.subTest(shape=shape):
                c, r = tool(self.d, "apply-summary", self.spill(NOTHING, shape))
                self.assertEqual((c, r["saved"], r["exception"]), (1, False, "dump"))
                self.assertIn("stale", r["note"])

    def test_a_clean_save_exits_zero(self):
        c, r = tool(self.d, "apply-summary", self.spill(SAVED))
        self.assertEqual((c, r["saved"], r["mutatedOmlPath"]), (0, True, "C:/tmp/abc-out.oml"))

    def test_the_documented_validationoutput_field_is_read_and_a_missing_block_is_not_a_clean_apply(self):
        c, r = tool(self.d, "apply-summary", self.spill({"mutatedOmlPath": "C:/tmp/o.oml", "validationOutput": [{"id": "X", "type": "Error"}]}))
        self.assertEqual((c, r["validation"]["errors"]), (1, 1))
        c, r = tool(self.d, "apply-summary", self.spill({"mutatedOmlPath": "C:/tmp/o.oml"}))
        self.assertEqual(c, 1)
        self.assertIn("not found", r["validation"])

    def test_only_messages_missing_from_the_baseline_are_new(self):
        base = [{"ownerKey": "k1", "id": "UnusedElement", "type": "Warning"}, {"ownerKey": "k2", "id": "MissingValue", "type": "Error"}]
        (self.d / "validation.json").write_text(json.dumps(base))
        now = {**SAVED, "validationMessages": base + [{"ownerKey": "k3", "id": "BadThing", "type": "Error", "ownerPath": "/A/B", "detail": "d"},
                                                       {"ownerKey": "k4", "id": "Meh", "type": "Warning"}]}
        c, r = tool(self.d, "apply-summary", self.spill(now), "--baseline", self.d / "validation.json")
        self.assertEqual((c, r["validation"]["errors"]), (1, 2))
        self.assertEqual((r["newVsBaseline"]["count"], r["newVsBaseline"]["errors"]), (2, 1))
        self.assertEqual(r["newVsBaseline"]["first"][0]["id"], "BadThing")

    def test_text_that_is_not_json_is_bad_input(self):
        (self.d / "spill.json").write_text("not json at all")
        self.assertEqual(tool(self.d, "apply-summary", self.d / "spill.json")[0], 2)
        self.assertEqual(tool(self.d, "apply-summary", self.d / "missing.json")[0], 2)


class ShardPlan(unittest.TestCase):
    """t2r_tools.shard_units, the sharding build-packets uses for a parallel audit."""

    def plan(self, names, size=60):
        sys.path.insert(0, str(SCRIPTS))
        import t2r_tools
        return t2r_tools.shard_units(names, size)

    def test_units_with_a_shared_prefix_stay_together_and_nothing_is_lost(self):
        names = [f"Screen{i}" for i in range(20)] + [f"Screen{i}_{s}" for i in range(20) for s in ("SaveSrv", "Prep", "Delete")] + [f"Helper{i}" for i in range(50)]
        plan = self.plan(names, 50)
        self.assertEqual(len(plan), 3)
        self.assertEqual(sorted(u for shard in plan for u in shard), sorted(names))
        for i in range(20):
            home = {k for k, shard in enumerate(plan) if f"Screen{i}" in shard}
            self.assertEqual(home, {k for k, shard in enumerate(plan) if f"Screen{i}_SaveSrv" in shard})

    def test_a_prefix_group_bigger_than_a_shard_is_cut_so_no_analyst_gets_most_of_the_module(self):
        names = [f"Group1_{i}" for i in range(200)] + [f"Group2_{i}" for i in range(100)] + [f"Other{i}" for i in range(86)]
        plan = self.plan(names, 60)
        self.assertLessEqual(max(len(s) for s in plan), 60 + 1)
        self.assertEqual(sorted(u for shard in plan for u in shard), sorted(names))

    def test_a_small_module_is_one_shard_and_the_number_of_shards_is_capped(self):
        self.assertEqual(len(self.plan(["A", "B"])), 1)
        self.assertEqual(len(self.plan([f"U{i}" for i in range(400)], 5)), 12)


def agent_event(prompt, text, agent_id, subagent_type="t2r-security-analyst"):
    return {"hook_event_name": "PostToolUse", "tool_name": "Agent", "tool_use_id": "toolu_" + agent_id,
            "tool_input": {"subagent_type": subagent_type, "prompt": prompt, "description": "audit"},
            "tool_response": {"status": "completed", "agentId": agent_id, "content": text}}


def launch_event(prompt, agent_id):
    return {"hook_event_name": "PostToolUse", "tool_name": "Agent", "tool_use_id": "toolu_L" + agent_id,
            "tool_input": {"subagent_type": "t2r-security-analyst", "prompt": prompt, "description": "audit"},
            "tool_response": {"status": "async_launched", "agentId": agent_id}}


def ret(units, findings=()):
    return json.dumps({"role": "security", "auditedUnits": list(units), "summary": "read " + ",".join(units), "findings": list(findings), "confirmedClean": ["ok " + units[0]]})


class Shards(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.run_ = run_of(self.root)
        self.run_.mkdir()
        w(self.run_ / "units.json", {"units": ["Header", "Login", "Home", "Users"]})
        w(self.run_ / "ledger.json", {"history": []})
        # one apply that changed all four units: a merge then needs a Security return that covers them
        (self.run_ / "applies").mkdir()
        body = " ".join(f'eSpace.ServerActions.Named("{u}").Public = false;' for u in ["Header", "Login", "Home", "Users"])
        w(self.run_ / "applies" / "1.json", {"tool_input": {"code": "eSpace => { " + body + " }"}})
        (self.run_ / "last-apply").write_text("")
        time.sleep(0.05)

    def tearDown(self):
        self._t.cleanup()

    def capture(self, evt):
        r = subprocess.run([sys.executable, str(CAPTURE)], input=json.dumps(evt), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        return r.returncode, r.stderr.strip()

    def read(self, name):
        return json.loads((self.run_ / name).read_text(encoding="utf-8"))

    def shard(self, i, n, units, phase="", aid=None, findings=(), text=None):
        prompt = f"Audit my shard.\nT2R-SHARD: {i}/{n}\n" + (f"T2R-PHASE: {phase}\n" if phase else "")
        return self.capture(agent_event(prompt, ret(units, findings) if text is None else text, aid or f"s{i}{phase or 'm'}"))

    def gate(self):
        r = subprocess.run([sys.executable, str(SCRIPTS / "merge_gate.py")], input=json.dumps({"tool_name": "mcp__s__omlMerge", "tool_input": {}}),
                           capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        return r.returncode, r.stderr.strip()

    def test_the_aggregate_appears_only_when_every_shard_is_in(self):
        self.assertEqual(self.shard(1, 2, ["Header", "Login"])[0], 0)
        self.assertFalse((self.run_ / "security-1.json").exists())
        self.assertTrue((self.run_ / "security-1.shard-1of2.json").exists())
        self.assertEqual(self.gate()[0], 2)                                     # nothing for the gate to read yet
        self.assertEqual(self.shard(2, 2, ["Home", "Users"])[0], 0)
        v = self.read("security-1.json")
        self.assertEqual((v["capturedBy"], v["role"], v["source"], v["shards"]), ("hook", "security", "shards", 2))
        self.assertEqual(v["auditedUnits"], ["Header", "Login", "Home", "Users"])
        self.assertEqual(len(v["confirmedClean"]), 2)
        self.assertEqual(self.gate()[0], 0, self.gate()[1])                      # the union covers every unit merge 1 needs

    def test_reviewed_applies_of_every_shard_are_kept(self):
        self.capture(agent_event("T2R-SHARD: 1/2", json.dumps({**json.loads(ret(["Header", "Login"])), "reviewedApplies": [4]}), "r1"))
        self.capture(agent_event("T2R-SHARD: 2/2", json.dumps({**json.loads(ret(["Home", "Users"])), "reviewedApplies": [4, 6]}), "r2"))
        self.assertEqual(self.read("security-1.json")["reviewedApplies"], [4, 6])

    def test_findings_of_every_shard_are_kept_and_still_block(self):
        bad = {"unit": "Users", "severity": "security", "defect": "leak", "ruleCite": "x", "evidence": "e"}
        self.shard(1, 2, ["Header", "Login"])
        self.shard(2, 2, ["Home", "Users"], findings=[bad])
        self.assertEqual(self.read("security-1.json")["findings"][0]["unit"], "Users")
        rc, err = self.gate()
        self.assertEqual(rc, 2)
        self.assertIn("leak", err)

    def test_a_shard_with_a_malformed_finding_or_unit_writes_no_aggregate(self):
        self.shard(1, 2, ["Header", "Login"], findings=["security: Login writes the password to the log"])
        self.shard(2, 2, ["Home", "Users"])
        self.assertFalse((self.run_ / "security-1.json").exists())             # not laundered into findings: []
        self.assertEqual(self.gate()[0], 2)

    def test_two_different_markers_in_one_prompt_save_the_return_as_unparsed_and_route_nothing(self):
        evt = agent_event("T2R-SHARD: 1/2\nsome text\nT2R-SHARD: 2/2\n", ret(["Header", "Login", "Home", "Users"]), "amb1")
        rc, err = self.capture(evt)
        self.assertEqual(rc, 2)
        self.assertIn("unparsed", err)
        self.assertEqual(list(self.run_.glob("security-*.json")), [])
        evt = agent_event("T2R-PHASE: precheck\nT2R-PHASE: final\n", ret(["Header", "Login", "Home", "Users"]), "amb2")
        self.capture(evt)
        self.assertEqual(list(self.run_.glob("security-*.json")), [])

    def test_a_shard_that_does_not_cover_the_units_still_leaves_the_gate_blocked(self):
        self.shard(1, 2, ["Header"])
        self.shard(2, 2, ["Home", "Users"])
        rc, err = self.gate()
        self.assertEqual(rc, 2)
        self.assertIn("Login", err)

    def test_an_unparsed_shard_writes_no_aggregate(self):
        self.shard(1, 2, ["Header", "Login"])
        rc, err = self.shard(2, 2, ["x"], text="I looked and it is fine")
        self.assertEqual(rc, 2)
        self.assertIn("unparsed", err)
        self.assertFalse((self.run_ / "security-1.json").exists())

    def test_a_shard_older_than_the_last_apply_writes_no_aggregate(self):
        self.shard(1, 2, ["Header", "Login"])
        time.sleep(0.05)
        (self.run_ / "last-apply").write_text("now")
        time.sleep(0.05)
        self.shard(2, 2, ["Home", "Users"])
        self.assertFalse((self.run_ / "security-1.json").exists())
        self.shard(1, 2, ["Header", "Login"], aid="again")                   # the stale shard is re-run
        self.assertEqual(self.read("security-1.json")["auditedUnits"], ["Header", "Login", "Home", "Users"])

    def test_a_css_only_apply_between_shards_does_not_make_the_first_stale(self):
        self.shard(1, 2, ["Header", "Login"])
        time.sleep(0.05)
        w(self.run_ / "applies" / "2.json", {"tool_input": {"code": 'eSpace => { eSpace.Themes.Named("T").StyleSheet += ".a { color: red; }"; }'}})
        (self.run_ / "last-apply").write_text("now")
        time.sleep(0.05)
        self.shard(2, 2, ["Home", "Users"])
        self.assertEqual(self.read("security-1.json")["auditedUnits"], ["Header", "Login", "Home", "Users"])

    def test_a_rerun_shard_replaces_the_old_one(self):
        self.shard(1, 2, ["Header"], aid="first")
        self.shard(2, 2, ["Home", "Users"])
        self.shard(1, 2, ["Header", "Login"], aid="second")
        self.assertEqual(self.read("security-1.json")["auditedUnits"], ["Header", "Login", "Home", "Users"])

    def test_final_phase_shards_make_security_final_not_a_merge_verdict(self):
        # the skill runs no final analyst phase (every audit is before a merge); the hook still keeps one apart from the gate's
        self.shard(1, 2, ["Header", "Login"], phase="final")
        self.assertFalse((self.run_ / "security-final.json").exists())
        self.shard(2, 2, ["Home", "Users"], phase="final")
        self.assertTrue((self.run_ / "security-final.shard-2of2.json").exists())
        self.assertTrue((self.run_ / "security-final.json").exists())
        self.assertFalse((self.run_ / "security-1.json").exists())

    def test_a_final_shard_older_than_the_last_merge_is_not_used(self):
        self.shard(1, 2, ["Header", "Login"], phase="final")
        time.sleep(0.05)
        (self.run_ / "merges.log").write_text("2026-01-01T00:00:00\tapplies=0\tmerged=true\n")
        time.sleep(0.05)
        self.shard(2, 2, ["Home", "Users"], phase="final")
        self.assertFalse((self.run_ / "security-final.json").exists())

    def test_a_marker_that_is_out_of_range_or_malformed_is_ignored(self):
        for i, marker in enumerate(["T2R-SHARD: 5/3", "T2R-SHARD: 0/2", "T2R-SHARD: 1/99", "T2R-SHARD: two/3", "do not write T2R-SHARD: 1/2 inline"]):
            (self.run_ / "security-1.json").unlink(missing_ok=True)
            self.capture(agent_event(f"x\n{marker}", ret(["Header"]), f"m{i}"))
            self.assertTrue((self.run_ / "security-1.json").exists(), marker)
            self.assertEqual(self.read("security-1.json")["auditedUnits"], ["Header"])
        self.assertFalse(list(self.run_.glob("security-*.shard-*")))

    def test_other_agents_and_prechecks_never_make_shards(self):
        self.capture(agent_event("T2R-SHARD: 1/1", ret(["Header"]), "lg", subagent_type="t2r-logic-analyst"))
        self.capture(agent_event("T2R-SHARD: 1/1\nT2R-PHASE: precheck", ret(["Header"]), "pc"))
        self.assertEqual(list(self.run_.glob("security-*.json")), [])

    def test_a_background_shard_is_aggregated_on_subagent_stop(self):
        for i, units in ((1, ["Header", "Login"]), (2, ["Home", "Users"])):
            prompt = f"T2R-SHARD: {i}/2"
            self.capture(launch_event(prompt, f"bg{i}"))
            self.capture({"hook_event_name": "SubagentStop", "agent_id": f"bg{i}", "agent_type": "t2r-security-analyst", "last_assistant_message": ret(units)})
        self.assertEqual(self.read("security-1.json")["auditedUnits"], ["Header", "Login", "Home", "Users"])

    def test_a_subagent_stop_with_only_a_transcript_path_uses_the_handback_message(self):
        for i, units in ((1, ["Header", "Login"]), (2, ["Home", "Users"])):
            tp = self.root / f"agent-{i}.jsonl"
            lines = [{"message": {"role": "user", "content": f"Audit.\nT2R-SHARD: {i}/2\nT2R-PHASE: final"}},
                     {"message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "x"}}]}},
                     {"message": {"role": "assistant", "content": [{"type": "tool_use", "name": "SubagentHandback", "input": {"message": ret(units)}}]}}]
            tp.write_text("\n".join(json.dumps(l) for l in lines), encoding="utf-8")
            rc, err = self.capture({"hook_event_name": "SubagentStop", "agent_id": f"tp{i}", "agent_type": "t2r-security-analyst", "agent_transcript_path": str(tp)})
            self.assertEqual(rc, 0, err)
        v = self.read("security-final.json")
        self.assertEqual((v["phase"], v["source"], v["auditedUnits"]), ("final", "shards", ["Header", "Login", "Home", "Users"]))

    def test_a_subagent_stop_with_no_report_at_all_never_blocks_the_subagent(self):
        rc, err = self.capture({"hook_event_name": "SubagentStop", "agent_id": "empty", "agent_type": "t2r-security-analyst", "agent_transcript_path": str(self.root / "nope.jsonl")})
        self.assertEqual(rc, 0)
        self.assertTrue(self.read("security-1.json")["unparsed"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
