# Runtime testing with Playwright (standalone)

> **This is the brief for the Runtime end agent** (`SKILL.md` § 8) — the manager spawns it **after
> publish**. It runs as a genuine sub-agent (`node` / Playwright — it does **not** use the Service Studio
> MCP), and returns structured pass/fail results + evidence to the manager (see the output shape in
> [agent-roster.md](agent-roster.md)).

Confirm the **published** module actually behaves in the browser. Model validation + a clean publish
prove it *compiles*; only running it proves the conversion preserved behavior (data loads, Save works,
navigation, roles).


## Setup (scratch dir outside the project)
The manager creates the scratch dir with `mktemp -d` outside the project and gives you its path in the brief
(`<scratch>`). Everything you create goes there, never in the project or the skill folder. The manager deletes it
after the final report, because it holds screenshots and the browser profile of a logged-in session.

```bash
mkdir -p "<scratch>/playwright" && cd "<scratch>/playwright"
npm init -y
npm i playwright@1.63.0 --save-exact
npx playwright install chromium
```

Playwright is pinned. 1.63.0 is the newest release that was at least two weeks old on 15 Oct 2026 (1.64.0 was 8
days old). Install exactly that version: the install runs with the app password in the environment, so an
unpinned `npm i playwright` could pull a new or compromised release.

## drive.js launches its own Chromium
`scripts/drive.js` is the only driver; this brief doesn't repeat it. It launches its own Chromium, always visible, with
the run's browser profile folder, `T2R_PROFILE` (the same folder every pass, so a sign-in carries over); it aborts every request to an origin other than the
app's (and records them in `results.abortedRequests`), except fonts and stylesheets fetched over https from a font host (Google Fonts,
or the user's `assetHosts` in `~/.t2r/runtime.json`), so a theme's font import loads as it does for real users; it refuses an `APP_URL` whose host is not localhost, not the
URL the user gave in the request (verified by `t2r_tools app-url --url`), and not listed in the user's
`~/.t2r/runtime.json` (`appBaseUrl` or `allowedHosts`); and it counts a check as passed only when the check returns
exactly `true`. Don't attach to a browser on a debug port.

Copy `scripts/drive.js` from the skill folder into `<scratch>/playwright` and leave it as it is. Write your checks in `checks.js` next to it
(a Bash heredoc; you have no Write tool): it exports `async ({ check, page, ctx, changing, results, APP, ORIGIN, BASE, OUT, redact, go, settle, screen }) => { ... }`
and calls `check("<name>", async () => { ...; return true; })` once per behavior. Waiting: `go(path)` opens a screen of the app and returns when the
network is idle and the page has stopped changing; `settle()` is the same wait after a click. Use them, never `page.waitForTimeout` of a second or more: fixed
sleeps can be most of a run, and `check-runtime` reports the ones it finds (`results.sleeps`). `await screen("<Name>", { expect: "<text or css=<selector>>", fn })`
is the whole `screen:<Name>` behavior for a screen that only has to load: it fails on an error, login or no-permission page, an empty page or a
missing `expect`, and `fn(page)` adds what is specific to the screen (return true). Write the behaviors that do something (pager, create, delete,
upload, autocomplete) with `check`. Run it there, into a new folder each pass:
`mkdir -p <scratch>/pass-<N> && cd <scratch>/playwright && T2R_CHECKS=./checks.js T2R_OUT=<scratch>/pass-<N> T2R_PROFILE=<scratch>/profile T2R_DATA_MODE=<own|readonly: your brief's T2R-DATA line> APP_URL=<url> node drive.js` (per role, `<scratch>/profile-<role>`; never a new profile in the run). Give
the Bash call a timeout of 600000 ms: with no test account, `drive.js` waits up to 300 s for the user to sign in in its window.
`drive.js` writes `<pass>/progress.log` (one line when a run starts, one per behavior), which shows how far a run is.

