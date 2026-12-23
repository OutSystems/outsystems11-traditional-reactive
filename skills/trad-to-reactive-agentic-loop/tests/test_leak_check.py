"""Tests for the leak sweep: `t2r_tools leak-check` (a script over every server action), the merge gate's rule for it, the flagged units
joining the Security audit's scope, and the hook-protected files.

Run from the skill folder:  python -m unittest discover -s tests
"""
import json, sys, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SKILL / "scripts"))
from test_run_rules import Project, py, tool  # noqa: E402
from test_run_changes import server  # noqa: E402
from test_merge_gate import GateCase, w, APPLY, LOGIN, MERGE, GATE  # noqa: E402
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
from t2r_layout import run_of, state_of, project_file  # noqa: E402  (tests/t2r_layout.py)
PUBLISH = {"tool_name": "mcp__servicestudio__omlPublish", "tool_input": {}}

CATALOG = {"strip": {"User": {"Password": {"type": "Text", "blank": '""'}}}, "review": {}}
LEAKY = server("Items_GetSrv", nodes=["Start ->1", "AGGREGATE GetUsers max=10 src=User filters=User.Is_Active = True ->2", "End"]).replace(
    "N0 Start", "OUT List:User Record List\nN0 Start")
CLEAN = server("Ping_Srv", nodes=["Start ->1", "End"])


class LeakCheck(Project):
    def setUp(self):
        super().setUp()
        self.dumps = self.run_ / "dumps" / "reactive"
        (self.dumps / "server").mkdir(parents=True)

    def seed(self, **units):
        for n, text in units.items():
            (self.dumps / "server" / f"{n}.txt").write_text(text, encoding="utf-8")
        (self.run_ / "units.json").write_text(json.dumps({"units": list(units)}))
        (self.run_ / "catalog.json").write_text(json.dumps(CATALOG))

    def leak(self):
        c, r, err = tool(self.root, "leak-check", "--run-dir", self.run_)
        return c, r, err

    def test_it_needs_a_catalog(self):
        self.seed(Ping_Srv=CLEAN)
        (self.run_ / "catalog.json").unlink()
        c, _, err = self.leak()
        self.assertNotEqual(c, 0)
        self.assertIn("catalog.json", err)

    def test_a_list_output_with_a_sensitive_column_is_flagged_with_a_narrow_structure_remedy(self):
        self.seed(Items_GetSrv=LEAKY, Ping_Srv=CLEAN)
        c, r, err = self.leak()
        self.assertEqual(c, 0, err)
        self.assertEqual([f["unit"] for f in r["flagged"]], ["Items_GetSrv"])
        self.assertIn("narrow output structure", r["flagged"][0]["remedy"])
        self.assertEqual(r["status"], "flagged")
        saved = json.loads((self.run_ / "leak-check.json").read_text())
        self.assertEqual(saved["flagged"][0]["unit"], "Items_GetSrv")

    def test_a_clean_module_writes_a_clean_result(self):
        self.seed(Ping_Srv=CLEAN)
        c, r, err = self.leak()
        self.assertEqual((c, r["flagged"], r["status"]), (0, [], "clean"))

    def test_the_flagged_units_are_read_by_the_next_audit(self):
        import t2r_extra
        self.seed(Items_GetSrv=LEAKY, Ping_Srv=CLEAN)
        self.leak()
        self.assertEqual(t2r_extra.leak_flagged(self.run_), ["Items_GetSrv"])


NARROW = {"User": {"Id": "Identifier", "Name": "Text"}}


def producer(name, assign, folder="Folder1_Item_Edit"):
    """A producer as the dump prints it: an aggregate on User and the assignment of its output list."""
    return (f"### {name}\nfolder={folder} public=False function=False\nIN StartIndex:Integer\nOUT List:User Record List\nOUT Count:Long Integer\n"
            f"N0 ASSIGN[Output Variables] {assign} ->1\nN1 End\nN2 Start ->3\nN3 AGGREGATE GetUsers max=null src=User filters=User.Is_Active = True ->0\n")


MAPPED = "List = GetUsers.List mapTo { User.Id: User.Id, User.Name: User.Name }; Count = GetUsers.Count"
WHOLE = "List = GetUsers.List; Count = GetUsers.Count"


