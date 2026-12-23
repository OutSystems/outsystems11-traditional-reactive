"""Tests for the converter leftovers a run may delete (gen-leftovers, converter_leftovers.py), the lost-wiring gap for an unused
converter `*Srv`, the guards around the delete (apply guard, merge gate) and the dump templates' event links.

Run from the skill folder:  python -m unittest discover -s tests
"""
import json, os, sys, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SKILL / "scripts"))
from test_run_rules import Project, py, tool, apply_evt, GUARD  # noqa: E402
import converter_leftovers as L  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)


def unused(name, kind="IClientAction"):
    return {"id": "UnusedUserAction", "type": "Warning", "ownerType": kind, "ownerPath": f"/{name}", "message": "Unused user action"}


def mock(name):
    return {"id": "Reminder", "type": "Warning", "ownerType": "ICommentNode", "ownerPath": f"/{name}/TODO: Mock of server function {name}",
            "detail": f"TODO: Mock of server function {name}"}


MSGS = [unused("GetCount"), mock("GetCount"), unused("GetIcon"), mock("GetLabel"),          # GetLabel: a mock something still calls
        unused("GetAllColors", "IServerAction"), unused("GetAllSizes", "IServerAction"),      # GetAllSizes: the Traditional module has it
        unused("GetLegacy", "IServerAction"), unused("Mine", "IClientAction"),
        unused("UnitA_RefreshSrv", "IServerAction"),
        {"id": "Reminder", "type": "Warning", "ownerType": "ICommentNode", "ownerPath": "/GetLabel/TODO x", "detail": "TODO x"}]


class Base(Project):
    def seed(self, msgs=MSGS, trad=("GetAllSizes", "GetLegacy", "GetCount")):
        (self.run_ / "apply-results").mkdir(exist_ok=True)
        (self.run_ / "apply-results" / "1.json").write_text(json.dumps({"exceptionMessage": "", "validationMessages": msgs}))
        (self.run_ / "traditional.json").write_text(json.dumps({"units": {**{n: {"kind": "server"} for n in trad},
                                                                          "UnitA": {"kind": "block"}}}))
        (self.run_ / "units.json").write_text(json.dumps({"units": ["UnitA", "Mine"], "createdByApply": {"Mine": 1}}))


class Candidates(Base):
    def test_only_converter_leftovers_are_candidates(self):
        self.seed()
        c = L.candidates(self.run_)
        self.assertEqual(c["client"], ["GetCount", "GetIcon"])
        self.assertEqual(c["server"], ["GetAllColors"])
        why = {k["name"]: k["why"] for k in c["kept"]}
        self.assertIn("Traditional", why["GetAllSizes"])
        self.assertIn("Traditional", why["GetLegacy"])
        self.assertIn("created by this run", why["Mine"])
        self.assertIn("lost wiring", why["UnitA_RefreshSrv"])
        self.assertEqual(c["stillReferencedStandIns"], ["GetLabel"])

    def test_without_the_traditional_inventory_nothing_is_a_candidate(self):
        self.seed()
        (self.run_ / "traditional.json").unlink()
        self.assertIn("error", L.candidates(self.run_))

    def test_the_newest_validation_wins(self):
        self.seed()
        time.sleep(0.05)
        (self.run_ / "validation-latest.json").write_text(json.dumps({"errors": [], "warnings": [unused("Other")]}))
        self.assertEqual(L.candidates(self.run_)["client"], ["Other"])


