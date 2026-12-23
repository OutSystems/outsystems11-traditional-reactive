"""Integrity checks for reference/ and reference/rules/: links resolve, named helper commands exist, and the facts that
could contradict each other have one answer. Standard library only.
Run: python -m unittest discover -s tests (from the skill folder)."""
import re, unittest
from pathlib import Path
import sys as _sys, os as _os; _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))  # noqa: E401,E402
import t2r_layout  # noqa: E402,F401  (tests/t2r_layout.py: scripts start from their compiled files)

SKILL = Path(__file__).resolve().parent.parent
REF = SKILL / "reference"
RULES = REF / "rules"

# The t2r_tools subcommands (the interface contract of scripts/t2r_tools.py). A rule may only name one of these.
T2R_COMMANDS = {"ident", "style", "icon", "cluster", "fastpath", "cache-bust", "check-runtime", "slice",
                "reset-run", "final-audit", "render-report", "check-analyst", "compare",
                "gen-dump", "gen-catalog", "catalog-from-scan", "scan", "gen-gate", "gen-strip", "gen-narrow", "gen-facts", "facts-from-read", "names-exist", "gen-layout", "compact",
                "unit-clusters", "build-packets", "gate-check", "status", "runtime-scope", "check-digest",
                "gen-enum", "enum-to-units", "baseline", "gen-dump-scripts", "gen-dump-all", "needs-login", "permissions-check", "open-findings", "gen-node-check", "gen-leftovers",
                "selector-check", "script-risks", "unplaced-blocks", "replay-plan", "gen-ref"}

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
FENCE = re.compile(r"```.*?```", re.S)
INLINE = re.compile(r"`[^`\n]*`")


def md_files(root):
    return sorted(root.rglob("*.md"))


def text(p):
    return p.read_text(encoding="utf-8")


# SKILL.md is the map of the run; each phase's full text is in its reference file (SKILL.md's phase table). A rule the skill states
# is stated in one of these, in this order (SKILL.md first, so its frontmatter is still what precedes the first "\n---\n").
SKILL_PAGES = ("SKILL.md", "reference/unattended.md", "reference/startup.md", "reference/phase-2-references.md",
               "reference/phase-3-survey.md", "reference/phase-4-analysts.md", "reference/phase-5-fixes.md",
               "reference/phase-5-security-gate.md", "reference/phase-6-merge-publish.md", "reference/phase-8-loop.md",
               "reference/wrap-up.md", "reference/tools.md")


def skill_all():
    """SKILL.md and the phase files that hold its sections in full, as one text."""
    return "\n".join(text(SKILL / p) for p in SKILL_PAGES)


def prose(s):
    """Markdown with fenced and inline code removed, so code samples do not count as links."""
    return INLINE.sub("", FENCE.sub("", s))


def paragraphs(s):
    return [b for b in re.split(r"\n\s*\n", s) if b.strip()]


class Links(unittest.TestCase):
    def test_rules_dir_exists(self):
        self.assertTrue((RULES / "README.md").is_file(), RULES)

    def test_every_relative_link_resolves(self):
        bad = []
        for f in md_files(REF):
            for target in LINK.findall(prose(text(f))):
                if re.match(r"^(https?:|mailto:|#)", target):
                    continue
                path = target.split("#", 1)[0]
                if path and not (f.parent / path).resolve().exists():
                    bad.append(f"{f.relative_to(SKILL).as_posix()} -> {target}")
        self.assertEqual(bad, [], "broken links")

    def test_every_topic_file_is_in_the_rules_index(self):
        readme = text(RULES / "README.md")
        missing = [p.name for p in sorted((RULES / "topics").glob("*.md")) if f"topics/{p.name}" not in readme]
        self.assertEqual(missing, [], "topic files not listed in rules/README.md")