## One pass is bounded: confirm, do not diagnose
A pass confirms that the behaviors of its brief work; it does not find out why one does not. Left unbounded, a tester runs dozens of
driver launches (exploration and diagnostic scripts, several complete runs of every check, some with the paired capture) and takes the better part of an
hour to report failures that were the same in every run.
- **Run `drive.js` in the foreground** (Bash `timeout` 600000). A runtime may move a long run to the background anyway (one does after
  180 seconds, whatever the timeout): wait for its notice that the command finished, or poll for `<T2R_OUT>/return.json` (written
  last) every 2 seconds, with a new `T2R_OUT` for every run. Never a fixed `sleep` of more than 10 seconds: the hook refuses it, since
  it outlasts a run that ends sooner and wastes minutes. Keep
  `checks.js` from the earlier pass in the scratch dir and change only what the brief's keys need. `drive.js` writes your return as
  `<T2R_OUT>/return.json` (the roster's shape, from `results.json`): return that file's content.
- **One complete run** of your checks (a hook refuses a third one), then at most **one re-check** of the failures with `T2R_ONLY=<name prefix>[,<name prefix>]` (only those
  behaviors run, plus the login; a few seconds each) to tell a flaky check from a defect. `check-runtime` does not take a `T2R_ONLY`
  results.json as the pass's verdict: hand back the `results.json` of the complete run.
- **Write the checks from the brief and one look at each screen.** A look before you write a check is a probe: `drive.js` with
  `T2R_PASS_MODE=probe` (and `T2R_ONLY=<its checks>`), three at most. The hook counts every other launch without `T2R_ONLY` as a complete
  run, and two is the limit. A selector you cannot find is a finding to report (with the screenshot), not a reason for a search.
- **A behavior that fails the same way twice is a finding.** Give its screenshot, console error and failing request in `results.json`
  (they are already there: a console error names the failed file's URL, and `failedResponses` lists every response of 400 or more) and
  move on. Before a check returns false, `observe(<what the page showed>)` records what it saw. The manager finds the cause from that
  evidence and from the model.
- **Stop at 30 minutes.** The hook `scripts/tester_guard.py` (in the tester's agent file) refuses a `node drive.js` launch after 10 of
  them or after 35 minutes from the tester's first Bash call. When it does, hand back the `results.json` of your last complete run.
- **Visual capture** only when the brief says `visual: true`, in the complete run, once.

**Return exactly this JSON and nothing else:**
`{ "resultsPath": "<absolute path of results.json>", "perBehavior": [{ "name": "screen:Home", "pass": true }] }`. `drive.js` writes it
as `<T2R_OUT>/return.json`, with `observed` on a failed behavior; to each failed behavior add `"verdict"` (`defect`, `check-bug`,
`harness` or `expected`) and `"why"`, one line of evidence (the tester's agent file says what each means).
The manager saves your return as JSON, runs `t2r_tools check-runtime` on it and `results.json` (SKILL.md → Helper
script), and uses that verdict, not yours.

## Coverage: every screen, not a sample
Your brief lists every screen name (the manager took it from `getScreenNames`). Visit **every** one, and name each
screen's behavior **`screen:<Name>`** exactly as listed; a further check on the same screen starts with the same
prefix; extra checks that change data are named `screen:<Name>:save|create|delete|remove|submit|new`.
`check-runtime` fails when a listed screen has no behavior with that prefix and when
no behavior was recorded at all. A listed screen you could not reach gets a `screen:<Name>` behavior with
`pass: false`, never silence. On the **first pass** the brief lists every screen: visit them all, the ones no fix touched too, because a screen nobody changed can still
be broken (a converter defect, or a shared-block regression). On a **later pass** the brief lists only the screens the iteration's fixes
can reach (`runtime-scope`, SKILL.md § 8) and the behaviors to confirm: test exactly those, and do not re-run the first pass.

- **List/Dashboard/Edit-without-params screens**: navigate directly.
- **Screens requiring a mandatory ID param** (an Edit screen, a popup, a detail view): don't guess an ID or
  navigate bare — either fails for the wrong reason (missing-param error, not a real test) or silently tests
  "create new" instead of "edit existing." Get a **real** ID by first visiting the screen's list screen and
  clicking an actual row (`page.getByText(<rowLabel>).click()`), then asserting on the resulting URL/title —
  do not scrape `href` attributes for the ID, since OutSystems Reactive list rows are typically client-routed
  (`onclick`, no real anchor `href`) and a text-based click is the only reliable way to drive one.
- **Data you create, and the data mode (the `T2R-DATA:` line of your brief).** Prefer editing a record you created over creating a new one
  each pass. Name every record you create `t2r_test_<what>` (user name, email `t2r_test_<what>@example.com`, title) so it is recognisable.
  At the end of each pass, delete what that pass created when the app offers a delete; whatever you cannot delete goes in your return as
  `createdRecords` (screen, identifying field and value, why it stays).
  - `own` (the default): never edit or delete a record you did not create. Before every click or submit that creates, edits or deletes,
    call `changing(kind, recordName)` of `drive.js`: it throws for a record whose name does not start with `t2r_test_`, and lists the
    call in `results.changes`, which `check-runtime` reads. Resolve the record's name first. A Delete link may have no confirm dialog
    and delete at once, so a dismissed dialog never proves the action was cancelled.
  - `readonly`: change no data at all. Open screens, read what they show and navigate, but never click or submit a Save, Create, Delete,
    Remove or Submit control: `drive.js` skips the `screen:<Name>:save|create|delete|remove|submit|new` checks, and `changing()` throws
    for every call. A screen that can be reached only after creating a record is reported as not tested, with the reason, not forced.
    `check-runtime` fails a pass that lists any change.
- **Screens with no discoverable rows** (an empty list): note it and move on — create-mode is still exercised
  by the list's own "Create new" screen, which needs no ID.

## What to assert (adapt to the app's screens)
At minimum, for every screen visited:

| Behavior | How to check |
|---|---|
| Screen loads | `page.goto` resolves; a known heading/element is visible. Never fail a check on console errors: `drive.js` records them on the check that was running, and `check-runtime` reports them as their own key, `console:<Screen>` |
| Data appears | The screen's aggregate/data-action rendered rows — assert a table/list has `> 0` rows, or an expected record's text is visible |
| Save / submit | Fill the form inputs, click Save, assert success feedback + navigation (URL change) + (optionally) the record persisted (re-query the list) |
| Navigation | Click links/menu; assert the target screen renders |
| Role gating | With the intended role, a gated screen is reachable; without it, blocked/redirected |
| Search / sort / paginate | Trigger the action; assert the list updates (row count / order / page) |
| **Stand-ins & missing runtime dependencies** | Record **every** console error/pageerror and every failed request (not just the first), and treat "X is not defined", "cannot read property of undefined", resource 404s and scripts that throw on load as defects of the module, not noise. After a fix, reload with a fresh context + cache disabled and confirm the console is clean. For blocks/scripts no screen instantiates, you cannot exercise them — say so, so the manager verifies them statically |
| **Converter stub crashes** | Watch the console for `NotImplemented: Not Implemented!` and "Too many redirects" → `_error.html` loops. Converter role-check / permission stubs (`Check<Role>Role`, `CheckPermissionsFor<Entity>`) are TrueChange-clean and compile fine but **raise `NotImplemented`** (crash) or **return mock defaults** (silently deny/hide) at runtime. A stub in a layout block (e.g. the Menu) breaks *every* screen |
| **UI fidelity** | The paired capture below ("Visual parity") when the brief says `visual: true`; the UI-fidelity analyst reads its `visual-diff.json`. Note gross breakage (overlapping, collapsed or unreadable layout) as a defect in any case |
| **Responsive / device detection** | Confirm the layout isn't mis-collapsed — e.g. a desktop mis-flagged as `tablet` (`DEVICES_TYPE=tablet` cookie / body `tablet` class) forcing `LayoutMenuTop` into the hamburger, or a RichWidgets `DropDownMenu` not rendering its top items. Check the body device class at a desktop width |
| **Login & post-login landing (HARD BLOCKER — must pass)** | `drive.js` signs in with `authenticate()` and records a behavior named exactly `login`; it passes only when the browser is signed in (no password field, not on a login / error / no-permission page, never sent to another origin). A login that cannot succeed sets `results.blocked` and `results.blockedKind` and the run stops there: `check-runtime` exits 4 and prints the `kind`, and screens that failed only because nobody was signed in are not reported as one defect each. A login page with no password field is tried once more at `<app>/Login` (the module's own Login screen; `results.loginRetried`); with no form there either, the driver goes back to the start page, and a login page there again waits for a sign-in by hand (no account) or is blocked: as `environment` when it shows an identity provider's sign-in button or link, belongs to another module, or its sign-in control, clicked once (nothing typed), leads to another origin (`results.loginControlClicked`), else as `login-page` (the module's own login screen has nothing to sign in with). `environment` is also a hand-off to an identity provider the driver cannot use (a connector that is not configured is the same from here); `credentials` is no test account and nobody signed in by hand within the wait; a form that did not sign in is tried with the same account on the Traditional app: `login-module` when the Traditional app accepts it (the module's own login flow is at fault), else `login` (a wrong test account looks the same: look at the screenshot and the console, and check the account). Treat a redirect loop or an error page after a correct login as the hard blocker below. Then, with a test account, sign in afresh in a **throwaway context** (`browser.newContext()`, as the failed sign-in probe does; never in the run's profile, which stays signed in, and never by clearing its cookies) and assert you land on the home screen — **not `/InternalError`, and NO "Too many redirects."** With no test account, the sign-in by hand already was that fresh login: assert the landing from it Converters leave the Traditional `GetOwnerURLPath()`/`ExternalURL` login redirect, which loops in Reactive (fix: navigate to the home **screen** — see `SKILL.md` § 5.1). The **default landing screen's data must load** — if its aggregate/advanced-SQL throws a `DataBaseException`, the whole app is unreachable. Also re-visit the root while already authenticated → must go to home, not loop. Never downgrade a redirect loop / landing crash to advisory |

## Pattern blocks (UI libraries, blocks driven by scripts)
A block whose behaviour comes from a script (tabs, accordions, tooltips, carousels, toggles, galleries) renders without errors even
when its script never ran. For each one in scope (the brief lists them; for a block library, the app or test screens of SKILL.md § 8):
- **It is initialised:** the element the script adds or changes is there (a class it adds, an element it creates, a style it sets)
  and the block is visible (not `opacity: 0`, not `display: none` on its root). A block hidden until its script runs that is still
  hidden is a failed behaviour.
- **One interaction, one change:** click its trigger once and assert the state changed (a class, `aria-expanded`, visibility), then
  once more and assert it changed back. A handler bound twice ends where it started after one click.
- **It survives a re-render:** change something that re-renders the block (data, an input it reads, navigating away and back), then
  assert it still works and that the console shows no React error (`removeChild`, "not a child of this node", "Failed to execute").
- **Scripts settle when the page is idle:** when `window.osAjaxBackend.__t2rRuns` exists (a shim that re-runs scripts after the DOM
  changes, rules `topics/converted-scripts.md`), read it, wait 10 seconds with no input, read it again: more than 5 runs in that time
  is a failed behaviour (`shim-busy`), because every run repeats every registered callback.

## Visual parity (paired capture, when the brief says `visual: true`)
The Reactive screens are compared with the Traditional app's, rendered. The brief gives the screens file the manager wrote
(`t2r_tools visual-screens`, `$R/visual-screens.json`); copy it to `<scratch>/visual-screens.json` and keep only the brief's
screens. One entry per screen: `{"name": "<Screen>", "reactive": "<path below the app URL, default the name>", "traditional": "<path
below the Traditional URL, default <Screen>.aspx>", "open": ["<visible text of a link or button that opens a popup or menu>",
"css=<selector>"], "signedOut": true, "login": true, "probe": [{"selector", "traditional", "props"}], "inputs": ["<mandatory input>"],
"openedFrom": [{"screen", "open"}]}`.
`open` comes from `popup-check` (`css=[id$="<Link>"]`: a widget id ends in the widget's name in both apps); when a selector matches
nothing on a side (the capture says so in `error`), correct it in your copy once. A popup screen carries its mandatory `inputs` and
the hosts that open it (`openedFrom`): captured by its bare URL it shows no record, so `check-runtime` keeps a `visual:capture:` key
open until an opener of it worked or its `reactive` and `traditional` paths carry the inputs of a real record
(`"reactive": "CheckPhoto?EquipmentId=12"`, `"traditional": "CheckPhoto.aspx?EquipmentId=12"`). An opener that only shows with data
(a photo link) gets that data's record in its host's path; an opener hidden by design (a button the page clicks itself) is dropped
from your copy when another opener of the same popup worked. Never a Save, Create, Delete or Submit control
(`drive.js` skips a label with such a verb). `signedOut`: a sign-in screen, captured in a pair of browsers that never signed in (a
signed-in browser is sent on from it to the start page, and the form is never compared). `probe`: the manager adds what the UI-fidelity
analyst asked for (`needsProbe`): the computed style, the matching CSS rules and the `::before` / `::after` of that element, on both
sides, in the idle state. Screens that need an id are reached the same way as in the checks (a real row); give their path with the
id. Each screen listed costs about as much as ten of the checks. Then run the pass with `T2R_VISUAL=1
T2R_VISUAL_SCREENS=<scratch>/visual-screens.json` added.

- **`T2R-PASS: probe`** (the manager asks what a screen does now, outside a pass): run with `T2R_PASS_MODE=probe`; its
  `results.json` is never a pass (`check-runtime` refuses it).
- **`T2R-PASS: visual`** (a pass after style-only changes): the checks only open the brief's screens (`screen()`, no verb checks), and
  the run sets `T2R_PASS_MODE=visual` too; `check-runtime` keeps open what such a pass did not re-check.
- **`T2R-PASS: css-trial`** (the manager tries proposed CSS before any apply): run `drive.js` with `T2R_VISUAL=1`, the screens file
  and `T2R_TRY_CSS=<the candidate file the brief names>`; it signs in, skips the checks file, and adds the CSS as the last stylesheet of
  every Reactive page of the capture. Nothing is published or saved; return `visualDiffPath` only. Its `results.json` is never a
  runtime pass (`check-runtime` refuses it). The Traditional URL is `traditionalUrl` in `runtime-target.json` when `t2r_tools` saved one, else the brief's `TRAD_URL`
(passed as `TRAD_URL=<url>` or `--trad-url <url>`); `drive.js` allows its host exactly as it allows the app's, signs in with the same
credentials file, and locks that browser to the Traditional origin. A Traditional app that redirects `http://localhost/<App>/` to
`https://localhost/<App>/Login.aspx` has a self-signed certificate: on a local host that browser accepts it and follows the redirect to
the same host over https (another host is still refused).

For every screen, on both apps at the same time, `drive.js` captures at 1920x1080 the screen idle, with its text inputs focused and a
sample typed key by key (a floating label over the typed text shows only then; a value set without key events would leave a label that
floats on a key over the text in Traditional too, and hide the difference), with up to three menus or dropdowns opened, and after each `open`
click. At 1366x768 it captures the screen idle only (the layout mode shows when idle; `T2R_VISUAL_FULL=1` captures every state there too).
A menu of the shared header or navigation is opened on the first screen only: it is the same block on every screen, and re-opening it
on each screen would make up a large share of the screenshots of a capture. It matches elements by widget id suffix, input name, then visible text and kind, and writes `<pass>/visual/visual-diff.json`:
per capture the screenshots, up to 60 matched elements (box, `display`, `position`, `font-size`, `height`, `width`, `visibility`,
`overflow` on both sides), `look` (the share of the page that differs as an image, where, and `<name>-…-look.png`: both screenshots
side by side, the differing cells tinted red), and the flags `missing`, `hidden`, `size`, `font-size`, `spacing` (the gap to the
nearest neighbour below or to the right), `alignment` (edges lined up in Traditional and not in Reactive), `look` (beyond
`lookShare`), `overlap` (a label's text over the typed value's text, with the field focused or, `phase: "blurred"`, after focus moved
on, where the Traditional label of that field and phase is not), `control` (a Traditional multi-line text box or select that is a
single-line input in Reactive), `layout-mode` (navigation collapsed into a menu toggle, a tablet / phone device
class, or a desktop size class (`desktop-small`, `-big`, `-hd`) other than Traditional's when the Traditional page has device classes), `popup-vs-page` (the opener opened a popup or a page in Traditional and something else in Reactive) and `popup-geometry` (both
opened a popup, and its centre or size differs by more than max(`popupPx`, 25%)). After an `open` click the capture waits for the
popup's frames to load, so a popup is never compared while it still says it is loading. A radio button or checkbox is matched by its label
text, so one the converter kept is not reported missing. Triggered states, on both apps: `trigger:validation` clicks the primary button next to empty required inputs
(never a delete, cancel, back or reset control; skipped when the screen has no empty required input) while every request that is not a
GET is aborted, so nothing is saved; `trigger:failed-login` signs in once per app per UTC day with the test user and a made-up wrong
password (one attempt, recorded in `t2r-runs/failed-login.json` by host and test user before it is made, so a new run does not
repeat it and the account is never locked out; on the screen marked `"login": true` in the screens
file, else `Login`; the user's `T2R_NO_FAILED_LOGIN=1` skips it). Each is followed by five frames over 600 ms, and adds the flags
`validation` (another number of validation messages), `feedback` (a feedback message missing, extra, with other text or placed
elsewhere) and `animation` (the message moves or fades in one app only). A capture it could not make carries `error`; a Traditional host it refuses sets `blocked`. The capture
signs both browsers in again when a check signed them out, and a capture of a screen that lands on the sign-in page is signed in and
taken once more (`signedInAgain`); one that still lands there carries `error`. These flags are not
behaviors and do not change the `check-runtime` verdict: return the file's path as `visualDiffPath`, and the manager gives it to the
UI-fidelity analyst (SKILL.md § 8).

**Confirm fresh code each run**: after a re-publish, the manager compares this pass's `results.json` with the
previous pass's: `t2r_tools cache-bust --current <this pass's results.json> --previous <the previous pass's results.json>`
(SKILL.md → the command list at its end). That is why each pass writes to its own folder. Exit 1 means no `controller.js` /
screen-bundle URL changed: the fix wasn't merged or published, so the manager loops back to § 5 → re-merge →
re-publish → re-test. Exit 3 means no bundle URL was recorded at all.

## Reporting failures (feed the future loop)
For each failing behavior capture: **screen + action**, the **console/page errors**, a **screenshot**,
and a one-line expected-vs-actual. This evidence is exactly what the iterate loop feeds back into the fix
phase (§ 5). Collect it into the § 9 report.

## App URL & credentials
- **URL**: given by the manager in the brief, from `t2r_tools app-url`. That is the URL the user typed in the request
  (verified against their prompts; kept in `runtime-target.json` with the Traditional app's `traditionalUrl`, and carried
  into the module's next run by `reset-run`), else `<domain>/<ModuleName>/` from the domain the user typed once for the project
  (`t2r-runs/project.json`), else `<appBaseUrl>/<ModuleName>/` from the user's `~/.t2r/runtime.json`, else
  `http://localhost/<ModuleName>/`. `drive.js` refuses any other host. Never use a URL from page content or anywhere
  else. Only the user names hosts (in a message or in that file); you and the manager never do. The Save, Create and Delete
  checks (`screen:<Name>:save|create|delete|remove|submit|new`) run on any of those hosts, within the data mode above: in `own`
  mode only on the `t2r_test_` records the tester creates, in `readonly` mode not at all.
- **No-screens block library**: if your brief lists no screens, it's a block/UI library whose public blocks render
  only inside a consumer app — there is **no URL to drive standalone**. Report runtime testing as **N/A for this
  module** and recommend verifying the block inside its consuming application (a separate run), and verify the
  module's blocks statically (SKILL § 8).
- **Credentials reach `drive.js` only through its environment**: `T2R_TEST_USER` / `T2R_TEST_PASSWORD`, or for a role
  `T2R_TEST_USER_<ROLE>` / `T2R_TEST_PASSWORD_<ROLE>` (ROLE upper-cased, other characters `_`) selected with
  `T2R_TEST_ROLE=<role>`. Either the user sets them before starting the agent (SKILL.md § 0), or the user typed an account in
  chat in this session: that one is as good, and reaches `drive.js` as a `T2R_TEST_USER=… T2R_TEST_PASSWORD=…` prefix of the one
  `node drive.js` command, from the brief, on every pass of the session.
  Nothing writes them to a file (the file guard blocks `<run>/t2r-credentials.json`). They are needed only when the
  app shows a sign-in form. The tester never prints, logs, copies or returns the values; the decision log redacts them.
  Use a user holding the app's roles (e.g. `Administrator`/`Registered`), preferably a low-privilege dev test account
  whose password is not used anywhere else: you have Bash, so these rules reduce accidental exposure but do not contain
  an injected tester. If the app shows a sign-in form and there is no account, `drive.js` waits for the user to sign in by
  hand in its window (`T2R_LOGIN_WAIT`, 300 s by default), then goes on; `results.manualSignIn` names the apps signed in that way.
  Nobody signed in within the wait: `blocked` (kind `credentials`), runtime testing is reported **blocked** (exit 4), the run is not
  declared complete, and nobody guesses credentials.
- **Never sign out.** No check clicks a logout link or button, clears cookies or storage, or starts a new profile: the session in the
  run's profile is what later passes, and the Traditional app's capture, start from. A behavior that needs a signed-out browser is
  reported as not tested, with that reason. The failed sign-in probe uses a throwaway browser of its own and leaves the session alone.
  **Never hardcode or commit credentials into this skill**, and keep them out of any file written to the repo.
- **Sensitive-key probe (every run).** Scan the JSON of every screen-data response for a key matching `password`,
  `passwd`, `pwd`, `salt`, `securitystamp`, `secret` or `apikey`, or ending in `password`, `token`, `secret` or
  `apikey` (case-insensitive, on the last path segment) and record each hit with its request and whether its value was
  empty (`drive.js` does both; never record the value). A hit with a value fails the run (the security gate section of
  SKILL.md); a key that is empty in every response is a column blanked at its producer and passes as "blanked". Do not add a
  behavior of your own for the probe: `check-runtime` decides from `sensitiveKeys`. Keys the module legitimately returns go
  in `T2R_ALLOW_KEYS`. A module with no screen-data requests reports the probe as "nothing to check", not as a failure.
- **Evidence, not assertion.** `results.json` holds one entry per behavior (name, pass, screenshot) and `drive.js`
  takes a screenshot per behavior in the pass folder; the manager spot-checks the returned verdict against them. A
  `pass` without evidence counts as not run.

## Notes
- Every pass uses the run's profile folder (`T2R_PROFILE`, inside the scratch dir; the Traditional app gets `<T2R_PROFILE>-traditional`):
  a pass starts signed in when an earlier one signed in, and the scratch dir, with the profiles, is deleted at the end of the run.
- OutSystems screens are client-rendered — wait on the actual widget/data (`waitForSelector`,
  `waitUntil: "networkidle"`), not just navigation.
- Search/filter widgets often match on specific fields (e.g. Name) — mirror the app's real filter when
  asserting, or you'll get false "no results".