class Lambda(unittest.TestCase):
    def test_parse_accepts_only_the_generated_text(self):
        code = L.lambda_text(["A"], ["GetAllB"], "apply")
        self.assertEqual(L.parse(code)["server"], ["GetAllB"])
        self.assertEqual(L.parse(code.replace("\n", "\r\n"))["mode"], "apply")
        for bad in (code.replace("c.Delete();", "c.Delete(); eSpace.Screens.First().Delete();"),
                    code.replace('"GetAllB"', '"GetAllB", "Login"'),                     # digest no longer matches
                    code.replace("!nm.StartsWith(\"GetAll\")", "false")):
            self.assertIsNone(L.parse(bad))

    def test_the_probe_ends_in_a_throw_and_the_apply_does_not(self):
        import apply_guard
        self.assertTrue(apply_guard.is_read_only(L.lambda_text(["A"], [], "probe")))
        self.assertFalse(apply_guard.is_read_only(L.lambda_text(["A"], [], "apply")))

    def test_the_merge_gate_counts_only_the_apply_as_changing_no_unit(self):
        import merge_gate, t2r_tools
        classify = lambda code: merge_gate.classify_apply([code], [], t2r_tools.fastpath, t2r_tools._scan, t2r_tools.covers)
        self.assertEqual(classify(L.lambda_text(["A"], ["GetAllB"], "apply"))[0], "fastpath")
        tampered = L.lambda_text(["A"], ["GetAllB"], "apply").replace("s.Delete();", "s.Delete(); eSpace.ServerActions.Named(\"Login\").Delete();")
        self.assertNotEqual(classify(tampered)[0], "fastpath")

    def test_the_gate_reads_the_fast_path_from_a_real_apply_record(self):
        # the gate passes every string of applies/<n>.json (eSpaceName, code, imports), not only the code
        import merge_gate, t2r_tools
        code = L.lambda_text(["A"], ["GetAllB"], "apply")
        classify = lambda rec: merge_gate.classify_apply(list(merge_gate.strings(rec)), [], t2r_tools.fastpath, t2r_tools._scan,
                                                         t2r_tools.covers)
        self.assertEqual(classify({"input": {"eSpaceName": "M", "code": code, "imports": []}}), ("fastpath", set(), ["converter leftovers"]))
        self.assertEqual(classify({"input": {"eSpaceName": "My Module", "code": code, "imports": ["System.Linq"]}})[0], "fastpath")
        for rec in ({"input": {"eSpaceName": "M", "code": code, "imports": ["System; class X { }"]}},      # an import that carries code
                    {"input": {"eSpaceName": "M", "code": code, "note": code}},                          # the lambda twice
                    {"input": {"eSpaceName": "M", "code": code, "codeRefError": "the marker's file (gen/x.cs) is gone"}}):
            self.assertNotEqual(classify(rec)[2], ["converter leftovers"], rec)


class Guard(Base):
    MECH = {"tool": "Read", "in": {"file_path": "/s/reference/model-api-mechanics.md"}}
    PROC = {"tool": "Read", "in": {"file_path": "/s/reference/manager-procedures.md"}}

    def setUp(self):
        super().setUp()
        self.seed()
        self.log_rows(self.MECH, self.PROC)

    def probe(self, c):
        (self.run_ / "reads").mkdir(exist_ok=True)
        (self.run_ / "reads" / "1.txt").write_text(f"T2R-LEFTOVERS-PROBE {L.digest(c, ['GetAllColors'])}\nwould delete:\nGetCount (client action, converter mock)\nkept:\n")

    def test_the_apply_waits_for_its_probe(self):
        code = L.lambda_text(["GetCount"], ["GetAllColors"], "apply")
        rc, _, err = py(GUARD, self.root, apply_evt(code))
        self.assertEqual(rc, 2)
        self.assertIn("probe", err)
        self.probe(["GetCount"])
        rc, _, err = py(GUARD, self.root, apply_evt(code))
        self.assertEqual(rc, 0, err)

    def test_a_saving_apply_after_the_probe_needs_a_new_probe(self):
        self.probe(["GetCount"])
        time.sleep(0.05)
        (self.run_ / "last-apply").write_text("x")
        rc, _, err = py(GUARD, self.root, apply_evt(L.lambda_text(["GetCount"], ["GetAllColors"], "apply")))
        self.assertEqual(rc, 2)

    def test_a_traditional_server_action_is_refused(self):
        rc, _, err = py(GUARD, self.root, apply_evt(L.lambda_text([], ["GetAllSizes"], "apply")))
        self.assertEqual(rc, 2)
        self.assertIn("GetAllSizes", err)