class NarrowCase(Project):
    """The narrowed producers must not be flagged again because the dump prints the type as `User Record List`; and a retype that left
    the output's mapTo without the User loses the labels and ids without a single validation error."""

    def setUp(self):
        super().setUp()
        self.dumps = self.run_ / "dumps" / "reactive"
        (self.dumps / "server").mkdir(parents=True)
        (self.dumps / "screen").mkdir()

    def seed(self, narrow=None, screen=None, **units):
        for n, text in units.items():
            (self.dumps / "server" / f"{n}.txt").write_text(text, encoding="utf-8")
        if screen is not None:
            (self.dumps / "screen" / "Home.txt").write_text(screen, encoding="utf-8")
        (self.run_ / "units.json").write_text(json.dumps({"units": list(units)}))
        (self.run_ / "catalog.json").write_text(json.dumps({**CATALOG, **({"narrow": narrow} if narrow else {})}))

    def leak(self):
        c, r, err = tool(self.root, "leak-check", "--run-dir", self.run_)
        self.assertEqual(c, 0, err)
        return r


class NarrowStructure(NarrowCase):
    def test_an_output_mapped_by_attributes_without_the_sensitive_one_is_clean(self):
        self.seed(Get_Srv=producer("Get_Srv", MAPPED))
        self.assertEqual(self.leak()["flagged"], [])

    def test_the_same_output_assigned_whole_is_still_flagged(self):
        self.seed(Get_Srv=producer("Get_Srv", WHOLE))
        self.assertEqual([f["unit"] for f in self.leak()["flagged"]], ["Get_Srv"])

    def test_a_mapping_that_carries_the_sensitive_attribute_is_flagged(self):
        self.seed(Get_Srv=producer("Get_Srv", MAPPED.replace("User.Name: User.Name", "User.Password: User.Password")))
        self.assertEqual([f["unit"] for f in self.leak()["flagged"]], ["Get_Srv"])

    def test_a_retyped_output_whose_mapto_lacks_the_entity_or_an_attribute_is_flagged(self):
        # after the retype the platform wrote `mapTo { Item: Item }` with no User: empty labels, validation clean
        self.seed(narrow=NARROW, No_User=producer("No_User", "List = GetUsers.List mapTo { Item: Item }; Count = GetUsers.Count"),
                  Half=producer("Half", "List = GetUsers.List mapTo { User.Id: User.Id }; Count = GetUsers.Count"),
                  Whole=producer("Whole", "List = GetUsers.List mapTo { User: User }; Count = GetUsers.Count"),
                  Full=producer("Full", MAPPED))
        r = self.leak()
        by = {f["unit"]: f for f in r["flagged"]}
        # Whole maps the entire User, Password included: the ordinary unstripped-output rule flags it, not the narrow one
        self.assertEqual(sorted(by), ["Half", "No_User", "Whole"])
        self.assertEqual(by["Half"]["class"], "unmapped-narrow")
        self.assertNotIn("class", by["Whole"])
        self.assertIn("['Name']", by["Half"]["evidence"])
        self.assertIn("nothing", by["No_User"]["evidence"])

    def test_only_what_a_client_call_reaches_holds_the_gate(self):
        screen = "### Home\nSCREEN_ACTION Load\n  N0 CALL_SERVER Get_Srv action=Get_Srv args= ->1\n"
        self.seed(screen=screen, Get_Srv=producer("Get_Srv", WHOLE), Inner_Srv=producer("Inner_Srv", WHOLE))
        r = self.leak()
        self.assertEqual([f["unit"] for f in r["flagged"]], ["Get_Srv"])
        self.assertEqual([f["unit"] for f in r["serverOnly"]], ["Inner_Srv"])
        self.assertEqual(r["status"], "flagged")
        self.assertIn("server-only", r["next"])
        import t2r_extra
        self.assertEqual(t2r_extra.leak_flagged(self.run_), ["Get_Srv"])   # the audit and the gate read only the gating ones

    def test_a_module_with_no_client_dump_is_judged_whole(self):
        self.seed(Get_Srv=producer("Get_Srv", WHOLE), Inner_Srv=producer("Inner_Srv", WHOLE))
        r = self.leak()
        self.assertEqual(sorted(f["unit"] for f in r["flagged"]), ["Get_Srv", "Inner_Srv"])
        self.assertEqual(r["serverOnly"], [])

    # An output can be assigned on several branches; the one that sends the whole record decides. A mapTo on the first assignment
    # does not make the whole output look narrow.
    TWO_BRANCHES = ("### Two_Srv\nfolder=Folder1_Item_Edit public=False function=False\nOUT List:User Record List\n"
                    "N0 ASSIGN[Safe] List = GetUsers.List mapTo { User.Id: User.Id, User.Name: User.Name } ->1\n"
                    "N1 ASSIGN[Whole] List = GetAllUsers.List ->2\nN2 End\nN3 Start ->0\n"
                    "N4 AGGREGATE GetUsers max=null src=User ->5\nN5 AGGREGATE GetAllUsers max=null src=User ->0\n")

    def test_a_second_assignment_that_sends_the_whole_record_is_not_hidden_by_a_mapped_first_one(self):
        self.seed(Two_Srv=self.TWO_BRANCHES)
        self.assertEqual([f["unit"] for f in self.leak()["flagged"]], ["Two_Srv"])
        # the order of the two assignments does not matter
        whole_first = self.TWO_BRANCHES.replace("List = GetUsers.List mapTo", "List = GetAllUsers.List mapTo").replace(
            "N1 ASSIGN[Whole] List = GetAllUsers.List ->2", "N1 ASSIGN[Whole] List = GetUsers.List ->2")
        self.seed(Two_Srv=whole_first)
        self.assertEqual([f["unit"] for f in self.leak()["flagged"]], ["Two_Srv"])
        # both assignments mapped to the narrow attributes: clean
        both_mapped = self.TWO_BRANCHES.replace("List = GetAllUsers.List ->2", "List = GetAllUsers.List mapTo { User.Id: User.Id, User.Name: User.Name } ->2")
        self.seed(Two_Srv=both_mapped)
        self.assertEqual(self.leak()["flagged"], [])

    def test_every_assignment_of_a_retyped_output_must_map_every_attribute(self):
        half = self.TWO_BRANCHES.replace("List = GetAllUsers.List ->2", "List = GetAllUsers.List mapTo { User.Id: User.Id } ->2")
        self.seed(narrow=NARROW, Half_Srv=half.replace("Two_Srv", "Half_Srv"))
        flagged = self.leak()["flagged"]
        self.assertEqual([(f["unit"], f["class"]) for f in flagged], [("Half_Srv", "unmapped-narrow")])
        self.assertIn("['Name']", flagged[0]["evidence"])

    def seed_client(self, screen_unit_kind=True, **units):
        self.seed(screen="### Home\nSCREEN_ACTION Load\n  N0 CALL_SERVER Get_Srv action=Get_Srv args= ->1\n", **units)
        if screen_unit_kind:   # the run's lists name the screen, so its dump is one the module has to have current
            (self.run_ / "units.json").write_text(json.dumps({"units": [*units, "Home"]}))
            (self.run_ / "unit-kinds.json").write_text(json.dumps({**{u: "server" for u in units}, "Home": "screen"}))

    def test_a_missing_screen_dump_stops_the_check_instead_of_hiding_a_client_call(self):
        # the screen that calls Get_Srv has no dump: Get_Srv would look as if nothing calls it and be reported as server-only
        self.seed_client(Get_Srv=producer("Get_Srv", WHOLE))
        (self.dumps / "screen" / "Home.txt").unlink()
        (self.dumps / "screen" / "Other.txt").write_text("### Other\nSCREEN_ACTION Load\n  N0 End\n", encoding="utf-8")
        c, r, err = tool(self.root, "leak-check", "--run-dir", self.run_)
        self.assertNotEqual(c, 0)
        self.assertIn("Home", err)
        self.assertIn("out of date or missing", err)

    def test_a_client_dump_that_cannot_be_read_stops_the_check(self):
        self.seed(screen="### Home\nSCREEN_ACTION Load\n  N0 End\n", Get_Srv=producer("Get_Srv", WHOLE))
        (self.dumps / "screen" / "Broken.txt").mkdir()   # a path the check cannot read as a dump
        c, r, err = tool(self.root, "leak-check", "--run-dir", self.run_)
        self.assertNotEqual(c, 0)
        self.assertIn("cannot be read", err)
        self.assertIn("Broken", err)

    def test_a_public_server_action_nothing_here_calls_still_gates_because_other_modules_can(self):
        screen = "### Home\nSCREEN_ACTION Load\n  N0 CALL_SERVER Get_Srv action=Get_Srv args= ->1\n"
        self.seed(screen=screen, Get_Srv=producer("Get_Srv", WHOLE),
                  Shared_Srv=producer("Shared_Srv", WHOLE).replace("public=False", "public=True"), Inner_Srv=producer("Inner_Srv", WHOLE))
        r = self.leak()
        self.assertEqual(sorted(f["unit"] for f in r["flagged"]), ["Get_Srv", "Shared_Srv"])
        self.assertEqual([f["unit"] for f in r["serverOnly"]], ["Inner_Srv"])

    def test_catalog_from_scan_keeps_the_narrow_section_when_run_again_without_narrow(self):
        scan = self.root / "scan.txt"
        scan.write_text("(System)/User -> Password:Text, Name:Text\n", encoding="utf-8")
        out = self.root / "cat.json"
        self.assertEqual(tool(self.root, "catalog-from-scan", "--scan-output", scan, "--out", out, "--narrow", "User=Id:Identifier,Name:Text")[0], 0)
        c, r, err = tool(self.root, "catalog-from-scan", "--scan-output", scan, "--out", out)
        self.assertEqual(c, 0, err)
        self.assertEqual(json.loads(out.read_text())["narrow"], NARROW)
        self.assertTrue(r["narrowKeptFromThePreviousFile"])
        # a new --narrow replaces it
        tool(self.root, "catalog-from-scan", "--scan-output", scan, "--out", out, "--narrow", "User=Id:Identifier")
        self.assertEqual(json.loads(out.read_text())["narrow"], {"User": {"Id": "Identifier"}})

    def test_catalog_from_scan_reads_a_result_the_host_saved_as_text_blocks_or_a_string(self):
        line = "(System)/User -> Password:Text, Name:Text\n"
        for label, payload in (("blocks", [{"type": "text", "text": line}]), ("string", line), ("message", {"exceptionMessage": line})):
            with self.subTest(label):
                scan = self.root / f"scan-{label}.json"
                scan.write_text(json.dumps(payload), encoding="utf-8")
                out = self.root / f"cat-{label}.json"
                c, r, err = tool(self.root, "catalog-from-scan", "--scan-output", scan, "--out", out)
                self.assertEqual(c, 0, err)
                self.assertEqual(r["stripEntities"], {"User": ["Password"]})

    def test_catalog_from_scan_writes_the_narrow_section_and_checks_the_types(self):
        scan = self.root / "scan.txt"
        scan.write_text("(System)/User -> Password:Text, Name:Text\n", encoding="utf-8")
        out = self.root / "cat.json"
        c, r, err = tool(self.root, "catalog-from-scan", "--scan-output", scan, "--out", out, "--narrow", "User=Id:Identifier,Name:Text")
        self.assertEqual(c, 0, err)
        self.assertEqual(json.loads(out.read_text())["narrow"], NARROW)
        self.assertEqual(r["narrow"], {"User": ["Id", "Name"]})
        for bad in ("User=Id", "User=Id:Guid", "=Id:Text"):
            with self.subTest(bad):
                self.assertNotEqual(tool(self.root, "catalog-from-scan", "--scan-output", scan, "--out", out, "--narrow", bad)[0], 0)