class SkillTriggers(unittest.TestCase):
    """SKILL.md is the terse rule set; reference/ holds the detail. A reference file SKILL.md never names is never read."""
    SKILL_MD = SKILL / "SKILL.md"

    def test_skill_md_links_resolve(self):
        bad = [t for t in LINK.findall(prose(text(self.SKILL_MD)))
               if not re.match(r"^(https?:|mailto:|#)", t) and t.split("#", 1)[0] and not (SKILL / t.split("#", 1)[0]).exists()]
        self.assertEqual(bad, [], "broken links in SKILL.md")

    def test_every_reference_file_is_named_in_skill_md(self):
        body = text(self.SKILL_MD)
        missing = [p.name for p in sorted(REF.glob("*.md")) if f"reference/{p.name}" not in body and p.name not in body]
        self.assertEqual(missing, [], "reference files SKILL.md never points to (they would never be read)")

    def test_the_hooks_frontmatter_is_intact(self):
        fm = skill_all().split("\n---\n", 1)[0]
        for name in ("merge_gate", "apply_guard", "file_guard", "run_log", "capture_return", "decision_log"):
            self.assertIn(f'bash "$s" {name}', fm)
        self.assertIn('hook.sh" t2r_tools *)', fm)   # every t2r_tools command; reset-run and end-run go through run_control

    def test_the_conversion_step_is_versioned_and_never_reads_a_dialog(self):
        # convertToReactive exists from Service Studio 11.55.99 and the skill converts unattended for the user. No conversion dialog
        # reaches the skill (Service Studio has no answerPopup any more): step 2a reads the Traditional module's references instead,
        # and its rules live in one page.
        producer_page = REF / "convert-producers-first.md"
        for f in [self.SKILL_MD] + sorted(REF.glob("*.md")):
            body = text(f)
            self.assertNotIn("answerPopup", body, f.name)
            self.assertNotIn("isCancel", body, f.name)
            self.assertNotRegex(body, r'"?unattended"?\s*:\s*false', f.name)
        body = " ".join(text(producer_page).split())
        for needle in ("Root { References { Name ModuleType Kind } }", '`ModuleType: "WebResponsive"`', "## Finding the producers",
                       "already has a Reactive counterpart"):
            self.assertIn(needle, body)
        self.assertIn("convert-producers-first.md", skill_all())   # step 2a points to it
        for f in (self.SKILL_MD, REF / "convert-to-reactive.md"):
            self.assertIn("11.55.99", text(f), f.name)

    def test_the_open_module_list_is_read_by_its_current_fields(self):
        # listOpenModules rows carry moduleType (never style) and no reference rows; listApps is gone from the tools this skill calls
        for f in [self.SKILL_MD] + sorted(REF.glob("*.md")):
            body = text(f)
            self.assertNotRegex(body, r'`style: "(Traditional|Reactive)"`', f.name)
            self.assertNotRegex(body, r"\bisReference\b", f.name)   # isReferenced (searchDependencyElements) is current
        self.assertIn('`moduleType: "Traditional"`', text(REF / "startup.md"))
        self.assertIn('`moduleType: "Reactive"`', text(REF / "convert-to-reactive.md"))
        for f in ("install.py", "t2r_extra.py"):
            src = text(SKILL / "scripts" / f)
            for gone in ("answerPopup", "listApps", "omlAddDependency", "omlRefreshReferences"):
                self.assertNotIn(gone, src, f)

    def test_the_producer_plan_keeps_the_run_rules(self):
        # the tools the producer check calls are pre-approved and loaded again after a compaction
        fm = skill_all().split("\n---\n", 1)[0]
        for tool in ("searchApps", "closeModule", "openModule", "runQuery"):
            self.assertIn(f"mcp__servicestudio__{tool}", fm)
        for tool in ("openModule", "closeModule", "searchApps", "runQuery", "convertToReactive"):
            self.assertIn(f'"{tool}"', text(SKILL / "scripts" / "t2r_extra.py"))
        skill, page = skill_all(), " ".join(text(REF / "convert-producers-first.md").split())
        # the plan is the third line of the change log: the first two stay as step 3 fixes them
        self.assertIn("as the **third** line of its change log", page)
        self.assertNotIn("as the first line of its change log", page)
        self.assertIn("the third line is its `plan:` line", " ".join(skill.split()))
        # nothing is asked after the first module of a plan: the question needs no active run (§ 0.5, and the Stop hook)
        self.assertIn("while no run is active", " ".join(skill.split()))
        self.assertIn("**No run is active.**", page)
        self.assertIn("ends the plan there", page)
        self.assertNotIn("only with the user's agreement", page)
        self.assertNotIn("is a new decision (the same rules)", page)
        # step 2a reads references and starts no conversion: there is never a paused or cancelled conversion to check for
        self.assertIn("before `convertToReactive` is called, and no conversion runs during this step", page)
        self.assertNotRegex(page, r"(?i)cancel the (paused|pending) conversion")

    def test_a_plan_goes_back_to_the_modules_that_were_converted_before_a_producer(self):
        # a cycle publishes its first module with stand-ins for a module converted later: the plan is not finished until they are bound
        # SKILL.md with the pages that hold § 1 and § 9 in full (startup.md, wrap-up.md)
        skill = " ".join((skill_all() + text(REF / "startup.md") + text(REF / "wrap-up.md")).split())
        page = " ".join(text(REF / "convert-producers-first.md").split())
        deps = " ".join(text(REF / "dependency-mappings.md").split())
        for needle in ("## Going back to the modules that wait", "t2r_tools plan-status", "`plan-done: <Traditional name> = <Reactive module name>`",
                       "`plan-backfill: <Traditional producer>`", "`waitingForPlan`", "`mergesLeft` is 0", "Never `--new-run`",
                       "the **key** `plan-status` gives", "`circularWarning`", "only for a plan that finished", "Everything after § 2 is the normal run"):
            self.assertIn(needle, page)
        # a module that waits is never put to the user, and the page says what happens to one whose run has no merge left
        self.assertIn("is **not** asked to add a reference", page)
        self.assertIn("a follow-up segment opens only on a request the user typed", page)
        # SKILL.md points to the section from step 2a, step 6, § 2 and § 9, and lists the command
        self.assertGreaterEqual(skill.count('"Going back"'), 3)
        for needle in ("plan-status [--project-dir <p>]", "`plan-done: <Traditional name> = <Reactive module name>`", "`waitingForPlan`"):
            self.assertIn(needle, skill)
        self.assertIn("module of the producer plan", deps)
        # a published plan module is bound now by its key, a later one only when going back
        self.assertIn("When the plan **has published** it", deps)
        self.assertIn("lists for it under `published`", page)
        # going back starts only once the named module's run has ended, and repeats the checks of any resume
        self.assertIn("published and **ended**", page)
        self.assertNotIn("before the final message and the `end-run` of that run", page)
        self.assertNotIn("refuses to start it again because its merges are spent (exit 2): that is expected", page)
        self.assertIn("**Continue its run**: `run_control reset-run --resume --module-key <key>`", page)
        for needle in ("**Check the hooks again**",
                       "the **last** `plan:` line of a change log is the plan", "--from-plan <module>"):
            self.assertIn(needle, page)
        self.assertIn("never from inside a run", skill)
        # the one rule about reopening a Reactive module names both exceptions, everywhere it is stated
        self.assertIn("The two exceptions are both a module the skill itself converted", skill)
        self.assertIn("a module of a producer plan it takes back", skill)
        self.assertIn("a module of a producer plan\n  that the plan takes back", text(REF / "convert-to-reactive.md").replace("\r\n", "\n"))
        self.assertNotIn("(the one exception: reopening the run's own module", skill)
        # an action of a later plan module waits for the plan; analysts are told what waits and a finding on it closes as contested
        self.assertIn("--confirmed-missing <names> --from-plan <that module>", skill)
        self.assertIn("`waitingStandIns`", skill)
        self.assertIn("that `missing-refs` holds back, which no fix in this run can reach", skill)
        roster = text(REF / "agent-roster.md")
        self.assertIn('"waitingStandIns"', roster)
        # the script side: the commands exist, the brief after a compaction shows what is due, and the packets carry what waits
        src = text(SKILL / "scripts" / "t2r_extra.py")
        for needle in ('"plan-status"', "planBackfillDue", "waitingForPlan", 'pk["waitingStandIns"]', '"--from-plan"'):
            self.assertIn(needle, src)

    def test_the_dependency_tools_are_allowed_and_their_rules_are_one_page(self):
        # addDependency refuses while an edit session is open and cannot remove a reference; the page says so once, SKILL.md points to it.
        fm = skill_all().split("\n---\n", 1)[0]
        self.assertIn("mcp__servicestudio__searchDependencyElements", fm)
        # starting the skill is the consent to a conversion and to adding a reference: both are pre-approved
        for tool in ("addDependency", "convertToReactive"):
            self.assertIn(f"mcp__servicestudio__{tool}", fm)
        page = text(REF / "dependency-mappings.md")
        for needle in ("edit session is open", "no tool to remove a dependency", "native Reactive widgets", "permission not granted"):
            self.assertIn(needle, page)
        self.assertIn("reference/dependency-mappings.md", skill_all())
        # a stand-in of any other library is looked up in that library's own Reactive counterpart, never in the known replacement modules
        for needle in ("Any other library", "are **not searched**", "leave the stand-in as it is", "`OutSystemsCharts` is not searched for these", "and in no other module"):
            self.assertIn(needle, page)
        # a replaced stand-in is deleted, and the flow when empty: the exception is stated in the banner, the procedures and the page
        for f in (self.SKILL_MD, REF / "manager-procedures.md", REF / "dependency-mappings.md"):
            self.assertRegex(text(f), r"(?s)ToBeFixed.{0,400}flow.{0,200}(empty|no unit is left)", f.name)
        # the rewiring is a step of § 2 (before the survey reads validation), not a late § 5 apply
        skill = skill_all()
        sec2 = skill.split("## § 2 — Refresh references", 1)[1].split("## § 3 — Survey", 1)[0]
        self.assertIn("Rewire the stand-ins before the survey", sec2)
        self.assertNotIn("do not convert, repair or delete it", skill)
        # the older text about references and stand-ins says the same as § 2: the skill adds what it can, the user the rest
        self.assertNotIn("**References** cannot be added through the Model API", skill)
        self.assertIn("dependency-mappings.md", text(REF / "convert-to-reactive.md"))
        # the tools are loaded again after a compaction and covered by the Copilot hook table
        for f in ("t2r_extra.py", "install.py"):
            src = text(SKILL / "scripts" / f)
            for tool in ("searchDependencyElements", "addDependency"):
                self.assertIn(tool, src, f)
        # the pre-approval covers the invoking turn only: addDependency is also a write tool permissions-check asks to allow in settings,
        # and the intent of the convertToReactive pre-approval is stated where it is granted
        self.assertIn('"addDependency")', text(SKILL / "scripts" / "t2r_extra.py").split("WRITE_TOOLS = ", 1)[1].split("\n", 1)[0])
        perm = " ".join(skill.split("- Permissions:", 1)[1].split("- Don't edit the open modules", 1)[0].split())
        for needle in ("and `addDependency` in settings for an unwatched run", "covers the turn that started the skill",
                       "pre-approved on purpose", "changes no existing module and publishes nothing"):
            self.assertIn(needle, perm)
        # a merge before the round is audited is refused: a later round adds its dependency after its own merge, and a § 2 re-run redoes the
        # applies the ended edit session drops instead of claiming nothing is lost
        flat2, flat_page = " ".join(sec2.split()), " ".join(page.split())
        for needle in ("the round's § 6 merge and § 7 publish", "replay-plan", "Never merge to save them first"):
            self.assertIn(needle, flat2)
        self.assertNotIn("(merge, end the session, add,", flat2)
        self.assertNotIn("so nothing is lost);", flat2)
        self.assertIn("does not merge for it", flat2)
        self.assertNotIn("or `omlMerge` the pending change", flat_page)
        self.assertIn("after the round's § 6 merge and § 7 publish", flat_page)
        # the guard checks the files this apply needs: widget-recipes.md for widget work, a probe included
        self.assertIn("waits until `reference/widget-recipes.md` is read", flat2)
        self.assertIn("`reference/manager-procedures.md` is read", flat2)
        # a search with no result is logged where missing-refs reads it, and the rows of the page defer to widget-mapping.md for the inputs
        self.assertIn("dependency: <element> not found", flat_page)
        for needle in ("the multiple selection is lost", "`IsVisible` and `AdvancedFormat`: dropped", "not carried (the equivalents are in"):
            self.assertNotIn(needle, flat_page)
        for needle in ("`IsVisible` → `StartsOpen`", "`AllowMultipleSelection: True`", "never dropped", "`HideElement` / `ShowElement` when the search finds it"):
            self.assertIn(needle, flat_page)