class Command(Base):
    def test_probe_then_apply(self):
        self.seed()
        rc, body, err = tool(self.root, "gen-leftovers", "--run-dir", self.run_)
        self.assertEqual(rc, 0, err)
        self.assertEqual(body["mode"], "probe")
        self.assertTrue(json.loads((self.run_ / "leftovers.json").read_text())["client"])
        rc, _, err = tool(self.root, "gen-leftovers", "--run-dir", self.run_, "--apply")
        self.assertEqual(rc, 2)
        (self.run_ / "reads").mkdir(exist_ok=True)
        (self.run_ / "reads" / "1.txt").write_text(f"T2R-LEFTOVERS-PROBE {body['digest']}\nwould delete:\n")
        rc, body, err = tool(self.root, "gen-leftovers", "--run-dir", self.run_, "--apply")
        self.assertEqual(rc, 0, err)
        self.assertEqual(L.parse(Path(body["file"]).read_text(encoding="utf-8"))["mode"], "apply")

    def test_nothing_to_delete_exits_1(self):
        self.seed(msgs=[unused("GetLegacy", "IServerAction")])
        self.assertEqual(tool(self.root, "gen-leftovers", "--run-dir", self.run_)[0], 1)

    def test_the_report_lists_what_an_apply_deleted(self):
        self.seed()
        code = L.lambda_text(["GetCount"], ["GetAllColors"], "apply")
        (self.run_ / "applies").mkdir()
        (self.run_ / "applies" / "2.json").write_text(json.dumps({"input": {"code": code}}))
        (self.run_ / "apply-results" / "2.json").write_text(json.dumps({"exceptionMessage": "", "validationMessages": []}))
        (self.run_ / "reads").mkdir()
        (self.run_ / "reads" / "1.txt").write_text(f"T2R-LEFTOVERS-PROBE {L.digest(['GetCount'], ['GetAllColors'])}\nwould delete:\n"
                                                   "GetCount (client action, converter mock)\nGetAllColors (server action, converter GetAll<Entity>)\nkept:\n")
        self.assertEqual(L.deleted(self.run_), ["GetCount (client action, converter mock)", "GetAllColors (server action, converter GetAll<Entity>)"])
        import render_report
        rows = dict(render_report.record_lists({"deletedLeftovers": L.deleted(self.run_)}))["Unused units left in place"]
        self.assertTrue(any("GetAllColors" in r for r in rows))


class LostWiring(Base):
    def dump(self, owner, text, kind="block"):
        d = self.run_ / "dumps" / "traditional" / kind
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{owner}.txt").write_text(text)

    def test_an_unused_srv_maps_to_its_traditional_action(self):
        self.dump("UnitA", "### UnitA\nPREPARATION\n  N0 End\nSCREEN_ACTION Refresh\n  N0 End\nWIDGETS\n")
        w = L.lost_wiring(self.run_, [unused("UnitA_RefreshSrv", "IServerAction"), unused("UnitA_PreparationSrv", "IServerAction")])
        self.assertEqual([(x["owner"], x["action"]) for x in w], [("UnitA", "Refresh"), ("UnitA", "Preparation")])

    def test_a_name_cut_at_50_characters_still_maps(self):
        self.dump("UnitWithAVeryLongName_ForTheCutAtFifty", "### x\nPREPARATION\nWIDGETS\n")
        w = L.lost_wiring(self.run_, [unused("UnitWithAVeryLongName_ForTheCutAtFifty_PreparatSrv", "IServerAction")])
        self.assertEqual(w[0]["action"], "Preparation")

    def test_the_longest_unit_name_owns_an_unplaced_srv(self):
        # no Traditional dump places the action, so the owner comes from the unit names: Item_Edit, not Item, owns Item_Edit_SaveSrv,
        # whatever order the names come in
        for names in (["Item", "Item_Edit"], ["Item_Edit", "Item"], {"Item", "Item_Edit", "Other"}):
            w = L.lost_wiring(self.run_, [unused("Item_Edit_SaveSrv", "IServerAction")], names)
            self.assertEqual((w[0]["owner"], w[0]["action"]), ("Item_Edit", None), names)

    def test_error_groups_gets_the_gap(self):
        import t2r_extra
        self.dump("UnitA", "### UnitA\nSCREEN_ACTION Refresh\nWIDGETS\n")
        v = self.run_ / "validation.json"
        v.write_text(json.dumps({"errors": [], "warnings": [unused("UnitA_RefreshSrv", "IServerAction")]}))
        gaps = [g for g in t2r_extra.completeness_gaps(self.run_, v, {"UnitA"}) if g["symbol"] == "lost-wiring"]
        self.assertEqual(gaps[0]["unit"], "UnitA")
        self.assertIn("UnitA/Refresh", gaps[0]["detail"])