WRAPPER = ("### Wrapper_Srv\nfolder=ExposedToClientSide public=False function=False\nIN Items:Count, List, StartIndex Record\n"
           "OUT Out_Items:Count, List, StartIndex Record\nN0 Start ->1\n"
           "N1 CALL_SERVER GetItems action=GetItemsServerAction args=StartIndex=Items.StartIndex ->2\n"
           "N2 ASSIGN[Assign GetItemsServerAction to Items] Items.List = GetItems.List ->3\n"
           "N3 ASSIGN[Output Variables] Out_Items = Items ->4\nN4 End\n")


class GenNarrow(NarrowCase):
    def plan(self):
        return json.loads((self.run_ / "scan" / "narrow-plan.json").read_text())

    def seed_module(self, screens=True):
        self.seed(narrow=NARROW, screen=("### Home\nSCREEN_ACTION Load\n  N0 CALL_SERVER Wrapper_Srv action=Wrapper_Srv args= ->1\n" if screens else None),
                  Wrapper_Srv=WRAPPER, GetItemsServerAction=producer("GetItemsServerAction", WHOLE.replace("GetUsers", "GetItems")).replace(
                      "AGGREGATE GetUsers", "AGGREGATE GetItems"), Internal_Srv=producer("Internal_Srv", WHOLE))

    def gen(self, *extra):
        c, code, err = tool(self.root, "gen-narrow", "--run-dir", self.run_, *extra, "--print")
        return c, code, err

    def test_the_scope_is_what_the_client_reaches_and_the_mapto_is_written_for_the_query_output(self):
        self.seed_module()
        c, code, err = self.gen()
        self.assertEqual(c, 0, err)
        plan = self.plan()
        self.assertEqual(plan["serverScope"], ["GetItemsServerAction", "Wrapper_Srv"])
        self.assertEqual(plan["clientCalled"], ["Wrapper_Srv"])
        self.assertEqual(plan["screens"], ["Home"])
        self.assertEqual(plan["mapTo"], [{"unit": "GetItemsServerAction", "label": "Output Variables", "index": 0, "of": 2,
                                          "expression": "GetItems.List mapTo { User.Id: User.Id, User.Name: User.Name }"}])
        self.assertIn('var srv = new HashSet<string> { "GetItemsServerAction", "Wrapper_Srv" };', code)
        self.assertNotIn("Internal_Srv", code)   # no client call reaches it: it keeps the whole entity
        self.assertIn('eSpace.ServerActions.Named("GetItemsServerAction").Nodes.OfType<OutSystems.Model.Logic.Nodes.IAssignNode>().Single(x => x.Label == "Output Variables");', code)
        self.assertIn('mn0.Assignments.Count() != 2', code)
        self.assertIn('mn0.Assignments.ElementAt(0).SetValue("GetItems.List mapTo { User.Id: User.Id, User.Name: User.Name }");', code)
        # each attribute takes the type the entity's own attribute has: a foreign key's Identifier is another entity's, not User's
        self.assertIn('var at0_0 = ent0.Attributes.FirstOrDefault(x => x.Name == "Id");', code)
        self.assertIn('new Tuple<string, OutSystems.Model.Types.ITypeSignature>("Id", at0_0.DataType)', code)
        self.assertIn('new Tuple<string, OutSystems.Model.Types.ITypeSignature>("Name", at0_1.DataType)', code)
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
        import sandbox_check
        self.assertEqual(sandbox_check.violations(code), [])   # no helper delegate, no Tuple.Create, no while (restricted sandbox)
        self.assertNotIn("ent0.IdentifierType", code)
        self.assertNotIn("eSpace.GetAllDescendantsOfType", code)   # never a sweep of the whole module

    def test_by_default_it_is_a_probe_that_saves_nothing_and_with_the_counts_it_guards_the_apply(self):
        self.seed_module()
        _, code, _ = self.gen()
        self.assertIn('throw new Exception("PROBE: would retype "', code)
        _, code, _ = self.gen("--expect", "12", "--expect-maps", "1")
        self.assertNotIn("PROBE", code)
        self.assertIn("if (n != 12 || m != 1)", code)
        self.assertIn("not saved", code)

    def test_an_output_that_already_maps_every_attribute_needs_no_edit(self):
        self.seed_module()
        (self.dumps / "server" / "GetItemsServerAction.txt").write_text(
            producer("GetItemsServerAction", MAPPED.replace("GetUsers", "GetItems")).replace("AGGREGATE GetUsers", "AGGREGATE GetItems"), encoding="utf-8")
        self.gen()
        self.assertEqual(self.plan()["mapTo"], [])

    def test_a_retyped_output_that_lost_its_user_gets_a_complete_mapto(self):
        self.seed_module()
        (self.dumps / "server" / "GetItemsServerAction.txt").write_text(
            producer("GetItemsServerAction", "List = GetItems.List mapTo { Item: Item }; Count = GetItems.Count").replace(
                "AGGREGATE GetUsers", "AGGREGATE GetItems"), encoding="utf-8")
        self.gen()
        self.assertEqual([e["expression"] for e in self.plan()["mapTo"]], ["GetItems.List mapTo { User.Id: User.Id, User.Name: User.Name }"])

    @staticmethod
    def owner_unit(src, typ="User Record List"):
        return ("### GetItemsServerAction\nfolder=Folder1 public=False function=False\nOUT Owner:%s\n"
                "N0 ASSIGN[Output Variables] Owner = %s ->1\nN1 End\nN2 Start ->3\nN3 AGGREGATE GetItems max=1 src=User ->0\n" % (typ, src))

    def test_a_row_taken_from_a_query_gets_the_mapto_and_one_entity_of_a_row_is_left_for_hand(self):
        self.seed_module()
        target = self.dumps / "server" / "GetItemsServerAction.txt"
        target.write_text(self.owner_unit("GetItems.List.Current"), encoding="utf-8")
        self.gen()
        self.assertEqual([e["expression"] for e in self.plan()["mapTo"]], ["GetItems.List.Current mapTo { User.Id: User.Id, User.Name: User.Name }"])
        # the entity inside the row: the target is the narrow structure itself, so the list's entries do not apply
        target.write_text(self.owner_unit("GetItems.List.Current.User", "User Record"), encoding="utf-8")
        c, _, err = self.gen()
        self.assertEqual(c, 0, err)
        self.assertEqual(self.plan()["mapTo"], [])
        self.assertEqual([(m["unit"]) for m in self.plan()["manual"]], ["GetItemsServerAction"])
        self.assertIn("hand-written mapTo", err)

    def test_a_query_list_taken_into_a_variable_of_a_screen_is_listed_for_review(self):
        # the lambda writes a mapTo only on server outputs; a screen's own assignment from a query keeps the whole entity flowing
        self.seed_module()
        (self.dumps / "screen" / "Home.txt").write_text(
            "### Home\nSCREEN_ACTION Load\n  N0 CALL_SERVER Wrapper_Srv action=Wrapper_Srv args= ->1\n"
            "  N1 ASSIGN[] Users = GetUsers.List ->2\n  N2 ASSIGN[] Items = Wrapper_Srv.List ->3\n"
            "  N3 ASSIGN[] Ok = GetUsers.List mapTo { User.Id: User.Id, User.Name: User.Name } ->4\n  N4 ASSIGN[] Count = GetUsers.Count ->5\n", encoding="utf-8")
        c, _, err = self.gen()
        self.assertEqual(c, 0, err)
        self.assertEqual(self.plan()["clientReview"], [{"unit": "Home", "assignment": "Users = GetUsers.List"}])
        self.assertIn("clientReview", err)

    def test_an_assignment_it_cannot_find_by_label_is_left_for_hand_and_said_so(self):
        self.seed_module()
        (self.dumps / "server" / "GetItemsServerAction.txt").write_text(
            producer("GetItemsServerAction", WHOLE.replace("GetUsers", "GetItems")).replace("ASSIGN[Output Variables]", "ASSIGN[]").replace(
                "AGGREGATE GetUsers", "AGGREGATE GetItems"), encoding="utf-8")
        c, code, err = self.gen()
        self.assertEqual(c, 0, err)
        self.assertIn("hand-written mapTo", err)
        self.assertEqual(self.plan()["mapTo"], [])
        self.assertEqual([m["unit"] for m in self.plan()["manual"]], ["GetItemsServerAction"])
        self.assertNotIn(".SetValue(", code)

    def test_it_needs_a_narrow_section_with_types_and_client_dumps(self):
        self.seed_module()
        (self.run_ / "catalog.json").write_text(json.dumps(CATALOG))
        c, _, err = self.gen()
        self.assertNotEqual(c, 0)
        self.assertIn("narrow", err)
        self.seed_module(screens=False)
        (self.dumps / "screen" / "Home.txt").unlink(missing_ok=True)
        c, _, err = self.gen()
        self.assertNotEqual(c, 0)
        self.assertIn("screen, block or client action dumps", err)