class AgentContracts(unittest.TestCase):
    def test_each_analyst_file_carries_its_current_roster_contract(self):
        import subprocess, sys
        r = subprocess.run([sys.executable, str(SKILL / "scripts" / "sync_contracts.py"), "--check"], capture_output=True, text=True)
        if r.returncode == 2:
            self.skipTest("no agents folder next to this skill or in ~/.claude/agents")
        self.assertEqual(r.returncode, 0, r.stderr)


class HelperCommands(unittest.TestCase):
    def test_every_t2r_tools_command_named_in_a_rule_exists(self):
        bad = []
        for f in md_files(RULES):
            for m in re.finditer(r"t2r_tools\s+([a-z][a-z-]*)", text(f)):
                if m.group(1) not in T2R_COMMANDS:
                    bad.append(f"{f.relative_to(SKILL).as_posix()}: t2r_tools {m.group(1)}")
        self.assertEqual(bad, [])


class OneAnswer(unittest.TestCase):
    """Facts that two rule files once answered differently."""

    def rule_paragraphs(self):
        for f in md_files(RULES):
            for para in paragraphs(text(f)):
                yield f.name, para

    def test_sort_and_paging_state_are_never_client_variables(self):
        # TableSort is concatenated into the aggregate's Sort and a ClientVariable lives in editable browser storage;
        # StartIndex / MaxRecords are screen LocalVariables. Any paragraph that puts both words together must negate it.
        neg = re.compile(r"\b(never|not|no)\b", re.I)
        bad = []
        for name, para in self.rule_paragraphs():
            if re.search(r"TableSort|StartIndex|MaxRecords", para) and "ClientVariable" in para and not neg.search(para):
                bad.append(f"{name}: {para.strip()[:90]!r}")
        self.assertEqual(bad, [])

    def test_tablesort_rows_say_local_variable(self):
        for name, para in self.rule_paragraphs():
            for line in para.splitlines():
                if "TableSort" in line and "ClientVariable" in line:
                    self.assertRegex(line, r"(?i)\b(never|not|no)\b", f"{name}: {line.strip()[:90]!r}")

    def test_screen_aggregate_filter_is_not_called_client_scope(self):
        data_fetching = text(RULES / "topics" / "data-fetching.md")
        self.assertNotIn("evaluated from the **client** screen scope", data_fetching)
        self.assertNotRegex(data_fetching, r"(?s)GetUserId\(\)`? directly server-side")
        self.assertIn("GetUserId()", data_fetching)
        self.assertIn("untrusted", data_fetching)

    def test_a_narrow_structure_is_the_remedy_and_never_a_redesign_that_waits_for_the_user(self):
        # data-sensitivity.md requires a narrow output structure for a record list; SKILL.md once listed "new structures" among the redesigns the
        # manager must not make without the user, so the one finding only that fix closes blocked every merge (the gate refuses any open
        # security finding) and a run stopped to ask. The remedy paragraph must name the narrow structure as allowed, and must not forbid it.
        skill = skill_all()
        i = skill.index("**Remedy choice:**")
        para = skill[i:skill.index("\n- ", i + 10)]
        self.assertIn("narrow structure", para)
        self.assertRegex(para, r"(?s)narrow structure.{0,300}not a redesign")
        self.assertNotRegex(para, r"(?i)redesign without the user \(new structures")
        self.assertRegex(para, r"(?i)never a reason to stop or to ask")
        self.assertIn("not a redesign", text(RULES / "data-sensitivity.md"))

    def test_the_manager_passes_the_session_token_itself_and_never_relies_on_the_hook_refill(self):
        # The token hook rewrites a call after auto mode reviewed it, and auto mode refuses such a call. SKILL.md
        # must tell the manager to pass the real token, get it back from resume-brief after a compaction, and never send a placeholder.
        skill = skill_all()
        self.assertNotIn("Never type, print or look for the session token", skill)
        i = skill.index("**The session token:**")
        para = skill[i:i + 1200]
        self.assertIn("resume-brief", para)
        self.assertRegex(para, r"(?i)never send `PLACEHOLDER`")
        self.assertIn("auto mode", para)

    def test_pagination_blocks_are_kept_not_replaced(self):
        wm = text(RULES / "topics" / "widget-mapping.md")
        for name in ("List_Navigation", "List_Counter"):
            rows = [l for l in wm.splitlines() if l.startswith(f"| {name} |")]
            self.assertEqual(len(rows), 1, name)
            self.assertIn("Keep", rows[0], rows[0])
            self.assertNotRegex(rows[0], r"\|\s*\*\*Pagination\*\*")

    def test_the_run_documents_in_skill_md_are_the_ones_run_docs_writes(self):
        # one list: SKILL.md's table names each document run_docs.py writes, and the inputs the manager owes them
        import sys
        sys.path.insert(0, str(SKILL / "scripts"))
        import run_docs
        skill = skill_all() + text(REF / "wrap-up.md")   # § 9 in full is in wrap-up.md
        self.assertIn("**The run's documents** (`$R/migration/`", skill)
        for d in run_docs.DOCS:
            self.assertIn(f"| `{d}` |", skill, d)
        self.assertEqual(len(run_docs.DOCS), 8)
        self.assertIn("`security-removed: <unit> — <behaviour removed> — <why>`", skill)
        self.assertIn("leave `decisions` out of `report.json`", skill)
        self.assertIn("the path of `report.html` and of `migration/HANDOFF.md`", skill)
        self.assertNotIn("metrics.md", skill)
        self.assertNotIn("to the change log as `metrics: …`", skill)

    def test_no_undefined_severity_words(self):
        for f in md_files(RULES):
            s = text(f)
            self.assertNotIn("(HIGH)", s, f.name)
            self.assertNotIn("HIGH risk", s, f.name)

    def test_security_gate_is_pointed_to_by_name_not_section_number(self):
        for f in md_files(RULES):
            self.assertNotRegex(text(f), r"§ ?5\.9", f.name)

    def test_fast_path_wording_matches_what_the_script_allows(self):
        for f in md_files(RULES):
            s = text(f)
            self.assertNotIn("eligible for the per-change fast-path", s, f.name)
            self.assertNotIn("fast-path eligible", s, f.name)
        ds = text(RULES / "data-sensitivity.md")
        self.assertNotIn("onclick", ds)
        self.assertNotIn("provably-dead", ds)
        self.assertNotIn("may be skipped", ds)

    def test_framing_is_in_the_readme_every_packet_loads(self):
        readme = text(RULES / "README.md")
        self.assertIn("OSRM is kept", readme)
        self.assertIn("no Stage-1/Stage-2", readme)
        self.assertIn("Verify, don't assume", readme)

    def test_login_recipe_uses_the_existing_action_first(self):
        s = text(RULES / "topics" / "login-auth.md")
        self.assertIn("Authentication\\DoLogin", s)
        self.assertLess(s.index("Authentication\\DoLogin"), s.index("DoLogin_Server"))

    def test_role_gated_administration_exception_exists(self):
        self.assertIn("role-gated administration", text(RULES / "topics" / "security-tampering.md").lower())

    def test_security_sentence_points_to_the_remedy(self):
        # the old sentence named a post-publish probe as the control and never said "select only the attributes"
        for f in md_files(RULES):
            for line in text(f).splitlines():
                if line.startswith("**Security:**") or "**Security:**" in line:
                    self.assertNotIn("Don't rely on it", line, f.name)

    def test_no_machine_paths(self):
        for f in md_files(REF):
            s = text(f)
            self.assertNotRegex(s, r"[A-Za-z]:\\(Users|git)\\", f.name)

    def test_a_changed_signature_is_an_edit_in_place_and_a_dead_unit_is_left_alone(self):
        # A new action copy beside an always-deny original costs an extra apply and an extra audit for a unit nothing calls
        proc = text(REF / "manager-procedures.md")
        self.assertIn("### Changing an action's signature", proc)
        para = proc[proc.index("### Changing an action's signature"):proc.index("## § 5.0")]
        self.assertRegex(para, r"(?i)edit it in place")
        self.assertRegex(para, r"(?i)same\*\* apply")
        self.assertRegex(para, r"(?i)needs\s+no neutralising edit")
        skill = skill_all() if hasattr(self, "SKILL_MD") else skill_all()
        self.assertIn("Changing an action's signature", skill)   # the banner points to the recipe

    def test_the_narrow_structure_is_made_with_gen_narrow_and_checked_for_its_mapping(self):
        skill = skill_all()
        sens = text(RULES / "data-sensitivity.md")
        for doc in (skill, sens):
            self.assertIn("gen-narrow", doc)
        self.assertIn("unmapped-narrow", skill)
        self.assertIn("--expect", skill)   # the probe first, then the guarded apply
        self.assertNotIn("and retype those callers.", skill)   # the hand-written sweep it replaces

    def test_each_module_has_its_own_run_folder_and_no_page_names_the_earlier_layout(self):
        # one folder per module under t2r-runs/ (scripts/run_paths.py); no page names an earlier run layout
        skill = skill_all()
        self.assertIn("`<project>/t2r-runs/<Traditional name>_<first 8 characters of the Reactive key>/`", skill)
        self.assertIn("--traditional-name <Traditional name>", skill)
        self.assertIn("`t2r-runs/current.json`", skill)
        self.assertIn("`R=` the `runFolder` reset-run printed", skill)
        old = re.compile(r"\.t2r-(?:run|runs|state|project)\b")
        self.assertNotRegex(skill, old)
        self.assertNotIn("t2r-old-runs", skill)
        for f in md_files(REF):
            self.assertNotRegex(text(f), old, f.name)
        for f in (SKILL.parent.parent / "agents").glob("t2r-*.md"):
            self.assertNotRegex(text(f), old, f.name)
        # going back continues the module's run where it is: no parking, no archive-then-resume
        page = text(REF / "convert-producers-first.md")
        self.assertIn("`run_control reset-run --resume --module-key <key>`", page)
        self.assertNotRegex(page + skill, r"\bparks?\b[^.\n]*\brun\b")


if __name__ == "__main__":
    unittest.main(verbosity=1)