class DroppedUse(Base):
    """A converter mock nothing calls in Reactive, which the Traditional module used: the conversion dropped that use (a chart's
    ChartFormat argument in a real run), so it is no leftover but a lost-use gap."""

    def trad(self, unit, text):
        d = self.run_ / "dumps" / "traditional" / "block"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{unit}.txt").write_text(text)

    def test_a_mock_the_traditional_module_used_is_kept(self):
        self.seed()
        self.trad("BarChart", "### BarChart\nWIDGETS\n  WebBlockInstance  src=ColumnChart args=ChartFormat=GetIcon(ShowValues:False);Height=\n")
        self.trad("GetCount", "### GetCount\nGetCount(x)\n")                     # its own dump does not count
        c = L.candidates(self.run_)
        self.assertEqual(c["client"], ["GetCount"])
        why = {k["name"]: k["why"] for k in c["kept"]}
        self.assertIn("BarChart", why["GetIcon"])
        self.assertIn("lost-use", why["GetIcon"])
        self.assertEqual(L.traditional_uses(self.run_, "GetCount"), [])

    def test_error_groups_keeps_it_as_a_lost_use_gap(self):
        import t2r_extra
        self.trad("BarChart", "### BarChart\nWIDGETS\n  WebBlockInstance  src=ColumnChart args=ChartFormat=ChartFormat_Init(ShowValues:False)\n")
        v = self.run_ / "validation.json"
        v.write_text(json.dumps({"errors": [], "warnings": [mock("ChartFormat_Init"), mock("GetCount")]}))
        reported = []
        gaps = t2r_extra.completeness_gaps(self.run_, v, {"ChartFormat_Init", "GetCount"}, unused={"ChartFormat_Init", "GetCount"}, reported=reported)
        self.assertEqual([(g["id"], g["symbol"]) for g in gaps], [("gap:lost-use:ChartFormat_Init", "lost-use")])
        self.assertIn("BarChart", gaps[0]["detail"])
        self.assertEqual([r["unit"] for r in reported], ["GetCount"])            # unused and never used in Traditional: left in place


class Templates(unittest.TestCase):
    def test_the_dumps_print_the_event_links(self):
        import t2r_extra
        trad = (SKILL / "reference" / "templates" / "uidump-traditional.cs").read_text(encoding="utf-8")
        react = (SKILL / "reference" / "templates" / "uidump-reactive.cs").read_text(encoding="utf-8")
        self.assertIn('"Notify->" + dest(bi.OnNotify.Destination)', trad)
        self.assertIn('" onclick=" + dest(ct.OnClick.Destination)', trad)
        for w in ("ct", "xe", "im", "ic"):
            self.assertIn(f"evs({w}.Events)", react)
        g = {"block": ["A"], "screen": ["B"], "server": ["C"], "client": ["D"], "script": []}
        self.assertIn("evs(ct.Events)", t2r_extra.combined_lambda(False, g))
        self.assertIn("OnNotify", t2r_extra.combined_lambda(True, g))


if __name__ == "__main__":
    unittest.main()