class LeakGate(GateCase):
    """The gate, for a run with Reactive dumps."""
    SEED_APPLY = True

    def setUp(self):
        super().setUp()
        (self.run_ / "dumps" / "reactive").mkdir(parents=True)
        # the static checks ran after every apply of these cases (merge_gate.static_gate; tests/test_enforced_steps.py tests it)
        w(self.run_ / "static-checks.json", {"selector-check": {"at": time.time() + 3600}, "script-risks": {"at": time.time() + 3600}})
        self.verdict(1, auditedUnits=["Header", "Login"], findings=[])
        time.sleep(0.05)

    def leak_file(self, flagged=()):
        w(self.run_ / "leak-check.json", {"flagged": [{"unit": u} for u in flagged], "status": "flagged" if flagged else "clean"})

    def exposure(self, failed=False):
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"tool": "mcp__servicestudio__getDataExposure", "t": time.time(), "failed": failed}) + "\n")

    def test_merge_one_needs_the_leak_check(self):
        self.deny("no leak-check.json", "leak-check")

    def test_a_leak_check_older_than_the_last_apply_is_refused(self):
        self.leak_file()
        time.sleep(0.05)
        self.post(APPLY, LOGIN)
        self.verdict(1, auditedUnits=["Header", "Login"], findings=[])
        self.exposure()
        self.deny("stale leak-check", "older than the last apply")

    def test_the_merge_needs_no_exposure_read(self):
        # getDataExposure reads the live module, so before the merge it cannot see the applies: the read is asked for at the publish
        self.leak_file()
        self.allow("a clean sweep is enough for the merge")

    def publish(self):
        return self.gate(PUBLISH)

    def merged(self):
        time.sleep(0.05)
        with open(self.run_ / "merges.log", "a", encoding="utf-8") as f:
            f.write("2026-01-01T00:00:00\tapplies=1\tmerged=true\n")
        time.sleep(0.05)

    def assert_publish(self, rc_wanted, msg, needle=None):
        rc, err = self.publish()
        self.assertEqual(rc, rc_wanted, f"{msg}: {err}")
        if needle:
            self.assertIn(needle, err)

    def test_the_publish_needs_an_exposure_read_after_the_last_merge(self):
        self.exposure()                       # read before the merge: it saw the module without the applies
        self.merged()
        self.assert_publish(2, "a read from before the merge", "getDataExposure")
        self.exposure()
        self.assert_publish(0, "a read after the merge")
        self.merged()
        self.assert_publish(2, "a later merge needs a read of its own", "after the last merge")

    def test_a_publish_with_no_merge_or_no_dumps_needs_no_read(self):
        self.assert_publish(0, "nothing merged yet")
        self.merged()
        import shutil
        shutil.rmtree(self.run_ / "dumps")
        self.assert_publish(0, "a run with no dumps")

    def test_a_failed_exposure_call_means_the_tool_is_unavailable(self):
        self.merged()
        self.exposure(failed=True)
        self.assert_publish(0, "the host has no getDataExposure")

    def exposure_row(self, **row):
        with open(self.run_ / "decision-log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"tool": "mcp__servicestudio__getDataExposure", "t": time.time(), **row}) + "\n")

    def test_a_failure_that_says_nothing_about_the_tool_does_not_waive_the_exposure_read(self):
        self.merged()
        self.exposure_row(failed=True, t=1.0)   # long before the merge
        self.assert_publish(2, "a failed call from before the merge", "getDataExposure")
        self.exposure_row(failed=True, out="Error: -32002 This tool requires a valid session token")   # the token, not the tool
        self.assert_publish(2, "a rejected session token is the manager's to retry", "getDataExposure")
        self.exposure_row(failed=True, out="tool not found")
        self.assert_publish(0, "a failure after the merge that is not the token: the host has no such tool")

    def test_a_flagged_unit_needs_a_clean_audit_that_covers_it(self):
        self.leak_file(["Orphan"])
        self.exposure()
        self.deny("flagged unit never audited", "Orphan")
        self.verdict(1, auditedUnits=["Header", "Login", "Orphan"], findings=[])
        self.allow("the audit covers the flagged unit")

    def test_a_run_without_dumps_is_not_swept(self):
        import shutil
        shutil.rmtree(self.run_ / "dumps")
        self.allow("no dumps, nothing to sweep")


class HardeningLogOnce(unittest.TestCase):
    def test_a_later_return_logs_only_the_new_pairs(self):
        import tempfile, capture_return
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            capture_return.log_hardening(run, {"hardening": [{"unit": "A", "class": "x"}]})
            capture_return.log_hardening(run, {"hardening": [{"unit": "A", "class": "x"}, {"unit": "B", "class": "x"}]})
            lines = (run / "changelog.md").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertIn("1 unit(s): B", lines[1])
            self.assertEqual(json.loads((run / "hardening.json").read_text()), {"x": ["A", "B"]})


class GuardedFiles(unittest.TestCase):
    def test_the_manager_cannot_write_the_leak_check_or_hardening_file(self):
        import tempfile
        FG = SKILL / "scripts" / "file_guard.py"
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (run_of(root)).mkdir()
            for name in ("leak-check.json", "hardening.json"):
                rc, _, err = py(FG, root, {"hook_event_name": "PreToolUse", "tool_name": "Write",
                                           "tool_input": {"file_path": str(run_of(root) / name), "content": "{}"}})
                self.assertEqual(rc, 2, name)


if __name__ == "__main__":
    unittest.main()
