"""Tests for: lambdas passed by reference (the gen/ marker the apply
guard expands and run_log records expanded), the dump additions (destinations, flow OnException, kind lines), the scan's host,
user-records, logout, leftover-block and lost-empty-text rules, the Logic / UI / delta packets, style --in-form, the shorter
repeated errors and reset-run's report on the archived run.

Run from the skill folder:  python -m unittest discover -s tests
Every case runs the real scripts as subprocesses against a throw-away project folder.
"""
import json, os, subprocess, sys, time, unittest
from pathlib import Path

from test_run_rules import APPLY, GUARD, LOG, SAVED, SKILL_DIR, Project, apply_evt, py, tool
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

MECH = {"tool": "Read", "in": {"file_path": "C:\\s\\reference\\model-api-mechanics.md"}}


class LambdaByReference(Project):
    def setUp(self):
        super().setUp()
        (self.run_ / "unit-kinds.json").write_text(json.dumps({"Item_List": "screen", "GetX": "server"}))

    def marker(self):
        c, body, _ = tool(self.root, "gen-dump-all", "--run-dir", self.run_)
        self.assertEqual(c, 0)
        self.assertTrue(body["code"].startswith("//@t2r:file="))
        return body

    def test_a_generator_saves_the_lambda_and_prints_the_marker(self):
        body = self.marker()
        f = Path(body["file"])
        self.assertEqual(f.parent, (self.run_ / "gen").resolve())
        self.assertTrue(f.read_text(encoding="utf-8").startswith("eSpace => {"))
        self.assertEqual(body["chars"], len(f.read_text(encoding="utf-8")))
        c, code, _ = tool(self.root, "gen-dump-all", "--run-dir", self.run_, "--print")
        self.assertTrue(code.startswith("eSpace => {"))

    def test_the_apply_guard_puts_the_lambda_in_place_of_the_marker(self):
        self.log_rows(MECH)
        body = self.marker()
        rc, out, err = py(GUARD, self.root, apply_evt(body["code"]))
        self.assertEqual(rc, 0, err)
        hso = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(hso["hookEventName"], "PreToolUse")
        new = hso["updatedInput"]
        self.assertEqual(new["sessionToken"], "t")
        self.assertEqual(new["input"]["eSpaceName"], "S")
        self.assertEqual(new["input"]["code"], Path(body["file"]).read_text(encoding="utf-8"))
        self.assertNotIn("permissionDecision", hso)  # the user's permission settings still decide

    def test_the_guard_checks_the_expanded_lambda(self):
        self.log_rows(MECH)
        f = self.run_ / "gen" / "1-x.cs"
        f.parent.mkdir()
        f.write_text('eSpace => { eSpace.ServerActions.Named("A").Nodes.First().IsDisabled = true; }', encoding="utf-8")
        rc, _, err = py(GUARD, self.root, apply_evt("//@t2r:file=" + f.as_posix()))
        self.assertEqual(rc, 2)
        self.assertIn("IsDisabled", err)

    def test_a_marker_may_name_only_a_gen_file(self):
        self.log_rows(MECH)
        other = self.root / "x.cs"
        other.write_text("eSpace => { }", encoding="utf-8")
        for ref in (other.as_posix(), (self.run_ / "gen" / ".." / "x.cs").as_posix(), (self.run_ / "gen" / "missing.cs").as_posix()):
            with self.subTest(ref=ref):
                rc, _, err = py(GUARD, self.root, apply_evt("//@t2r:file=" + ref))
                self.assertEqual(rc, 2)

    def test_run_log_records_the_expanded_lambda(self):
        body = self.marker()
        e = {"tool_name": APPLY, "tool_input": {"sessionToken": "t", "eSpaceName": "S", "code": body["code"]}, "tool_response": SAVED}
        r = subprocess.run([sys.executable, str(LOG)], input=json.dumps(e), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads((self.run_ / "applies" / "1.json").read_text())
        self.assertEqual(rec["code"], Path(body["file"]).read_text(encoding="utf-8"))
        self.assertNotIn("sessionToken", rec)


class DumpAdditions(Project):
    def setUp(self):
        super().setUp()
        (self.run_ / "unit-kinds.json").write_text(json.dumps({"Item_List": "screen", "Menu": "block", "GetX": "server"}))

    def test_destinations_and_flow_handlers_in_the_full_reactive_dump(self):
        c, code, _ = tool(self.root, "gen-dump-all", "--run-dir", self.run_, "--print")
        self.assertIn("IDestinationNode", code)
        self.assertIn('fm.Name + " style=" + ((fm.Style) == null ? "" : (fm.Style).Text)', code)   # a Form prints its Style (verified live: "form card")
        self.assertIn('o.Add("kind=flow");', code)
        _, part, _ = tool(self.root, "gen-dump-all", "--run-dir", self.run_, "--names", "Item_List", "--print")
        self.assertNotIn("kind=flow", part)  # a changed-units re-dump reads units, not flows
        (self.run_ / "traditional.json").write_text(json.dumps({"units": {"Item_List": {"kind": "screen"}}}))
        _, trad, _ = tool(self.root, "gen-dump-all", "--run-dir", self.run_, "--traditional", "--print")
        self.assertIn("IDestinationNode", trad)
        self.assertNotIn("kind=flow", trad)

    def test_per_kind_dumps_carry_a_kind_line_and_split_without_nesting(self):
        for args, kind in ((("gen-dump", "--names", "GetX"), "server"), (("gen-dump", "--names", "F", "--client"), "client"),
                           (("gen-dump-ui", "--names", "Menu"), "block"), (("gen-dump-ui", "--names", "Item_List", "--screens"), "screen"),
                           (("gen-dump-scripts", "--names", "jq"), "script")):
            with self.subTest(kind=kind):
                _, code, _ = tool(self.root, *args, "--print")
                self.assertIn(f'o.Add("kind={kind}");', code)
        res = self.root / "r.txt"
        res.write_text(json.dumps({"mutatedOmlPath": "", "exceptionMessage": "### GetX\nkind=server\nfolder= public=False function=False\n"}))
        c, r, _ = tool(self.root, "split-bulk", "--result", res, "--out-dir", self.root / "dumps" / "server")
        self.assertEqual(c, 0)
        self.assertTrue((self.root / "dumps" / "server" / "GetX.txt").is_file())
        self.assertFalse((self.root / "dumps" / "server" / "server").exists())


def server(name, folder="ExposedToClientSide", ins=(), nodes=()):
    return "\n".join([f"### {name}", f"folder={folder} public=False function=False", *(f"IN {n}:{t}" for n, t in ins),
                      *(f"N{i} {t}" for i, t in enumerate(nodes))]) + "\n"


class ReadsNeverThrowEmpty(Project):
    def test_every_generated_read_throws_a_message_even_when_it_finds_nothing(self):
        # a throw with an empty message is taken as a clean save: an empty catalog once became a logged no-op apply
        for args in (("gen-catalog", "--names", "User"), ("gen-dump", "--names", "A"), ("gen-dump", "--client", "--names", "A"),
                     ("gen-dump-ui", "--names", "B"), ("gen-dump-ui", "--traditional", "--names", "B"),
                     ("gen-dump-ui", "--screens", "--names", "S"), ("gen-dump-scripts", "--names", "J")):
            with self.subTest(args=args):
                c, code, err = tool(self.root, *args, "--print")
                self.assertEqual(c, 0, err)
                self.assertIn('"T2R-READ: nothing found"', code)
                self.assertNotRegex(code, r"throw new Exception\(string\.Join")


class ScanRules(Project):
    def setUp(self):
        super().setUp()
        d = self.root / "dumps"
        (d / "server").mkdir(parents=True)
        (d / "screen").mkdir()
        (d / "block").mkdir()
        files = {
            "server/Item_List_GetListSrv.txt": server("Item_List_GetListSrv", nodes=["Start ->1", "CALL_SERVER GetItems action=GetItems args= ->2", "End"]),
            "server/Detail_GetSrv.txt": server("Detail_GetSrv", ins=[("UserId", "User Identifier")],
                                                   nodes=["Start ->1", "AGGREGATE GetUser max=1 src=User filters=User.Id = UserId ->2", "End"]),
            "server/Entity_GetSrv.txt": server("Entity_GetSrv", ins=[("EntityId", "Entity Identifier")],
                                              nodes=["Start ->1", "AGGREGATE GetEntity max=1 src=Entity filters=Entity.Id = EntityId ->2", "End"]),
            "server/GetItems.txt": server("GetItems", folder="", nodes=["Start ->1", 'AGGREGATE GetItems max=StartIndex + MaxRecords src=User filters=User.Is_Active = True ->2', "End"]),
            "server/Profile_GetSrv.txt": server("Profile_GetSrv", nodes=["Start ->1", "AGGREGATE GetMe max=1 src=User filters=User.Id = GetUserId() ->2", "End"]),
            "server/Block1_LogoutSrv.txt": server("Block1_LogoutSrv", nodes=["Start ->1", "CALL_SERVER User_Logout action=User_Logout args= ->2", "End"]),
            "server/Block1_LoadSrv.txt": server("Block1_LoadSrv", nodes=["Start ->1", "End"]),
            "screen/Item_List.txt": "### Item_List\nflow=F public=False\nSCREEN_ACTION Preparation\n  N0 CALL_SERVER Item_List_GetListSrv action=Item_List_GetListSrv args=\nWIDGETS\n  WebBlockInstance Block1 src=Block1 args=\n  WebBlockInstance  src=List_SortColumn args=\n  WebBlockInstance  src=List_SortColumn args=\n",
            "screen/Profile.txt": "### Profile\nflow=F public=False\nSCREEN_ACTION Preparation\n  N0 CALL_SERVER Profile_GetSrv action=Profile_GetSrv args=\nWIDGETS\n  WebBlockInstance Block1 src=Block1 args=\n",
            "screen/Login.txt": "### Login\nflow=F public=False\nWIDGETS\n  WebBlockInstance Block1 src=Block1 args=\n",
            "block/Block1.txt": "### Block1\nflow=F public=True\nSCREEN_ACTION Logout\n  N0 CALL_SERVER Block1_LogoutSrv action=Block1_LogoutSrv args=\nSCREEN_ACTION Load\n  N0 CALL_SERVER Block1_LoadSrv action=Block1_LoadSrv args=\nWIDGETS\n",
        }
        paths = {}
        for rel, text in files.items():
            (d / rel).write_text(text, encoding="utf-8")
            paths[Path(rel).stem] = {"kind": Path(rel).parent.name, "path": str(d / rel)}
        (self.root / "paths.json").write_text(json.dumps(paths))
        (self.root / "trad" / "screen").mkdir(parents=True)
        (self.root / "trad" / "screen" / "Item_List.txt").write_text('### Item_List\nWIDGETS\n  TableRecords T source=x empty="No items to show..." class=\n')
        (self.root / "trad" / "screen" / "Detail.txt").write_text("### Detail\nflow=MainFlow public=False roles=Registered\nIN UserId:User Identifier default=\nPREPARATION\n")
        (self.root / "trad" / "screen" / "Entity.txt").write_text("### Entity\nflow=MainFlow public=False roles=Registered\nPREPARATION\n")
        (self.root / "traditional.json").write_text(json.dumps({
            "units": {"Item_List": {"kind": "screen", "roles": "R1"}, "Profile": {"kind": "screen", "roles": "R1"},
                      "Detail": {"kind": "screen", "roles": "R1"}, "Entity": {"kind": "screen", "roles": "R1"},
                      "Login": {"kind": "screen", "roles": "R0"}, "Block1": {"kind": "block"}},
            "roleSets": {"R0": ["Anonymous", "Registered"], "R1": ["Registered"]}}))

    def scan(self, paths=True):
        dumps = self.root / "dumps"
        if not paths:  # server dumps only, in a folder of their own: no screen or block dump tells where an action runs
            dumps = self.root / "server-only"
            (dumps / "server").mkdir(parents=True, exist_ok=True)
            for f in (self.root / "dumps" / "server").glob("*.txt"):
                (dumps / "server" / f.name).write_text(f.read_text())
        args = ["scan", "--dumps", dumps, "--traditional-json", self.root / "traditional.json", "--out-dir", self.root / "scan"]
        if paths:
            args += ["--paths", self.root / "paths.json", "--traditional-dumps", self.root / "trad"]
        c, r, err = tool(self.root, *args)
        self.assertIn(c, (0, 1), err)
        return r, json.loads((self.root / "scan" / "gate-plan.json").read_text())

    def test_access_the_traditional_module_already_gave_is_inherited_and_keeps_its_roles(self):
        r, plan = self.scan()
        by = {f["unit"]: f["class"] for f in r["findings"] if f["class"].startswith("id-input")}
        self.assertEqual(by, {"Detail_GetSrv": "id-input-inherited", "Entity_GetSrv": "id-input-unscoped"})
        cond = {n: plan["conds"][k]["cond"] for n, k in plan["entries"]}
        signin = "GetUserId() <> NullIdentifier()"
        for n in ("Detail_GetSrv", "Entity_GetSrv", "Item_List_GetListSrv", "Profile_GetSrv"):
            self.assertEqual(cond[n], signin, n)   # the Traditional Registered role, copied: never a new role
        self.assertFalse(any("Check" in str(c["cond"]) for c in plan["conds"].values()))
        self.assertNotIn("user-records-no-role", r["byClass"])

    def test_a_block_action_takes_the_roles_of_the_screens_it_runs_on(self):
        r, plan = self.scan()
        skipped = {s["action"]: s["reason"] for s in plan["skipped"]}
        self.assertIn("Block1_LoadSrv", skipped)  # the Block1 block also renders on Login, which is open to Anonymous
        self.assertIn("Login", skipped["Block1_LoadSrv"])
        self.assertNotIn("Profile", skipped["Block1_LoadSrv"])
        r, plan = self.scan(paths=False)
        cond = {n: plan["conds"][k]["cond"] for n, k in plan["entries"]}
        self.assertIsNone(cond["Block1_LoadSrv"])  # without the Reactive dumps nothing tells where the block runs

    def test_a_sign_in_gate_on_a_logout_ends_instead_of_raising(self):
        (self.root / "dumps" / "screen" / "Login.txt").unlink()
        paths = json.loads((self.root / "paths.json").read_text())
        del paths["Login"]
        (self.root / "paths.json").write_text(json.dumps(paths))
        r, plan = self.scan()
        key = dict(plan["entries"])["Block1_LogoutSrv"]
        self.assertEqual(plan["conds"][key], {"cond": "GetUserId() <> NullIdentifier()", "deny": "end", "why": plan["conds"][key]["why"]})
        other = dict(plan["entries"])["Block1_LoadSrv"]
        self.assertEqual(plan["conds"][other]["deny"], "raise")

    def test_an_action_only_role_protected_screens_call_needs_no_gate(self):
        for scr, line in (("Item_List", "ROLES anonymous=False roles=Registered"), ("Profile", "ROLES anonymous=False roles=Registered,Manager")):
            f = self.root / "dumps" / "screen" / f"{scr}.txt"
            f.write_text(f.read_text().replace("flow=F public=False\n", f"flow=F public=False\n{line}\n"))
        r, plan = self.scan()
        guarded = {g["action"] for g in plan["screenGuarded"]}
        self.assertEqual(guarded, {"Item_List_GetListSrv"})   # the platform checks the Item_List screen's roles on its server calls
        self.assertNotIn("Item_List_GetListSrv", dict(plan["entries"]))
        self.assertNotIn(("exposed-no-gate", "Item_List_GetListSrv"), {(f["class"], f["unit"]) for f in r["findings"]})
        cond = {n: plan["conds"][k]["cond"] for n, k in plan["entries"]}
        self.assertEqual(cond["Profile_GetSrv"], "GetUserId() <> NullIdentifier()")   # a role the Traditional screen lacked: keep the gate
        self.assertNotIn("Block1_LogoutSrv", guarded)    # a block's action: blocks have no roles of their own
        self.assertIn("Detail_GetSrv", cond)       # no screen dump calls it: unknown, keep the gate
        r, plan = self.scan(paths=False)
        self.assertEqual(plan["screenGuarded"], [])    # without the screen dumps nothing shows who calls it

    def test_the_scan_finds_the_dumps_without_a_paths_file(self):
        c, r, err = tool(self.root, "scan", "--dumps", self.root / "dumps" / "server", "--traditional-json", self.root / "traditional.json",
                         "--traditional-dumps", self.root / "trad", "--out-dir", self.root / "scan")
        self.assertIn("leftover-block", r["byClass"])
        plan = json.loads((self.root / "scan" / "gate-plan.json").read_text())
        self.assertIn("Block1_LoadSrv", {s["action"] for s in plan["skipped"]})

    def test_anonymous_screen_flags_only_real_anonymous_access(self):
        r, _ = self.scan()
        self.assertNotIn("anonymous-screen", r["byClass"])   # "ROLES anonymous=False roles=Registered" is not a finding
        login = self.root / "dumps" / "screen" / "Login.txt"
        login.write_text(login.read_text().replace("flow=F public=False\n", "flow=F public=False\nROLES anonymous=False roles=Anonymous,Registered\n"))
        users = self.root / "dumps" / "screen" / "Item_List.txt"
        users.write_text(users.read_text().replace("flow=F public=False\n", "flow=F public=False\nROLES anonymous=False roles=Registered\n"))
        r, _ = self.scan()
        self.assertEqual([f["unit"] for f in r["findings"] if f["class"] == "anonymous-screen"], ["Login"])

    def test_catalog_from_scan_reads_a_saved_tool_result(self):
        res = self.root / "r.txt"
        res.write_text(json.dumps({"exceptionMessage": "(System)/User -> Password:Text, Email:Email", "stdoutOutput": "",
                                   "validationMessages": [{"message": "x"}], "mutatedOmlPath": ""}))
        c, r, err = tool(self.root, "catalog-from-scan", "--scan-output", res, "--out", self.root / "cat.json")
        self.assertEqual(c, 0, err)
        cat = json.loads((self.root / "cat.json").read_text())
        self.assertEqual(cat["strip"], {"User": {"Password": {"type": "Text", "blank": '""'}}})
        self.assertEqual(cat["review"], {"User": {"Email": "Email"}})

    def test_a_form_drawn_as_a_card_is_flagged(self):
        users = self.root / "dumps" / "screen" / "Item_List.txt"
        users.write_text(users.read_text() + '  Form Form1 style="form card"\n  Form ItemForm style=\n')
        r, _ = self.scan()
        hits = [f for f in r["findings"] if f["class"] == "form-card-style"]
        self.assertEqual([(f["unit"], f["evidence"].split(" has")[0]) for f in hits], [("Item_List", "Form Form1")])

    def test_leftover_blocks_and_a_lost_empty_message(self):
        r, _ = self.scan()
        by = {(f["class"], f["unit"]): f["evidence"] for f in r["findings"]}
        self.assertIn("2 List_SortColumn", by[("leftover-block", "Item_List")])
        self.assertIn("No items to show...", by[("lost-empty-text", "Item_List")])
        (self.root / "dumps" / "screen" / "Item_List.txt").write_text(
            (self.root / "dumps" / "screen" / "Item_List.txt").read_text() + '  Text text="No items to show..."\n')
        r, _ = self.scan()
        self.assertNotIn("lost-empty-text", r["byClass"])


class RolePackets(Project):
    def setUp(self):
        super().setUp()
        d = self.run_ / "dumps"
        for side in ("reactive", "traditional"):
            for kind, name, text in (("screen", "Item_List", "### Item_List\nSCREEN_ACTION P\n  N0 Start ->1\nWIDGETS\n  Container C\n"),
                                     ("screen", "Login", "### Login\nSCREEN_ACTION P\nWIDGETS\n  Button B\n"),
                                     ("server", "Item_List_GetSrv", "### Item_List_GetSrv\nfolder= public=False function=False\nN0 CALL_SERVER X action=GetItems args=\n"),
                                     ("server", "GetItems", "### GetItems\nfolder= public=False function=False\nN0 Start ->1\n")):
                if side == "traditional" and kind == "server":
                    continue
                (d / side / kind).mkdir(parents=True, exist_ok=True)
                (d / side / kind / f"{name}.txt").write_text(text)
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Item_List", "Login", "Item_List_GetSrv", "GetItems"]}))
        (self.run_ / "validation.json").write_text(json.dumps({"errors": [{"unit": "Login", "path": "/x", "detail": "bad"}], "warnings": []}))

    def build(self, *extra):
        c, r, err = tool(self.root, "build-packets", "--run-dir", self.run_, "--units", self.run_ / "units.json", "--reactive-dumps",
                         self.run_ / "dumps" / "reactive", "--traditional-dumps", self.run_ / "dumps" / "traditional", "--module", "M",
                         "--traditional", "T", "--skill-dir", SKILL_DIR, *extra)
        self.assertEqual(c, 0, err)
        return r

    def test_the_logic_packet_leaves_the_widgets_of_clean_screens_out(self):
        r = self.build("--role", "logic")
        pk = json.loads(Path(r["packets"][0]).read_text())
        self.assertEqual(pk["role"], "logic-errors")
        u = {x["name"]: x for x in pk["units"]}
        self.assertEqual(set(u), {"Item_List", "Login", "Item_List_GetSrv", "GetItems"})
        view = Path(u["Item_List"]["reactiveDumpPath"]).read_text()
        self.assertIn("SCREEN_ACTION P", view)
        self.assertNotIn("Container C", view)
        self.assertIn("Container C", Path(u["Item_List"]["fullReactiveDumpPath"]).read_text())
        self.assertNotIn("Container C", Path(u["Item_List"]["traditionalDumpPath"]).read_text())
        self.assertIn("Button B", Path(u["Login"]["reactiveDumpPath"]).read_text())  # a unit with a validation error: the full dump
        self.assertEqual([m["unit"] for m in pk["validation"]], ["Login"])
        self.assertTrue(any(f.endswith("README.md") for f in pk["ruleFiles"]))

    def test_the_ui_packet_holds_screens_and_blocks_and_asks_for_visible_changes(self):
        r = self.build("--role", "ui")
        pk = json.loads(Path(r["packets"][0]).read_text())
        self.assertEqual(pk["role"], "ui-best-practices")
        self.assertEqual(sorted(x["name"] for x in pk["units"]), ["Item_List", "Login"])
        self.assertTrue(any(f.endswith("ui-fidelity.md") for f in pk["ruleFiles"]))
        self.assertIn("form card", pk["note"])

    def test_a_later_ui_packet_holds_only_the_ui_touched_units(self):
        (self.run_ / "changed.json").write_text(json.dumps({"everyUnit": False, "units": ["Item_List", "Item_List_GetSrv"], "uiTouched": ["Item_List"]}))
        r = self.build("--role", "ui", "--changed", self.run_ / "changed.json")
        pk = json.loads(Path(r["packets"][0]).read_text())
        self.assertEqual([x["name"] for x in pk["units"]], ["Item_List"])

    def test_a_delta_security_packet_takes_the_changed_units_and_their_neighbours(self):
        (self.run_ / "changed.json").write_text(json.dumps({"everyUnit": False, "units": ["Item_List_GetSrv"], "reviewApplies": []}))
        r = self.build("--scope", "delta", "--changed", self.run_ / "changed.json")
        pk = json.loads(Path(r["packets"][0]).read_text())
        self.assertEqual(sorted(x["name"] for x in pk["units"]), ["GetItems", "Item_List_GetSrv"])


class SmallerFixes(Project):
    def test_a_default_button_outside_a_form_gets_no_is_default(self):
        c, r, _ = tool(self.root, "style", "--widget", "Button", "--style", '"Button Is_Default"', "--in-form", "no")
        self.assertEqual((r["style"], r["setProperties"]), ('"btn btn-primary"', {}))
        self.assertIn("Form", r["note"])
        c, r, _ = tool(self.root, "style", "--widget", "Button", "--style", '"Button Is_Default"', "--in-form", "yes")
        self.assertEqual(r["setProperties"], {"IsDefault": "True"})

    def test_an_error_already_shown_comes_back_as_one_line(self):
        val = [{"id": "E1", "type": "Error", "message": "broken", "ownerKey": "k2", "ownerPath": "/b"}]
        def post():
            e = {"tool_name": APPLY, "tool_input": {"input": {"eSpaceName": "S", "code": "eSpace => { }"}}, "tool_response": {**SAVED, "validationMessages": val}}
            r = subprocess.run([sys.executable, str(LOG)], input=json.dumps(e), capture_output=True, text=True,
                               env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
            return json.loads(r.stdout)["hookSpecificOutput"]["updatedMCPToolOutput"]
        first = post()
        self.assertEqual([v["id"] for v in first["validationMessages"]], ["E1"])
        val.append({"id": "E2", "type": "Error", "message": "new", "ownerKey": "k3", "ownerPath": "/c"})
        second = post()
        self.assertEqual([v["id"] for v in second["validationMessages"]], ["E2"])
        self.assertEqual(second["validationSummary"]["openErrors"], ["broken @ /b"])
        self.assertEqual(second["validationSummary"]["errors"], 2)

    def test_reset_run_says_what_the_archived_run_left_open(self):
        (self.run_ / "reads").mkdir()
        (self.run_ / "reads" / "1.txt").write_text("x")
        (self.run_ / "module.json").write_text('{"key": "k-1"}')
        c, r, _ = tool(self.root, "reset-run")
        self.assertEqual((c, r["readsInArchived"], r["appliesInArchived"]), (0, 1, 0))
        self.assertIn("startOmlEditSession", r["editSessions"])


CAPTURE, FGUARD, GATE = (SKILL_DIR / "scripts" / n for n in ("capture_return.py", "file_guard.py", "merge_gate.py"))
VALIDATE = "mcp__servicestudio__getValidationMessages"


class HooksAndGates(Project):
    """Hook and gate behaviour: validation.json from the hook, the needsTraditional gate, inheritedDesign in the change log, the Read
    guard on saved dumps, one hardening apply, apply-summary on the hook's validation.json."""
    MSGS = [{"ownerPath": "/Common/LayoutTopMenu/Layouts/Main/Tag", "type": "Error", "id": "E1", "message": "bad tag", "ownerKey": "k1"},
            {"ownerPath": "/Block1_RunSrv/Node/ToolName", "type": "Error", "id": "E2", "message": "unknown", "ownerKey": "k2"},
            {"ownerPath": "/Common/Item_List", "type": "Warning", "id": "W1", "message": "roles", "ownerKey": "k3"},
            {"ownerPath": "/X", "type": "Info", "id": "I1", "message": "info", "ownerKey": "k4"}]

    def post_validation(self):
        e = {"tool_name": VALIDATE, "tool_input": {"input": {"eSpaceName": "S"}}, "tool_response": {"validationMessages": self.MSGS}}
        r = subprocess.run([sys.executable, str(LOG)], input=json.dumps(e), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_the_hook_saves_validation_in_the_shape_the_tools_read(self):
        (self.run_ / "units.json").write_text(json.dumps({"units": ["LayoutTopMenu", "Block1_RunSrv", "Item_List"]}))
        self.assertIn("validation.json", self.post_validation())
        v = json.loads((self.run_ / "validation.json").read_text())
        self.assertEqual([m["unit"] for m in v["errors"]], ["LayoutTopMenu", "Block1_RunSrv"])
        self.assertEqual([m["unit"] for m in v["warnings"]], ["Item_List"])
        (self.run_ / "applies").mkdir()
        (self.run_ / "applies" / "1.json").write_text("{}")
        self.post_validation()
        self.assertTrue((self.run_ / "validation-latest.json").is_file())  # after the first saving apply the baseline stays
        res = self.root / "r.json"
        res.write_text(json.dumps({"mutatedOmlPath": "C:/o.oml", "exceptionMessage": "", "validationMessages": self.MSGS[:1]}))
        c, out, err = tool(self.root, "apply-summary", res, "--baseline", self.run_ / "validation.json")
        self.assertEqual(out["newVsBaseline"]["count"], 0, err)

    def post_exposure(self, module, response):
        e = {"tool_name": "mcp__servicestudio__getDataExposure", "tool_input": {"input": {"eSpaceName": module}}, "tool_response": response}
        r = subprocess.run([sys.executable, str(LOG)], input=json.dumps(e), capture_output=True, text=True,
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_the_hook_keeps_the_newest_data_exposure_where_the_security_packet_points(self):
        # the packet named <run>/dataexposure.json, which nothing wrote: two audits lost a read on it
        mj = self.run_ / "module.json"
        mod = json.loads(mj.read_text(encoding="utf-8")) if mj.is_file() else {}
        mj.write_text(json.dumps({**mod, "name": "S"}), encoding="utf-8")
        body = {"entities": [{"name": "Customer", "attributes": ["Name", "Email"]}]}
        self.assertIn("dataexposure.json", self.post_exposure("S", [{"type": "text", "text": json.dumps(body)}]))
        self.assertEqual(json.loads((self.run_ / "dataexposure.json").read_text(encoding="utf-8")), body)
        self.post_exposure("OtherModule", {"entities": []})                 # a producer's read is not the run's module
        self.assertEqual(json.loads((self.run_ / "dataexposure.json").read_text(encoding="utf-8")), body)
        self.post_exposure("S", "not json at all")
        self.assertEqual(json.loads((self.run_ / "dataexposure.json").read_text(encoding="utf-8")), {"text": "not json at all"})

    def test_build_packets_resolves_units_from_paths_and_refuses_an_unusable_file(self):
        d = self.run_ / "dumps" / "reactive" / "block"
        d.mkdir(parents=True)
        (d / "LayoutTopMenu.txt").write_text("### LayoutTopMenu\nWIDGETS\n")
        (self.run_ / "units.json").write_text(json.dumps({"units": ["LayoutTopMenu"]}))
        args = ("build-packets", "--run-dir", self.run_, "--units", self.run_ / "units.json", "--reactive-dumps", self.run_ / "dumps" / "reactive",
                "--role", "logic", "--module", "M", "--traditional", "T", "--skill-dir", SKILL_DIR)
        (self.run_ / "validation.json").write_text(json.dumps({"errors": [{"ownerPath": "/Common/LayoutTopMenu/Tag", "detail": "bad"}], "warnings": []}))
        c, r, err = tool(self.root, *args)
        self.assertEqual(c, 0, err)
        self.assertEqual([m["unit"] for m in json.loads(Path(r["packets"][0]).read_text())["validation"]], ["LayoutTopMenu"])
        (self.run_ / "validation.json").write_text(json.dumps({"errors": [{"detail": "no unit, no path"}], "warnings": []}))
        c, _, err = tool(self.root, *args)
        self.assertEqual(c, 2)
        self.assertIn("empty validation slice", err)

    def gate_with_question(self):
        (self.run_ / "units.json").write_text(json.dumps({"units": ["Login"]}))
        (self.run_ / "ledger.json").write_text(json.dumps({"history": []}))
        (self.run_ / "returns").mkdir(exist_ok=True)
        (self.run_ / "returns" / "t2r-ui-analyst-a1.json").write_text(json.dumps({
            "role": "ui-best-practices", "capturedBy": "hook", "agentType": "t2r-ui-analyst",
            "findings": [{"unit": "Login", "severity": "warning", "defect": "x", "needsTraditional": "does Enter submit?"}]}))
        time.sleep(0.05)
        (self.run_ / "security-1.json").write_text(json.dumps({"role": "security", "auditedUnits": ["Login"], "findings": [], "capturedBy": "hook"}))
        return py(GATE, self.root, {"tool_name": "mcp__servicestudio__omlMerge", "tool_input": {"input": {"eSpaceName": "S", "mutatedOmlPath": "C:/o.oml"}}})

    def test_the_gate_waits_for_an_answer_to_needs_traditional(self):
        rc, _, err = self.gate_with_question()
        self.assertEqual(rc, 2)
        self.assertIn("needsTraditional", err)
        (self.run_ / "changelog.md").write_text("traditional: Login — runtime test checks Enter-to-submit\n")
        rc, _, err = self.gate_with_question()
        self.assertEqual(rc, 0, err)

    def test_inherited_design_lands_in_the_change_log_once(self):
        (self.run_ / "changelog.md").write_text("module: S\n")
        ret = {"role": "security", "auditedUnits": ["Item_List"], "findings": [], "inheritedDesign": [
            {"unit": "Item_List_GetSrv", "what": "any signed-in user lists all users", "traditionalEvidence": "Item_List is Registered",
             "recommendation": "a role, if the developer wants one"}]}
        for aid in ("s1", "s2"):
            evt = {"hook_event_name": "PostToolUse", "tool_name": "Agent", "tool_use_id": "toolu_" + aid,
                   "tool_input": {"subagent_type": "t2r-security-analyst", "prompt": "audit\nT2R-PHASE: merge", "description": "audit"},
                   "tool_response": {"status": "completed", "agentId": aid, "content": json.dumps(ret)}}
            r = subprocess.run([sys.executable, str(CAPTURE)], input=json.dumps(evt), capture_output=True, text=True,
                               env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
            self.assertEqual(r.returncode, 0, r.stderr)
        log = (self.run_ / "changelog.md").read_text(encoding="utf-8")
        self.assertEqual(log.count("inherited: Item_List_GetSrv — any signed-in user lists all users"), 1)

    def test_the_manager_cannot_read_a_whole_saved_dump(self):
        (self.run_ / "reads").mkdir()
        f = self.run_ / "reads" / "3.txt"
        f.write_text("x" * 6000)
        read = lambda **kw: py(FGUARD, self.root, {"tool_name": "Read", "tool_input": {"file_path": str(f), **kw.pop("ti", {})}, **kw})[0]
        self.assertEqual(read(), 2)
        self.assertEqual(read(ti={"limit": 40}), 0)
        self.assertEqual(read(agent_id="sub"), 0)
        f.write_text("short")
        self.assertEqual(read(), 0)

    def test_gates_and_strips_in_one_lambda(self):
        (self.root / "g.json").write_text(json.dumps({"conds": {"G1": {"cond": "GetUserId() <> NullIdentifier()", "deny": "raise"}}, "entries": [["A_Srv", "G1"]]}))
        (self.root / "s.json").write_text(json.dumps([{"action": "B", "outVar": "List", "list": "List", "fields": [["User.Password", "\"\""]]}]))
        c, code, err = tool(self.root, "gen-gate", "--plan", self.root / "g.json", "--strip-plan", self.root / "s.json", "--scoped", "--print")
        self.assertEqual(c, 0, err)
        self.assertTrue(code.startswith("eSpace => {") and code.rstrip().endswith("}"))
        self.assertIn('Label = "Role gate"', code)
        self.assertIn("Strip ", code)
        self.assertEqual(code.count("eSpace =>"), 1)


class NodePlacement(Project):
    """Generated splices keep the converter's layout: they make room locally instead of dropping a node onto another one or
    re-laying the whole flow (the servicestudio-mcp-oml skill, "Inserting into an existing flow")."""
    def plans(self):
        (self.root / "g.json").write_text(json.dumps({"conds": {"G1": {"cond": "GetUserId() <> NullIdentifier()", "deny": "raise"}}, "entries": [["A_Srv", "G1"]]}))
        (self.root / "s.json").write_text(json.dumps([{"action": "B", "outVar": "List", "list": "List", "fields": [["User.Password", '""']]}]))

    def test_gates_and_strips_make_room_and_do_not_relayout(self):
        self.plans()
        for args in (("gen-gate", "--plan", self.root / "g.json"), ("gen-gate", "--plan", self.root / "g.json", "--scoped"),
                     ("gen-strip", "--plan", self.root / "s.json")):
            with self.subTest(args=args[0] + " ".join(map(str, args[3:]))):
                c, code, err = tool(self.root, *args, "--print")
                self.assertEqual(c, 0, err)
                for bad in ("ConnectedBelow", "ToTheRightOf", "qu.Enqueue"):
                    self.assertNotIn(bad, code)
                self.assertRegex(code, r"VerticalPosition >= ry\w*\)\.ToList\(\)\) \{ q\w* *\.VerticalPosition \+= row")
                self.assertIn("1828", code)   # a branch target goes one column to the right, in the freed row

    def test_node_check_lists_overlapping_pairs(self):
        c, code, _ = tool(self.root, "gen-node-check", "--print")
        self.assertIn("NODE-CHECK", code)
        self.assertIn("new string[] {  }", code)   # no names: every action of the module
        c, code, _ = tool(self.root, "gen-node-check", "--names", "Item_List,Login_LoginSrv", "--print")
        self.assertIn('"Item_List", "Login_LoginSrv"', code)


if __name__ == "__main__":
    unittest.main()
