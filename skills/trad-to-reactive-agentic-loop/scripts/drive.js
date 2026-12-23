// drive.js — launch our own Chromium, exercise the app, and write results.json. The manager checks that file
// (t2r_tools.py check-runtime), not a summary, so every behavior goes through check(). The last line printed on stdout
// is the sha256 of results.json, so the manager can compare it with "resultsSha256" from check-runtime.
//
// Environment: T2R_OUT (folder for results.json and screenshots), T2R_PROFILE (the run's browser profile folder: every pass of the run
// uses the same one, so a sign-in carries from pass to pass; the Traditional app gets <T2R_PROFILE>-traditional; it must be a folder in the
// scratch dir under the system temp folder, and t2r-runs/browser-profiles.json lists it so end-run deletes it), APP_URL;
// T2R_TEST_USER / T2R_TEST_PASSWORD (the test account), needed only when the app shows a sign-in form; with T2R_TEST_ROLE=<role>
// the pair T2R_TEST_USER_<ROLE> / T2R_TEST_PASSWORD_<ROLE> instead (ROLE upper-cased, other characters -> _). They are read from
// the environment only, never from a file. The browser is always visible. With no account and a sign-in form, the user signs in by
// hand in that window: the driver waits for it (T2R_LOGIN_WAIT seconds, default 300), then goes on. Nothing here ever signs out.
// T2R_CHECKS=<file>: the tester's checks. The file exports `async ({ check, page, ctx, changing, results, APP, ORIGIN, BASE, OUT, redact, go, settle, screen, observe }) => { ... }`
// and runs once, after the sign-in, so nobody edits a copy of this script. T2R_ONLY=<name prefix>[,<name prefix>]: a re-check: only the
// behaviors whose name starts with one of them run (root loads and login always do), and results.json carries `only`, which check-runtime
// does not take as a pass's verdict. <T2R_OUT>/progress.log gets one line when the run starts and one per behavior.
// The checks also get `go(path)` (goto a screen of the app, then wait until the network is idle and the page has stopped changing) and
// `settle()` (the same wait, after a click): use them instead of fixed sleeps, which were about half of a run's time.
// `screen(name, { path, expect, fn })` is one screen behavior (screen:<name>): it opens the screen, settles, and fails on an error / login /
// no-permission page, an empty page or a missing `expect`. results.sleeps counts the fixed sleeps the checks made (check-runtime says so).
// Visual capture: the Traditional side and the Reactive side are captured at the same time; the second viewport is captured idle only
// (T2R_VISUAL_FULL=1: every state at both); the menus of the shared header / navigation are opened on the first screen only.
//
// Paired visual capture (T2R_VISUAL=1, runtime-testing.md "Visual parity"): after the checks, the same screens are opened in the
// Traditional app too, at 1920x1080 and 1366x768, idle / inputs focused and typed / menus opened / popups opened, and
// <T2R_OUT>/visual/visual-diff.json compares the matched elements (boxes, a few computed styles, the spacing and alignment between
// neighbours, flags) and the two screenshots as images: `look` is the share of the page that differs, and <name>-...-look.png puts the
// pair side by side with the differing cells tinted. The Traditional URL is "traditionalUrl" in runtime-target.json, else TRAD_URL, else
// --trad-url <url>; its host must be allowed exactly like APP_URL's.
// T2R_VISUAL_SCREENS names a JSON file (`t2r_tools visual-screens` writes it) [{"name", "reactive"?, "traditional"?,
// "open"?: ["<visible text>" | "css=<selector>"], "login"?: true, "signedOut"?: true, "probe"?: [{"selector", "traditional"?, "props"?}]}]:
// a `signedOut` screen is captured in a pair of contexts that never signed in, and `probe` asks for the computed style and the matching
// CSS rules of an element (the UI-fidelity analyst's request), on the idle state of the first viewport.
// Triggered states, on both apps: required-field validation (the primary button next to empty required inputs is clicked, with every
// request that is not a GET aborted meanwhile, so nothing is saved even when the screen does not validate), and once per app per day a
// failed sign-in (the test user with a made-up wrong password, a single attempt; T2R_NO_FAILED_LOGIN=1 skips it). After each, the
// validation and feedback messages are compared and 5 frames over 600 ms show whether the message animates (flag `animation`).
//
// Which hosts it will drive: localhost, plus
//   - the host of the URL the user gave in the request: `t2r_tools app-url --url` checks it against the prompts the user
//     typed and saves it in the current run folder's runtime-target.json (<project>/t2r-runs/current.json names it; the project folder
//     is T2R_PROJECT_DIR, else the agent runtime's own project variable);
//   - the hosts the user listed once in ~/.t2r/runtime.json:
//       {"appBaseUrl": "https://dev.example.com", "allowedHosts": ["dev.example.com"]}
// The file guard keeps the manager from writing either file, so the agent cannot widen the list. Pages on those hosts may also load
// fonts and stylesheets (GET, https) from a font host: Google Fonts, plus the user's `assetHosts` in the same file (assetOk).
// Run it from a folder where `npm i playwright@<exact version> --save-exact` was done: node drive.js
//
// Login: authenticate() signs in with the test account and returns null when the browser really is signed in (or the app
// never asks), or {kind, reason} when it is not. kind says whose problem it is:
//   "credentials"  the app shows a sign-in form and T2R_TEST_USER / T2R_TEST_PASSWORD are not set -> results.blocked (check-runtime exits 4); the
//                  manager asks the user for a test account and runs the pass again
//   "environment"  the app sent the browser to another origin (an identity provider this driver cannot use; on a login page with no
//                  password form, its sign-in control is clicked once to see where it leads), or such a page shows an identity
//                  provider's sign-in button or belongs to another module -> results.blocked
//   "permissions"  signed in but sent to a no-permission page: the test user lacks roles -> results.blocked
//   "login"        the form was submitted and is still showing (or the app stays on a login page), and nothing shows the module is
//                  at fault: a wrong test account looks the same; also a T2R_LOGGED_IN_SELECTOR that never appears -> results.blocked
//   "login-module" the same, but the same account signs in to the Traditional app: the Reactive sign-in is what fails
//                  -> results.blocked; a module defect the manager fixes in § 5
//   "login-page"   the module's own login screen has no password field, no identity provider's button, and no sign-in control
//                  that leads outside the app, also at <app>/Login: its sign-in redirect or Login screen is broken -> results.blocked;
//                  a module defect the manager fixes in § 5
//   "app-error"    the app's own origin answered with an error page, an internal error or a redirect loop after the form was
//                  submitted: a defect of the module's own login flow -> NOT blocked: results.loginDefect is set, the login
//                  behavior fails, and the manager fixes it in the fix loop like any other hard blocker
// Signed in means: no password field after the wait, the path below the module is not a login / error / no-permission page, and
// the app never tried to send the browser to another origin. T2R_LOGGED_IN_SELECTOR (optional) adds a positive marker that must be
// present. Without it "signed in" is the absence of those signs; check-runtime also reports a run whose every console error is a
// role error as blocked, whatever the tester claimed.
//
// What this protects against, and what it does not:
//  - It reduces accidental exposure: page content cannot make THIS script call another origin (every request to
//    another origin is aborted), an APP_URL on a host the user did not list is refused (the test user's password is sent
//    to that host), and the test user's name and password are redacted from what it writes.
//  - It does NOT contain an injected tester. The tester runs this file from its own scratch folder with a shell, so it
//    can edit a copy, print its environment or call any host. Use a low-privilege dev test account whose password
//    is not used anywhere else.
//  - ~/.t2r/runtime.json is written by the USER; the manager and the tester never write it.
const fs = require("fs");
const crypto = require("crypto");
const OUT = process.env.T2R_OUT;                          // where results.json and screenshots go
const APP = process.env.APP_URL || "http://localhost/<ModuleName>/";
if (!OUT && require.main === module) { console.error("T2R_OUT is not set"); process.exit(1); }
const results = { behaviors: [], consoleErrors: [], failedResponses: [], scriptUrls: [], sensitiveKeys: [], dataResponses: 0, dataRequests: 0, abortedRequests: [] };
const ONLY = (process.env.T2R_ONLY || "").split(",").map(x => x.trim()).filter(Boolean);
if (ONLY.length) results.only = ONLY;
// T2R_PASS_MODE=visual: a pass after style-only changes (runtime-scope prints mode "visual"): the checks only open the scoped screens and
// the paired capture runs. check-runtime records the mode, and final-audit asks for a behaviour pass after the last visual one.
// T2R_PASS_MODE=probe: a look at the app that is no pass (the manager asks what a screen does now): check-runtime never takes it for one.
results.passMode = ["visual", "probe"].includes(process.env.T2R_PASS_MODE) ? process.env.T2R_PASS_MODE : "behaviour";
// T2R_TRY_CSS=<file>: a CSS trial (runtime-pass.md, "Try CSS in the page first"). The paired capture runs with the file's CSS added as the
// last stylesheet of every Reactive page; nothing is published or saved, and check-runtime never takes a trial for a runtime pass.
const TRY_CSS = (() => {
  if (!process.env.T2R_TRY_CSS) return null;
  try { return fs.readFileSync(process.env.T2R_TRY_CSS, "utf8"); } catch { return ""; }
})();
if (TRY_CSS !== null) results.trialCss = { sha256: crypto.createHash("sha256").update(TRY_CSS).digest("hex"), bytes: TRY_CSS.length };
const wanted = name => !ONLY.length || name === "root loads" || name === "login" || ONLY.some(p => name.startsWith(p));
const progress = line => { try { fs.appendFileSync(`${OUT}/progress.log`, `${new Date().toISOString()} ${line}\n`); } catch { /* the log is a convenience */ } };
// What the user allowed (SKILL.md § 8). `t2r_tools runtime-mode` records it in the run's tester-data.json: "own" (the default: create,
// edit and delete only records this tester created, named t2r_test_...), "readonly" (change no data at all) or "none"; the tester passes
// its brief's T2R-DATA line as T2R_DATA_MODE. The stricter of the two applies. It fails closed: with neither, with a file that cannot be
// read or an unknown value, the mode is readonly. A run with no file of its own keeps a readonly (or none) the user asked for in another
// module's run of the project (the skill went back to a producer, whose run has no file).
const DATA_MODE = (() => {
  const RANK = { own: 0, readonly: 1, none: 2 };
  const known = m => typeof m === "string" && Object.prototype.hasOwnProperty.call(RANK, m);
  const fromFile = f => {
    try { const m = JSON.parse(fs.readFileSync(f, "utf8")).mode; return known(m) ? m : "readonly"; }
    catch (e) { return e && e.code === "ENOENT" ? null : "readonly"; }
  };
  const file = process.env.T2R_TESTER_DATA || `${currentRunDir()}/tester-data.json`;
  let recorded = fromFile(file);
  if (recorded === null && !process.env.T2R_TESTER_DATA) {
    let others = [];
    try { others = fs.readdirSync(`${projectDir()}/t2r-runs`).map(d => fromFile(`${projectDir()}/t2r-runs/${d}/run/tester-data.json`)); } catch { /* no runs */ }
    if (others.some(m => m === "readonly" || m === "none")) recorded = "readonly";
  }
  const env = process.env.T2R_DATA_MODE;
  const brief = env === undefined || env === "" ? null : (known(env) ? env : "readonly");
  const modes = [recorded, brief].filter(m => m !== null);
  if (!modes.length) return "readonly";
  return modes.reduce((a, b) => (RANK[b] > RANK[a] ? b : a));
})();
results.dataMode = DATA_MODE === "readonly" ? "readonly" : "own";
results.changes = [];
// Call before every click or submit that creates, edits or deletes a record, with the record's name (the new record's name for a
// create). In "own" mode a record whose name does not start with t2r_test_ is refused, and in "readonly" mode every change is: the check
// throws and fails. Every call is listed in results.changes, and check-runtime fails a pass whose list holds a change the user did not
// allow. A delete link without a confirm dialog deletes at once, so resolve the record's name first, and never take a dismissed dialog
// for a cancelled action.
function changing(kind, record) {
  const name = String(record == null ? "" : record);
  const own = name.toLowerCase().startsWith("t2r_test_");
  results.changes.push({ kind, record: name.slice(0, 80), own });
  if (DATA_MODE === "readonly") throw new Error(`refusing to ${kind} "${name.slice(0, 60)}": the user chose to touch no data at all (tester-data.json: readonly)`);
  if (!own) throw new Error(`refusing to ${kind} "${name.slice(0, 60)}": not a t2r_test_ record (the user allowed changes only to what the tester creates)`);
}
// In readonly mode the extra verb checks ("<screen>:save", "<screen>:create", ...) never run; in own mode they run on any allowed
// host, and changing() keeps them to the tester's own t2r_test_ records. The screen check itself ("screen:<Name>") always runs,
// whatever the screen is called.
const VERBS = "save|create|delete|remove|submit|new";
const isMutating = name => /^screen:/i.test(name)
  ? new RegExp(`^screen:[^:]+:(${VERBS})\\b`, "i").test(name)
  : new RegExp(`\\b(${VERBS})\\b`, "i").test(name);
// Sensitive-key probe: the key itself is the last path segment. An exact name, or a name ending in one of four words.
// T2R_ALLOW_KEYS (comma list of exact key names, set by the user) clears a legitimate field.
const SENS_EXACT = /^(password|passwd|pwd|salt|securitystamp|secret|apikey)$/i;
const SENS_SUFFIX = /(password|token|secret|apikey)$/i;
const ALLOW_KEYS = new Set((process.env.T2R_ALLOW_KEYS || "").split(",").map(x => x.trim().toLowerCase()).filter(Boolean));
const isSensitive = k => !ALLOW_KEYS.has(String(k).toLowerCase()) && (SENS_EXACT.test(k) || SENS_SUFFIX.test(k));
const abortedSet = new Set();
const LOCAL_HOSTS = ["localhost", "127.0.0.1", "[::1]"];
// The user's runtime target (see the header). Unreadable or missing: localhost only.
function loadAllowedHosts() {
  const hosts = new Set();
  try {
    const c = JSON.parse(fs.readFileSync(runtimeConfigPath(), "utf8"));
    if (c && typeof c === "object") {
      if (typeof c.appBaseUrl === "string") { try { hosts.add(new URL(c.appBaseUrl).hostname.toLowerCase()); } catch { /* ignore */ } }
      for (const h of Array.isArray(c.allowedHosts) ? c.allowedHosts : []) if (typeof h === "string" && h.trim()) hosts.add(h.trim().toLowerCase());
    }
  } catch { /* no config */ }
  // The URL the user gave in the request, verified against their typed prompts by `t2r_tools app-url --url` and saved in a
  // run file the file guard keeps the manager from writing.
  try {
    const t = readTarget();
    // "environment": no URL typed and no appBaseUrl, so t2r_tools took the environment Service Studio is connected to, read from the
    // harness-written searchApps result (the run publishes there)
    if (t && ["request", "environment"].includes(t.source) && typeof t.url === "string") hosts.add(new URL(t.url).hostname.toLowerCase());
    // the Traditional app's URL, when t2r_tools saved one in the same file (the same verification, the same guard)
    const tu = trustedTraditionalUrl(t, ["request", "environment"]);
    if (tu) hosts.add(new URL(tu).hostname.toLowerCase());
  } catch { /* none */ }
  return hosts;
}
// The Traditional app's URL saved in runtime-target.json, when t2r_tools vouches for it. `app-url --traditional-url` saves it with
// "traditionalSource": "request" (typed by the user, verified against their prompts) and `--traditional-module` alone with "default"
// (http://localhost/<Module>/); neither sets the top-level "source", which belongs to the Reactive URL. `sources` lists the
// traditionalSource values that count: the allowed-host list takes "request" and "environment" (the connected environment, see
// loadAllowedHosts), since a default is localhost already.
function trustedTraditionalUrl(t, sources = ["request", "environment", "default"]) {
  if (!t || typeof t.traditionalUrl !== "string") return null;
  return sources.includes(t.traditionalSource) ? t.traditionalUrl : null;
}
function readTarget() {
  try { return JSON.parse(fs.readFileSync(`${currentRunDir()}/runtime-target.json`, "utf8")); }
  catch { return null; }
}
const ALLOWED_HOSTS = loadAllowedHosts();
// Fonts and stylesheets a page loads from a font host: a GET over https whose resource type is stylesheet or font, from Google Fonts
// (the host a theme's Font setting imports from) or a host the user lists in ~/.t2r/runtime.json `assetHosts`. Blocking them
// fails the theme's font @import in the test browser only, and invites rewriting the theme's font to suit the test. Nothing
// else from another host loads: no script, no XHR, no image, no write.
const DEFAULT_ASSET_HOSTS = ["fonts.googleapis.com", "fonts.gstatic.com"];
function loadAssetHosts() {
  const hosts = new Set(DEFAULT_ASSET_HOSTS);
  try {
    const c = JSON.parse(fs.readFileSync(runtimeConfigPath(), "utf8"));
    for (const h of c && Array.isArray(c.assetHosts) ? c.assetHosts : []) if (typeof h === "string" && h.trim()) hosts.add(h.trim().toLowerCase());
  } catch { /* no config */ }
  return hosts;
}
const ASSET_HOSTS = loadAssetHosts();
function assetOk(request, hosts = ASSET_HOSTS) {
  try {
    if (request.method() !== "GET" || !["stylesheet", "font"].includes(request.resourceType())) return false;
    const p = new URL(request.url());
    return p.protocol === "https:" && hosts.has(p.hostname.toLowerCase());
  } catch { return false; }
}
// The test user's credentials, from the environment only (SKILL.md section 0): never read from a file, printed or written.
function loadCredentials() {
  const role = (process.env.T2R_TEST_ROLE || "").trim().toUpperCase().replace(/[^A-Z0-9]/g, "_");
  const sfx = role ? `_${role}` : "";
  const user = process.env[`T2R_TEST_USER${sfx}`], password = process.env[`T2R_TEST_PASSWORD${sfx}`];
  return user && password ? { user, password } : null;
}
const CREDS = loadCredentials();
const redact = (s, min = 1) => {
  s = String(s);
  for (const secret of CREDS ? [CREDS.password, CREDS.user] : []) {
    if (!secret || secret.length < min) continue;
    // as typed, and as a URL query or JSON string would carry it
    for (const form of new Set([secret, encodeURIComponent(secret), JSON.stringify(secret).slice(1, -1)])) s = s.split(form).join("***");
  }
  return s;
};
// every string redacted before serialisation, so a value JSON escapes (a quote or backslash in the password) is still found; a
// value shorter than 4 characters is left (it would blank ordinary text: the strings that can carry it are redacted where made)
const redactJSON = obj => JSON.stringify(obj, (k, v) => (typeof v === "string" ? redact(v, 4) : v), 2);
const save = () => fs.writeFileSync(`${OUT}/results.json`, redactJSON(results));
// The tester's return, in the one shape the roster defines, written from results.json so it always matches it (a hand-written
// perBehavior once missed behaviors and check-runtime refused the pass): the tester returns the content of <T2R_OUT>/return.json.
function writeReturn() {
  const path = require("path");
  const ret = { resultsPath: path.resolve(`${OUT}/results.json`).replace(/\\/g, "/"),
                perBehavior: results.behaviors.filter(b => typeof b.pass === "boolean")
                  .map(b => ({ name: b.name, pass: b.pass, ...(!b.pass && b.observed !== undefined && { observed: b.observed }) })) };
  const vd = `${OUT}/visual/visual-diff.json`;
  if (fs.existsSync(vd)) ret.visualDiffPath = path.resolve(vd).replace(/\\/g, "/");
  fs.writeFileSync(`${OUT}/return.json`, JSON.stringify(ret, null, 1));
}
function finish() {
  try {
    save();
    writeReturn();
    console.log(crypto.createHash("sha256").update(fs.readFileSync(`${OUT}/results.json`)).digest("hex"));
  } catch (e) {
    console.error("cannot write results.json: " + redact(e));
    process.exitCode = 1;
  }
}
// Whether a hit's value carries anything. Only the emptiness is recorded, never the value: a key whose value is empty in every
// response is a column blanked at its producer (data-sensitivity.md, the interim fix), which check-runtime passes as "blanked".
const isEmptyValue = x => x === "" || x === null || x === undefined ||
  (Array.isArray(x) && x.length === 0) || (typeof x === "object" && x !== null && !Array.isArray(x) && Object.keys(x).length === 0);
function scan(v, url, path = "") {
  if (Array.isArray(v)) v.forEach((x, i) => scan(x, url, `${path}[${i}]`));
  else if (v && typeof v === "object")
    for (const [k, x] of Object.entries(v)) {
      if (isSensitive(k)) results.sensitiveKeys.push({ key: k, url, path: `${path}.${k}`, empty: isEmptyValue(x) });
      scan(x, url, `${path}.${k}`);
    }
}
// Tested on the path below the module only: a module called CustomLogin is not a login page.
const LOGIN_PATH = /(?:^|\/)(?:login|signin)(?:\.[a-z]+)?(?:\/|$)/i;
const ERROR_PATH = /(?:^|\/)(?:_error|internalerror)(?:\.[a-z]+)?(?:\/|$)/i;
const PERMISSION_PATH = /(?:^|\/)(?:nopermission|invalidpermissions)(?:\.[a-z]+)?(?:\/|$)/i;
// login-module and login-page are the module's own sign-in failing (the apply guard lets fixes go ahead before a checked pass); login
// is a sign-in that failed with no sign the module is at fault (a wrong test password, a marker that never appeared, a driver error)
const BLOCKING_KINDS = new Set(["credentials", "environment", "permissions", "login", "login-module", "login-page"]);
// A button or link that signs in through an identity provider (Azure AD / Entra, Okta, Google, SAML ...): a login page with one and no
// password field is the setup's sign-in, which this driver cannot use, not a broken module
const IDP_CONTROL = /sign\s*in\s+with|log\s*in\s+with|continue\s+with|single\s+sign|\bsso\b|azure|entra\b|okta|microsoft|google|saml|openid|oauth|auth0|keycloak|ping\s*identity|adfs/i;
async function idpControl(page) {
  for (const role of ["button", "link"]) {
    try { if (await page.getByRole(role, { name: IDP_CONTROL }).first().count()) return true; } catch { /* none */ }
  }
  return false;
}
// The control a formless login page signs in with: a button or link named like a sign-in (several languages), else the page's only
// button. Clicked once by authenticate() to see where it leads; "button" / "link" / "only button", or null when there is none.
const SIGN_IN_CONTROL = /log\s*-?\s*in|log\s*on|sign\s*-?\s*in|continue|entrar|iniciar|acceder|anmelden|einloggen|connexion|connecter|accedi/i;
async function clickSignIn(page) {
  const tries = [["button", { name: SIGN_IN_CONTROL }, "button"], ["link", { name: SIGN_IN_CONTROL }, "link"], ["button", undefined, "only button"]];
  for (const [role, opts, label] of tries) {
    try {
      const all = page.getByRole(role, opts);
      const n = await all.count();
      if (!n || (label === "only button" && n !== 1)) continue;
      await all.first().click({ timeout: 3000 });
      return label;
    } catch { /* not clickable: the next one */ }
  }
  return null;
}
// Whether the test account signs in to the Traditional app: true, false, or null when that cannot be told (no Traditional URL, its host
// not allowed, no sign-in form there, an error). Asked only when the Reactive sign-in failed after the credentials were submitted: true
// means the account is right and the Reactive sign-in is what fails (kind login-module); false means the account itself is refused.
async function tradAcceptsCredentials(chromium) {
  const tu = tradUrl();
  if (!tu || !CREDS) return null;
  let turl, browser;
  try { turl = new URL(tu); } catch { return null; }
  if (!LOCAL_HOSTS.includes(turl.hostname) && !ALLOWED_HOSTS.has(turl.hostname.toLowerCase())) return null;
  try {
    browser = await chromium.launch({ headless: false });
    const c = await browser.newContext({ ignoreHTTPSErrors: LOCAL_HOSTS.includes(turl.hostname) });
    await c.route("**/*", route => traditionalRouteOk(turl, route.request().url()) ? route.continue() : route.abort());
    const p = await c.newPage();
    await p.goto(turl.href, { waitUntil: "networkidle" });
    const pw = p.locator('input[type="password"]:visible').first();
    if (!(await pw.count())) return null;
    await p.locator('input[type="text"]:visible, input[type="email"]:visible').first().fill(CREDS.user);
    await pw.fill(CREDS.password);
    await submitCredentials(p, pw);
    return !(await p.locator('input[type="password"]:visible').count()) && !LOGIN_PATH.test(new URL(p.url()).pathname);
  } catch { return null; }
  finally { if (browser) await browser.close().catch(() => {}); }
}
// The browser profiles hold the signed-in session, so they live only in the scratch dir under the system temp folder (never in the
// project), and every profile a pass used is listed in <project>/t2r-runs/browser-profiles.json: `end-run`, and the start of a new run,
// delete them, also after a run that stopped early.
function inTemp(dir) {
  const path = require("path"), os = require("os");
  const norm = p => { const r = path.resolve(p); return process.platform === "win32" ? r.toLowerCase() : r; };
  const real = p => { try { return (fs.realpathSync.native || fs.realpathSync)(p); } catch { return p; } };
  const roots = [os.tmpdir(), real(os.tmpdir())].map(norm);
  const parent = real(path.dirname(path.resolve(dir)));
  const cands = [norm(dir), norm(path.join(parent, path.basename(dir)))];
  return cands.some(c => roots.some(r => c.startsWith(r + path.sep) && path.dirname(c) !== r));
}
function noteProfile(dir) {
  const path = require("path");
  const root = `${projectDir()}/t2r-runs`;
  if (!fs.existsSync(root)) return;
  const file = `${root}/browser-profiles.json`;
  let list = [];
  try { list = JSON.parse(fs.readFileSync(file, "utf8")); } catch { /* none yet */ }
  if (!Array.isArray(list)) list = [];
  const abs = path.resolve(dir);
  if (!list.includes(abs)) { list.push(abs); try { fs.writeFileSync(file, JSON.stringify(list, null, 1)); } catch { /* end-run then finds none */ } }
}
// A login without "Remember me" sets session cookies (no expiry), and Chromium does not write those to the profile when it closes, so
// the next pass would start signed out and wait for a sign-in nobody gives. The cookies are saved in the profile when a pass ends and
// put back when the next one opens it.
const COOKIES = "t2r-cookies.json";
async function openProfile(chromium, dir, opts) {
  noteProfile(dir);
  const c = await chromium.launchPersistentContext(dir, opts);
  try { const list = JSON.parse(fs.readFileSync(`${dir}/${COOKIES}`, "utf8")); if (Array.isArray(list) && list.length) await c.addCookies(list); }
  catch { /* nothing saved yet */ }
  return c;
}
async function closeProfile(c, dir) {
  try { const { cookies } = await c.storageState(); fs.writeFileSync(`${dir}/${COOKIES}`, JSON.stringify(cookies), { mode: 0o600 }); }
  catch { /* best effort: the next pass may ask for a sign-in again */ }
  await c.close();
}
let ctx;
async function main() {
  if (DATA_MODE === "none") { results.blocked = "the user declined runtime testing (tester-data.json)"; results.blockedKind = "declined"; return; }
  if (!process.env.T2R_PROFILE) { results.blocked = "T2R_PROFILE not set (pass the run's browser profile folder)"; return; }
  if (!inTemp(process.env.T2R_PROFILE)) {
    results.blocked = "T2R_PROFILE must be a folder in the scratch dir under the system temp folder (it keeps the signed-in session): <scratch>/profile";
    return;
  }
  if (TRY_CSS !== null && (!TRY_CSS.trim() || process.env.T2R_VISUAL !== "1")) {
    results.blocked = !TRY_CSS.trim() ? "T2R_TRY_CSS names a file that cannot be read or is empty" : "a CSS trial (T2R_TRY_CSS) needs the paired capture (T2R_VISUAL=1)";
    return;
  }
  progress(`start only=${ONLY.join(",") || "-"} visual=${process.env.T2R_VISUAL === "1" ? 1 : 0} checks=${process.env.T2R_CHECKS ? 1 : 0}`);
  let url;
  try { url = new URL(APP); } catch { results.blocked = `APP_URL is not a valid URL: ${APP}`; return; }
  const remote = !LOCAL_HOSTS.includes(url.hostname);
  if (remote && !ALLOWED_HOSTS.has(url.hostname.toLowerCase())) {
    results.blocked = `refusing non-local host ${url.hostname}: the user did not give it in the request (t2r_tools app-url --url) ` +
      "and it is not in ~/.t2r/runtime.json (appBaseUrl or allowedHosts)" +
      (projectDir() !== "." ? "" :
        `. T2R_PROJECT_DIR is not set, so the run folder (${projectDir()}/t2r-runs/current.json) was not found: run again with ` +
        "T2R_PROJECT_DIR=<the project folder, the one holding t2r-runs> on the command");
    return;
  }
  const ORIGIN = url.origin;
  const BASE = url.pathname.endsWith("/") ? url.pathname : url.pathname + "/";
  const { chromium } = require("playwright");
  ctx = await openProfile(chromium, process.env.T2R_PROFILE, { headless: false });
  // Origin lock: the app's own origin only. Everything else (page-supplied links, trackers, exfiltration) is aborted.
  await ctx.route("**/*", route => {
    const u = route.request().url();
    if (writeBlocked(route)) return route.abort();
    let ok = false;
    try { const p = new URL(u); ok = p.origin === ORIGIN || p.protocol === "data:" || p.protocol === "about:"; } catch { /* unparsable: abort */ }
    if (ok || assetOk(route.request())) return route.continue();
    abortedSet.add(u);
    if (results.abortedRequests.length < 50) results.abortedRequests.push(redact(u).slice(0, 200));
    return route.abort();
  });
  const page = ctx.pages()[0] ?? await ctx.newPage();
  // Chromium logs "Failed to load resource" for a request the origin lock aborted: that is our doing, not an app
  // error, so an error that names an aborted URL is dropped here (the URL stays in abortedRequests).
  const ownAbort = m => {
    const loc = (typeof m.location === "function" && m.location() && m.location().url) || "";
    const text = m.text();
    return abortedSet.has(loc) || [...abortedSet].some(u => text.includes(u));
  };
  // Chromium's text for a resource that failed to load ("Failed to load resource: ... 404") names no file: the URL is only in the
  // message's location, so it is added (without its query) when the text does not already carry it. Without it, a missing font was
  // taken for a validation error in one run and for a driver abort in the next.
  const bare = u => String(u || "").split(/[?#]/)[0];
  const withUrl = m => {
    const text = m.text(), loc = bare((typeof m.location === "function" && m.location() && m.location().url) || "");
    return loc && !text.includes(loc) ? `${text} [${loc}]` : text;
  };
  page.on("console", m => { if (m.type() === "error" && !ownAbort(m)) results.consoleErrors.push(redact(withUrl(m))); });
  page.on("pageerror", e => results.consoleErrors.push(redact(e)));
  let externalNav = null;                                  // origin the app tried to navigate the page to (an identity provider)
  const outward = r => { try { const u = new URL(r.url()); if (u.origin !== ORIGIN && !["data:", "about:"].includes(u.protocol)) externalNav = u.origin; } catch { /* ignore */ } };
  // a sign-in button may open the identity provider in a popup instead: its own navigation counts the same (the origin lock aborts it)
  page.on("popup", p => { try { p.on("request", r => { if (r.isNavigationRequest()) outward(r); }); } catch { /* ignore */ } });
  page.on("request", r => {
    if (r.isNavigationRequest() && r.frame() === page.mainFrame()) outward(r);
    if (r.resourceType() === "script") results.scriptUrls.push(r.url());
    if (/\/screenservices\//i.test(r.url()) && r.url().startsWith(ORIGIN)) results.dataRequests++;
  });
  page.on("response", async r => {
    // every response that failed (status 400 or more), so a console error has the request behind it: method, status, URL without query
    const status = typeof r.status === "function" ? r.status() : 0;
    if (status >= 400 && results.failedResponses.length < 50) {
      const method = (() => { try { return r.request().method(); } catch { return ""; } })();
      results.failedResponses.push({ status, ...(method && { method }), url: redact(bare(r.url())).slice(0, 200) });
    }
    // screen data requests (aggregates, data actions)
    if (!/\/screenservices\//i.test(r.url()) || !r.url().startsWith(ORIGIN)) return;
    try { scan(await r.json(), r.url()); results.dataResponses++; } catch { /* not JSON */ }
  });
  // A check passes only when its function returns exactly true. In readonly mode the extra Save/Create/Delete checks are
  // recorded as skipped with a reason, which check-runtime lists as "not run".
  let lastError = "";
  // observe(value): what the running check saw (a count, a text, a state), recorded with it as `observed`, so a failure says what the
  // page showed and the manager does not have to guess it from the screenshot. The last call in a check wins.
  let observed = null;
  const observe = v => { observed = typeof v === "string" ? v : (() => { try { return JSON.stringify(v); } catch { return String(v); } })(); };
  async function check(name, fn, opts = {}) {
    if (!wanted(name)) return undefined;
    if (DATA_MODE === "readonly" && (opts.mutating || isMutating(name))) {
      results.behaviors.push({ name, skipped: true, reason: "not run: the user chose to touch no data (tester-data.json: readonly)" });
      progress(`${name} skipped`); save(); return;
    }
    let pass = false, error;
    const c0 = results.consoleErrors.length;               // the console errors logged while this check ran are its own: check-runtime
    const f0 = results.failedResponses.length;
    observed = null;
    try { pass = (await fn()) === true; } catch (e) { error = redact(e); }   // keys them console:<Screen>, apart from the check's pass
    lastError = error || "";
    const screenshot = `${OUT}/${name.replace(/\W+/g, "_")}.png`;
    try { await page.screenshot({ path: screenshot }); } catch (e) { error = (error ? error + "; " : "") + "screenshot failed: " + redact(e); }
    const consoleSeen = results.consoleErrors.slice(c0, c0 + 20);
    const failedSeen = results.failedResponses.slice(f0, f0 + 10);
    results.behaviors.push({ name, pass, screenshot, ...(error && { error }), ...(consoleSeen.length && { console: consoleSeen }),
                             ...(failedSeen.length && { failedResponses: failedSeen }),
                             ...(observed !== null && { observed: redact(observed).slice(0, 300) }) });
    progress(`${name} ${pass ? "pass" : "FAIL"}`);
    save();
    return pass;
  }
  await check("root loads", async () => { const r = await page.goto(APP, { waitUntil: "networkidle" }); return !!r && r.ok(); });
  const rootError = lastError;
  // Returns null when signed in, else the reason. Adjust the two selectors to the app's login form if the defaults do not match.
  async function authenticate() {
    const pw = () => page.locator('input[type="password"]:visible').first();
    const rel = () => { const p = new URL(page.url()).pathname; return p.startsWith(BASE) ? p.slice(BASE.length) : p; };
    const idp = () => ({ kind: "environment", reason: `the app sent the browser to another origin (${externalNav}): sign-in goes through an identity provider this driver cannot use` });
    // The submitted credentials did not sign in. That is the module's fault (login-module) only when the same account signs in to the
    // Traditional app; otherwise the account or the setup may be what fails (login), and that never lets a change through unchecked.
    const rejected = async why => {
      const trad = await tradAcceptsCredentials(chromium);
      results.traditionalSignIn = trad === null ? "not tried" : trad ? "accepted" : "refused";
      if (trad) return { kind: "login-module", reason: `${why}, and the same account signs in to the Traditional app: the Reactive sign-in is what fails` };
      return { kind: "login", reason: why + (trad === false ? ", and the Traditional app refuses the same account: check the test account"
                                                          : " (the Traditional app could not be tried with the same account: a wrong test account looks the same)") };
    };
    if (/too[ _]many[ _]redirects/i.test(rootError)) return { kind: "app-error", reason: "the app's start page ends in a redirect loop (" + rootError.slice(0, 120) + ")" };
    if (externalNav) return idp();
    try { await pw().waitFor({ state: "visible", timeout: 8000 }); } catch { /* no form: already signed in, or not a login page */ }
    if (externalNav) return idp();
    if (!(await pw().count()) && PERMISSION_PATH.test(rel())) {   // an anonymous first load can end on a blank NoPermission page instead of Login; look again once, and say so
      results.rootNoPermissionRetried = true;
      await page.goto(APP, { waitUntil: "load" }).catch(() => {});
      await settlePage(page);
      try { await pw().waitFor({ state: "visible", timeout: 8000 }); } catch { /* still no form */ }
      if (externalNav) return idp();
    }
    let sawIdp = false, submitted = false;   // an identity provider's sign-in button seen on a formless login page; credentials sent
    if (!(await pw().count()) && LOGIN_PATH.test(rel()) && !/^login\/?$/i.test(rel())) {
      // a login page with no form (a redirect to a login route that does not render one): try the module's own Login screen once
      results.loginRetried = rel();
      if (await idpControl(page)) sawIdp = true;
      await page.goto(ORIGIN + BASE + "Login", { waitUntil: "load" }).catch(() => {});
      await settlePage(page);
      try { await pw().waitFor({ state: "visible", timeout: 8000 }); } catch { /* still no form */ }
      if (externalNav) return idp();
      if (!(await pw().count()) && await idpControl(page)) sawIdp = true;
      if (!(await pw().count())) {
        // no form there either: go back to the start page. Wherever <app>/Login led (an anonymous screen, say) proves no sign-in; the
        // start page sending the browser to a login page again is what the checks below judge
        await page.goto(APP, { waitUntil: "load" }).catch(() => {});
        await settlePage(page);
        if (externalNav) return idp();
      }
    }
    if (!(await pw().count()) && LOGIN_PATH.test(rel()) && !sawIdp && !(await idpControl(page))) {
      // A login page with no password field and no button named after an identity provider may still sign in through one: an SSO
      // screen's plain "Log in" goes to the identity provider only when clicked. Click its sign-in control once (nothing is typed): a
      // navigation to another origin, in the page or a popup, is the identity provider (the origin lock aborts it, externalNav records
      // it); a control that opens the form shows the password field, which the steps below fill.
      const clicked = await clickSignIn(page);
      if (clicked) {
        results.loginControlClicked = clicked;
        await settlePage(page);
        try { await pw().waitFor({ state: "visible", timeout: 3000 }); } catch { /* still no form */ }
        if (externalNav) return idp();
      }
    }
    if (await pw().count() && !CREDS) {
      // no account: the user signs in by hand in the visible window, and the session stays in the run's profile for the next passes
      const done = await waitForManualSignIn(page, async () => (await pw().count()) > 0 || LOGIN_PATH.test(rel()), "the Reactive app");
      if (externalNav) return idp();
      if (!done) return { kind: "credentials", reason: `the app shows a sign-in form, no test credentials were given, and nobody signed in in the browser window within ${loginWait()} s` };
    } else if (await pw().count()) {
      await page.locator('input[type="text"]:visible, input[type="email"]:visible').first().fill(CREDS.user);
      await pw().fill(CREDS.password);
      // Enter did not submit (the sign-in inputs are not in a Form widget): the button is used and the run says so, so a defect of the Login screen does not block every other check
      if (await submitCredentials(page, pw())) results.enterDidNotSubmitLogin = true;
      submitted = true;
      if (externalNav) return idp();
      if (await pw().count()) return await rejected("a password field is still showing after the credentials were submitted");
    } else if (LOGIN_PATH.test(rel())) {
      // no form here or at <app>/Login. With no account the user may still sign in by hand in the visible window; with one, there is
      // nothing to fill
      const done = !CREDS && await waitForManualSignIn(page, async () => (await pw().count()) > 0 || LOGIN_PATH.test(rel()), "the Reactive app");
      if (externalNav) return idp();
      if (!done) {
        const where = `the page is a login page (${rel()}) with no password field, also at ${BASE}Login${CREDS ? "" : ", and nobody signed in in the browser window"}`;
        // a sign-in button of an identity provider: the setup's sign-in, which this driver cannot use
        if (sawIdp || await idpControl(page))
          return { kind: "environment", reason: `${where}, and a sign-in button or link of an identity provider: sign-in goes through it, which this driver cannot use` };
        // another module's login page (a central sign-in module): the setup, not this module
        if (!new URL(page.url()).pathname.startsWith(BASE))
          return { kind: "environment", reason: `${where}; the login page belongs to another module` };
        // the module's own login screen with nothing to sign in with: its sign-in redirect or its Login screen is broken
        return { kind: "login-page", reason: `${where}: the module's own login screen has nothing to sign in with` };
      }
    }
    if (ERROR_PATH.test(rel())) return { kind: "app-error", reason: `the app answered with an error page (${rel()})` };
    if (PERMISSION_PATH.test(rel())) return { kind: "permissions", reason: `signed in, but sent to a no-permission page (${rel()}): the test user lacks the roles` };
    if (LOGIN_PATH.test(rel())) {
      const why = `still on a login page (${rel()})`;
      return submitted ? await rejected(why + " after the credentials were submitted") : { kind: "login", reason: why };
    }
    if (process.env.T2R_LOGGED_IN_SELECTOR) {
      try { await page.locator(process.env.T2R_LOGGED_IN_SELECTOR).first().waitFor({ state: "visible", timeout: 8000 }); }
      catch { return { kind: "login", reason: "the T2R_LOGGED_IN_SELECTOR marker never appeared" }; }
    }
    return null;
  }
  let loginProblem = null;
  const signedIn = await check("login", async () => { loginProblem = await authenticate(); return loginProblem === null; });
  if (!signedIn) {
    const kind = loginProblem ? loginProblem.kind : "login", reason = redact(loginProblem ? loginProblem.reason : "see the login behavior");
    if (BLOCKING_KINDS.has(kind)) { results.blocked = `login did not succeed: ${reason}`; results.blockedKind = kind; }
    else results.loginDefect = `${kind}: ${reason}`;      // the app's own login flow is broken: a defect, not the environment's problem
    return;
  }
  // ... one check("screen:<ScreenName>", async () => { ...; return <boolean>; }) per screen the manager listed, and
  //     one check("<behavior>", ...) per row of the table in runtime-testing.md. Return true to pass. ...
  // The wait a fixed sleep stood for: the network is idle, then no change to the page for `quietMs` (at most `maxMs`).
  const settle = (quietMs = 300, maxMs = 2500) => settlePage(page, quietMs, maxMs);
  const go = async (p, opts = {}) => {
    const u = new URL(p, APP);
    if (u.origin !== new URL(APP).origin) throw new Error(`go(${p}) leaves the app's origin`);
    const r = await page.goto(u.href, { waitUntil: "load", ...opts });
    await settle();
    return r;
  };
  // screen(name, { path, expect, fn }): one screen behavior. Opens the screen (path defaults to the name) and settles, then fails when the page is
  // an error / login / no-permission page, shows no text, or lacks `expect` (a string that must be in the visible text, or a css selector given
  // as css=...). `fn(page)` may add its own checks and must return true. The name is screen:<name>, which check-runtime wants for every screen.
  const screen = (name, opts = {}) => check(`screen:${name}`, async () => {
    const r = await go(opts.path || name);
    if (!r || !r.ok()) throw new Error(`the screen answered ${r ? r.status() : "nothing"}`);
    const rel = new URL(page.url()).pathname.replace(BASE, "");
    if (ERROR_PATH.test(rel)) throw new Error(`the app answered with an error page (${rel})`);
    if (PERMISSION_PATH.test(rel)) throw new Error(`sent to a no-permission page (${rel})`);
    if (LOGIN_PATH.test(rel)) throw new Error(`sent to the login page (${rel}): the session is not signed in`);
    const text = (await page.locator("body").innerText().catch(() => "")).trim();
    if (!text) throw new Error("the screen shows no text");
    if (typeof opts.expect === "string") {
      const ok = opts.expect.startsWith("css=") ? await page.locator(opts.expect.slice(4)).first().isVisible().catch(() => false) : text.includes(opts.expect);
      if (!ok) throw new Error(`expected ${opts.expect} on the screen`);
    }
    return opts.fn ? (await opts.fn(page)) === true : true;
  }, opts.check);
  // A fixed sleep of a second or more in a check was about half of a run's time: count them, so check-runtime can say so.
  const slept = { ms: 0, long: 0 };
  const realWait = page.waitForTimeout.bind(page);
  page.waitForTimeout = async ms => { slept.ms += +ms || 0; if (ms >= 1000) slept.long++; return realWait(ms); };
  if (process.env.T2R_CHECKS && TRY_CSS !== null) results.checksSkipped = "a CSS trial runs the paired capture only";
  else if (process.env.T2R_CHECKS) {
    try {
      const mod = require(require("path").resolve(process.env.T2R_CHECKS));
      await (typeof mod === "function" ? mod : mod.default)({ check, page, ctx, changing, results, APP, ORIGIN, BASE, OUT, redact, go, settle, screen, observe });
      results.sleeps = { ms: slept.ms, long: slept.long };
    } catch (e) { results.behaviors.push({ name: "checks file", pass: false, error: redact(e && e.message || e).slice(0, 300) }); progress("checks file FAIL"); save(); }
  }
  if (process.env.T2R_VISUAL === "1") {
    try { await visualPass(chromium, ctx, ORIGIN, BASE); }
    catch (e) { writeVisual({ blocked: `visual capture stopped: ${redact(e && e.message || e).slice(0, 300)}` }); }
  }
}

// The wait a fixed sleep stood for: the network is idle, then no change to the page for `quietMs` (at most `maxMs`).
async function settlePage(page, quietMs = 300, maxMs = 2500) {
  await page.waitForLoadState("networkidle", { timeout: 8000 }).catch(() => {});
  await page.evaluate(({ quietMs, maxMs }) => new Promise(res => {
    let t, cap;
    const done = () => { mo.disconnect(); clearTimeout(t); clearTimeout(cap); res(); };
    // a chart that keeps animating (svg / canvas) is not the page still loading
    const inChart = n => { const el = n && (n.nodeType === 1 ? n : n.parentElement); return !!(el && el.closest && el.closest("svg,canvas")); };
    const mo = new MutationObserver(list => { if (list.every(r => inChart(r.target))) return; clearTimeout(t); t = setTimeout(done, quietMs); });
    mo.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
    t = setTimeout(done, quietMs); cap = setTimeout(done, maxMs);
  }), { quietMs, maxMs }).catch(() => {});
}

// The browser is visible: with no test account, the user signs in by hand. Polls every 2 s until isSignedOut() turns false, for at most
// T2R_LOGIN_WAIT seconds (default 300). Returns true once signed in. The session then stays in the run's profile: never sign out.
function loginWait() {
  const s = Number(process.env.T2R_LOGIN_WAIT);
  return Number.isFinite(s) && s >= 0 ? s : 300;
}
async function waitForManualSignIn(page, isSignedOut, label) {
  const until = Date.now() + loginWait() * 1000;
  progress(`waiting up to ${loginWait()} s for the user to sign in to ${label} in the browser window`);
  console.error(`drive.js: sign in to ${label} in the browser window that opened; the test goes on by itself (${loginWait()} s at most)`);
  while (Date.now() < until) {
    await page.waitForTimeout(2000);
    if (!(await isSignedOut().catch(() => true))) {
      await settlePage(page).catch(() => {});
      (results.manualSignIn = results.manualSignIn || []).push(label);
      progress(`signed in to ${label} by hand`);
      return true;
    }
  }
  return !(await isSignedOut().catch(() => true));
}

// How long one sign-in may take: the server call (a Reactive Login screen calls User_Login before it redirects) and then the start page.
// On a remote environment that can take longer than a short quiet period, and a sign-in still under way must not be judged failed. A rejected sign-in does not wait this long: it ends when its requests are answered (below).
const SIGN_IN_MS = 20000;

// Runs `act` (Enter, or a click on the sign-in button) and waits for what it started: until the password field is gone, or until every
// request the submit started is answered and the page has settled with the field still there (rejected, or nothing was submitted), at
// most SIGN_IN_MS. `waitForLoadState("networkidle")` cannot tell: it returns at once on a page that was idle before. `sent` counts the
// submit only: a navigation of the page itself (a Traditional form post), or a request that is not a GET and carries the password the
// field holds (a Reactive login's server action, as typed, JSON-escaped or form-encoded). Any other request the page makes meanwhile (a
// data action, a log batch, a beacon) is no submit, so an ignored Enter is still followed by the button. The bodies are only compared,
// never kept or printed. With no password in the field, any request that is not a GET counts, as before.
async function awaitSignIn(page, pw, act) {
  let sent = 0, open = 0, typed = "";
  try { typed = await pw.first().inputValue({ timeout: 1000 }); } catch { /* no field value: count as before */ }
  const forms = typed ? [typed, JSON.stringify(typed).slice(1, -1), encodeURIComponent(typed), new URLSearchParams({ p: typed }).toString().slice(2)] : [];
  const carries = r => { try { const b = r.postData() || ""; return forms.some(f => b.includes(f)); } catch { return false; } };
  const submit = r => (r.isNavigationRequest() && r.frame() === page.mainFrame()) || (r.method() !== "GET" && (!forms.length || carries(r)));
  const onRequest = r => { open++; if (submit(r)) sent++; };
  const onDone = () => { open = Math.max(0, open - 1); };
  const hooks = [["request", onRequest], ["requestfinished", onDone], ["requestfailed", onDone]];
  for (const [e, h] of hooks) page.on(e, h);
  const gone = async () => { try { return !(await pw.count()); } catch { return false; } };   // mid-navigation: look again
  try {
    await act();
    const end = Date.now() + SIGN_IN_MS;
    while (Date.now() < end) {
      if (await gone()) return { sent, gone: true };
      if (!open) {
        await settlePage(page, 500, 3000);                 // a request the submit starts is seen within this quiet time
        if (await gone()) return { sent, gone: true };
        if (!open) return { sent, gone: false };
      }
      await new Promise(r => setTimeout(r, 200));
    }
    return { sent, gone: await gone() };
  } finally { for (const [e, h] of hooks) page.off(e, h); }
}

// Submits a filled sign-in form with Enter; when Enter sent nothing and the password field is still there, with the button. True when
// the button was needed. An Enter that was sent and answered with the form still showing is not repeated with the button: that would be
// a second sign-in with the same account, and the caller reports the form that is still there.
async function submitCredentials(page, pw) {
  const viaEnter = await awaitSignIn(page, pw, () => page.keyboard.press("Enter"));
  if (viaEnter.gone || viaEnter.sent) return false;
  const btn = page.getByRole("button", { name: /log ?in|sign ?in|submit|continue/i }).first();
  if (await btn.count()) await awaitSignIn(page, pw, () => btn.click({ timeout: 5000 }).catch(() => {}));
  return true;
}

// ------------------------------------------------------------------ paired visual capture (T2R_VISUAL=1)
const VIEWPORTS = [{ width: 1920, height: 1080 }, { width: 1366, height: 768 }];
const FIELD_TAGS = new Set(["input", "select", "textarea"]);
const MEANINGFUL = new Set(["input", "select", "textarea", "button", "a", "label", "h1", "h2", "h3", "h4", "img"]);
const SIZED = new Set(["input", "select", "textarea", "button"]);
const OVERLAP_MIN = 0.2;                                   // share of a label's text lying over the typed text of its input
// The visual tolerance (reference/ui-fidelity.md → "Tolerance"): a box or font-size difference inside it is no difference, so no flag,
// no `parity` finding and no fix. A box differs when its width is off by more than max(widthPx, ratio × the Traditional width), or its
// height by more than max(heightPx, ratio × the Traditional height); a font size when it is off by more than fontPx. A gap between two
// neighbouring elements differs when it is off by more than max(gapPx, ratio × the Traditional gap); two elements that line up in
// Traditional (left edges, or middles in a row) are out of line when they are more than alignPx apart in Reactive. A screenshot pair
// looks different when more than lookShare of its cells differ (lookScore). The user can set any of them in ~/.t2r/runtime.json
// as "visualTolerance": {...}; a value that is not a number in range keeps the default.
const TOLERANCE_DEFAULT = Object.freeze({ widthPx: 16, heightPx: 8, ratio: 0.25, fontPx: 1, gapPx: 12, alignPx: 6, lookShare: 0.04, popupPx: 40 });
const TOLERANCE_RANGE = { widthPx: [0, 400], heightPx: [0, 400], ratio: [0, 1], fontPx: [0, 20], gapPx: [0, 200], alignPx: [0, 200], lookShare: [0, 1],
                          popupPx: [0, 800] };
function loadTolerance(cfg) {
  const given = cfg && typeof cfg === "object" && cfg.visualTolerance && typeof cfg.visualTolerance === "object" ? cfg.visualTolerance : {};
  const t = { ...TOLERANCE_DEFAULT };
  for (const [k, [lo, hi]] of Object.entries(TOLERANCE_RANGE))
    if (typeof given[k] === "number" && Number.isFinite(given[k]) && given[k] >= lo && given[k] <= hi) t[k] = given[k];
  return Object.freeze(t);
}
// The user's settings file: ~/.t2r/runtime.json whatever agent runs the skill, else ~/.claude/t2r-runtime.json, where it used to be
// (run_paths.runtime_config).
function runtimeConfigPath() {
  const path = require("path"), home = require("os").homedir();
  const neu = path.join(home, ".t2r", "runtime.json"), old = path.join(home, ".claude", "t2r-runtime.json");
  return !fs.existsSync(neu) && fs.existsSync(old) ? old : neu;
}
function readRuntimeConfig() {
  try { return JSON.parse(fs.readFileSync(runtimeConfigPath(), "utf8")); }
  catch { return null; }
}
const TOLERANCE = loadTolerance(readRuntimeConfig());
// Messages a triggered state shows: validation messages next to inputs, and feedback messages (the toast after an action or a sign-in).
const MSG = {
  validation: ".ValidationMessage,.validation-message,span.ErrorMessage,.Validation_Message",
  feedback: '.Feedback_Message_Error,.Feedback_Message_Success,.Feedback_Message_Warning,.Feedback_Message_Info,.feedback-message,' +
            '.Feedback_AjaxWait_Error,[role="alert"],.Login_ErrorMessage,.login-error,.alert-error,.alert-danger,.alert'
};
const FRAMES = 5, FRAME_SPAN = 600;                        // the frame sequence after a triggered state
const MOVE_MIN = 4, FADE_MIN = 0.2;                        // px of movement / opacity change that count as an animation
// What the validation trigger never clicks: a control that deletes, leaves or resets.
const NO_TRIGGER = "\\b(delete|remove|cancel|back|close|logout|log out|sign out|reset|clear|discard)\\b";
// While a triggered state runs, every request that is not a GET (a form post, a server action) is aborted: nothing is saved.
let BLOCK_WRITES = false, blockedWrites = 0;
function writeBlocked(route) {
  if (!BLOCK_WRITES || route.request().method() === "GET") return false;
  blockedWrites++;
  return true;
}
// A made-up password for the failed sign-in: never derived from the real one, and never equal to it.
function wrongPassword(real) {
  let w;
  do { w = "t2r-wrong-" + crypto.randomBytes(6).toString("hex"); } while (w === real);
  return w;
}
// How much the messages move or fade across a frame sequence ([{items: [{key, rect, opacity}]}]).
function motion(frames) {
  const seen = new Map();
  let shift = 0, fade = 0;
  for (const f of frames || []) for (const it of f.items || []) {
    const p = seen.get(it.key);
    if (p) {
      shift = Math.max(shift, Math.abs(it.rect.x - p.rect.x), Math.abs(it.rect.y - p.rect.y));
      fade = Math.max(fade, Math.abs((it.opacity ?? 1) - (p.opacity ?? 1)));
    } else seen.set(it.key, it);
  }
  return { moved: shift >= MOVE_MIN || fade >= FADE_MIN, shift: Math.round(shift), fade: Math.round(fade * 100) / 100 };
}
// `animation` when one app animates its message (slides, fades) and the other shows it still, or not at all.
function animationFlag(tFrames, rFrames) {
  if (!(tFrames && tFrames.length && rFrames && rFrames.length)) return null;
  const t = motion(tFrames), r = motion(rFrames);
  if (t.moved === r.moved) return null;
  return { kind: "animation", traditional: t, reactive: r,
           detail: t.moved ? "the Traditional message animates (moves or fades in) and the Reactive one does not" : "the Reactive message animates and the Traditional one does not" };
}
// `validation` (a different number of validation messages) and `feedback` (a feedback message missing, extra, with other text, or
// placed elsewhere) between the two snapshots of one triggered state.
function messageFlags(trad, react) {
  const flags = [];
  const of = (s, k) => (s.messages || []).filter(m => m.kind === k);
  const tv = of(trad, "validation"), rv = of(react, "validation");
  if (tv.length !== rv.length && (tv.length || rv.length))
    flags.push({ kind: "validation", key: "validation", traditional: { count: tv.length, texts: tv.map(m => m.text).slice(0, 5) },
                 reactive: { count: rv.length, texts: rv.map(m => m.text).slice(0, 5) } });
  const tf = of(trad, "feedback"), rf = of(react, "feedback");
  tf.forEach((m, i) => {
    const r = rf.find(x => norm(x.text) === norm(m.text)) || rf[i];
    if (!r) { flags.push({ kind: "feedback", key: `feedback:${i}`, issue: "missing", traditional: m }); return; }
    if (norm(r.text) !== norm(m.text)) flags.push({ kind: "feedback", key: `feedback:${i}`, issue: "text", traditional: m.text, reactive: r.text });
    const dx = Math.abs(r.rect.x - m.rect.x), dy = Math.abs(r.rect.y - m.rect.y);
    if (dy > Math.max(16, 0.5 * m.rect.h) || dx > 32)
      flags.push({ kind: "feedback", key: `feedback:${i}`, issue: "position", traditional: m.rect, reactive: r.rect });
  });
  if (!tf.length && rf.length) flags.push({ kind: "feedback", key: "feedback:extra", issue: "extra", reactive: rf[0] });
  return flags;
}
const writeVisual = obj => {
  fs.mkdirSync(`${OUT}/visual`, { recursive: true });
  fs.writeFileSync(`${OUT}/visual/visual-diff.json`, redactJSON(obj));
};
// The Traditional URL: runtime-target.json "traditionalUrl", else TRAD_URL, else --trad-url <url>.
function tradUrl(argv = process.argv, env = process.env, target = readTarget()) {
  const saved = trustedTraditionalUrl(target);
  if (saved) return saved;
  if (env.TRAD_URL) return env.TRAD_URL;
  const i = argv.indexOf("--trad-url");
  return i >= 0 && argv[i + 1] ? argv[i + 1] : null;
}
// An OutSystems widget id ends in the widget's name: wt12_wtMainContent_wtInput_Name (Traditional), b3-Input_Name (Reactive).
function idKey(id) {
  const k = String(id || "").split(/_wt|-/).pop().replace(/^wt/, "");
  return /^[A-Za-z][\w]*$/.test(k) ? k.toLowerCase() : "";
}
function nameKey(name) {
  const k = String(name || "").split("$").pop().replace(/^wt/, "");
  return /^[A-Za-z][\w]*$/.test(k) ? k.toLowerCase() : "";
}
function kindOf(e) {
  const r = (e.role || "").toLowerCase();
  if (FIELD_TAGS.has(e.tag) || ["textbox", "combobox", "listbox"].includes(r)) return "field";
  if (e.tag === "a" || e.tag === "button" || ["button", "link", "menuitem", "tab"].includes(r)) return "action";
  if (/^h[1-4]$/.test(e.tag) || r === "heading") return "heading";
  return e.tag;
}
const norm = s => String(s || "").trim().replace(/\s+/g, " ").toLowerCase();
// The keys two elements can be matched on, strongest first: widget id, input name, visible text with its kind.
function elementKeys(e) {
  const keys = [];
  const i = idKey(e.id), n = nameKey(e.name), t = norm(e.text);
  if (i) keys.push(`id:${i}`);
  if (n) keys.push(`name:${n}`);
  if (t) keys.push(`text:${kindOf(e)}:${t}`);
  return keys;
}
// Greedy one-to-one match: each Traditional element takes the first unused Reactive element sharing its strongest key.
function matchElements(trad, react) {
  const byKey = new Map();
  react.forEach((e, j) => elementKeys(e).forEach(k => { if (!byKey.has(k)) byKey.set(k, []); byKey.get(k).push(j); }));
  const used = new Set(), pairs = [], unmatched = [];
  trad.forEach((e, i) => {
    for (const k of elementKeys(e)) {
      const j = (byKey.get(k) || []).find(x => !used.has(x));
      if (j !== undefined) { used.add(j); pairs.push({ t: i, r: j, key: k }); return; }
    }
    unmatched.push(i);
  });
  return { pairs, unmatched };
}
const px = v => { const n = parseFloat(v); return Number.isFinite(n) ? n : null; };
const DEVICE = /\b(tablet|phone)\b/i, SIZE_CLASS = /\bdesktop-(small|big|hd)\b/i, DETECTED = /\b(desktop|tablet|phone)\b/i;
// Whether the page shows its navigation as a menu toggle (hamburger) instead of the links, or the body carries a device class.
function layoutMode(snap) {
  const body = String(snap.bodyClass || "");
  return { menuToggle: !!snap.menuToggleVisible, navLinks: snap.navLinks || 0, device: (body.match(DEVICE) || [""])[0].toLowerCase(),
           size: (body.match(SIZE_CLASS) || [""])[0].toLowerCase(), detected: DETECTED.test(body) };
}
// Spacing and alignment, which no size check sees (gutters or a label column off on a form would otherwise go unflagged).
// Each matched element is compared with its nearest matched neighbour below it in the same column and to its right in the same row,
// in Traditional; the same pair is then measured in Reactive. Relative positions only: a whole page shifted by a taller header moves
// both elements and flags nothing. `alignment`: lined up in Traditional (left edges in a column, middles in a row, within 2 px), more
// than alignPx apart in Reactive. `spacing`: the gap between them differs by more than max(gapPx, ratio × the Traditional gap).
const LINED = new Set(["input", "select", "textarea", "button", "label", "h1", "h2", "h3", "h4", "img", "a"]);
const GEOMETRY_MAX = 12, GEOMETRY_ELEMENTS = 200, NEIGHBOUR_PX = 300;
function geometryFlags(T, R, pairs, tol) {
  const ps = pairs.filter(p => T[p.t].visible && R[p.r].visible && LINED.has(T[p.t].tag) && T[p.t].rect.w > 0 && T[p.t].rect.h > 0
                               && R[p.r].rect.w > 0 && R[p.r].rect.h > 0).slice(0, GEOMETRY_ELEMENTS);
  const overlap = (a0, a1, b0, b1) => Math.max(0, Math.min(a1, b1) - Math.max(a0, b0));
  const flags = [], seen = new Set();
  const add = f => { if (flags.length < GEOMETRY_MAX && !seen.has(f.kind + f.key)) { seen.add(f.kind + f.key); flags.push(f); } };
  for (const a of ps) {
    const ta = T[a.t].rect;
    let below = null, right = null;
    for (const b of ps) {
      if (b === a) continue;
      const tb = T[b.t].rect;
      const gapY = tb.y - (ta.y + ta.h), gapX = tb.x - (ta.x + ta.w);
      if (gapY >= -2 && gapY <= NEIGHBOUR_PX && overlap(ta.x, ta.x + ta.w, tb.x, tb.x + tb.w) > 0.5 * Math.min(ta.w, tb.w)
          && (!below || gapY < below.gap)) below = { b, gap: gapY };
      if (gapX >= -2 && gapX <= NEIGHBOUR_PX && overlap(ta.y, ta.y + ta.h, tb.y, tb.y + tb.h) > 0.5 * Math.min(ta.h, tb.h)
          && (!right || gapX < right.gap)) right = { b, gap: gapX };
    }
    const ra = R[a.r].rect;
    if (below) {
      const tb = T[below.b.t].rect, rb = R[below.b.r].rect, key = `${a.key}|${below.b.key}`;
      const tLeft = tb.x - ta.x, rLeft = rb.x - ra.x;
      if (Math.abs(tLeft) <= 2 && Math.abs(rLeft) > tol.alignPx)
        add({ kind: "alignment", key, edge: "left", traditional: tLeft, reactive: rLeft });
      const rGap = rb.y - (ra.y + ra.h);
      if (Math.abs(rGap - below.gap) > Math.max(tol.gapPx, tol.ratio * Math.abs(below.gap)))
        add({ kind: "spacing", key, axis: "vertical", traditional: below.gap, reactive: rGap });
    }
    if (right) {
      const tb = T[right.b.t].rect, rb = R[right.b.r].rect, key = `${a.key}|${right.b.key}`;
      const mid = r => r.y + r.h / 2;
      const tMid = mid(tb) - mid(ta), rMid = mid(rb) - mid(ra);
      if (Math.abs(tMid) <= 2 && Math.abs(rMid) > tol.alignPx)
        add({ kind: "alignment", key, edge: "middle", traditional: Math.round(tMid), reactive: Math.round(rMid) });
      const rGap = rb.x - (ra.x + ra.w);
      if (Math.abs(rGap - right.gap) > Math.max(tol.gapPx, tol.ratio * Math.abs(right.gap)))
        add({ kind: "spacing", key, axis: "horizontal", traditional: right.gap, reactive: rGap });
    }
  }
  return flags;
}
// The flags of one Traditional / Reactive pair of snapshots (same screen, viewport and state).
function diffSnapshots(trad, react, opts = {}) {
  const flags = [], compared = [];
  const tol = opts.tolerance || TOLERANCE;
  const T = trad.elements || [], R = react.elements || [];
  const { pairs, unmatched } = matchElements(T, R);
  // a Traditional text box drawn as a Reactive input it did not match on keys is a `control` flag, not also a `missing` one
  const controls = controlFlags(T, R, pairs, unmatched, tol), redrawn = new Set(controls.map(f => f.key));
  for (const i of unmatched) {
    const e = T[i], key = elementKeys(e)[0];
    if (e.visible && key && MEANINGFUL.has(e.tag) && !redrawn.has(key)) flags.push({ kind: "missing", key, traditional: { tag: e.tag, text: e.text, rect: e.rect } });
  }
  for (const { t, r, key } of pairs) {
    const a = T[t], b = R[r];
    if (a.visible && !b.visible) { flags.push({ kind: "hidden", key, traditional: { rect: a.rect }, reactive: { rect: b.rect, style: b.style } }); continue; }
    if (!a.visible || !b.visible) continue;
    const dw = b.rect.w - a.rect.w, dh = b.rect.h - a.rect.h;
    const fa = px(a.style && a.style.fontSize), fb = px(b.style && b.style.fontSize);
    if (compared.length < 60) compared.push({ key, traditional: { rect: a.rect, style: a.style }, reactive: { rect: b.rect, style: b.style } });
    if (SIZED.has(a.tag) && (Math.abs(dw) > Math.max(tol.widthPx, tol.ratio * a.rect.w) || Math.abs(dh) > Math.max(tol.heightPx, tol.ratio * a.rect.h)))
      flags.push({ kind: "size", key, traditional: { w: a.rect.w, h: a.rect.h }, reactive: { w: b.rect.w, h: b.rect.h } });
    if (fa !== null && fb !== null && Math.abs(fa - fb) > tol.fontPx && (SIZED.has(a.tag) || ["label", "a", "h1", "h2", "h3", "h4"].includes(a.tag)))
      flags.push({ kind: "font-size", key, traditional: a.style.fontSize, reactive: b.style.fontSize });
  }
  flags.push(...geometryFlags(T, R, pairs, tol));
  flags.push(...controls);
  const lt = layoutMode(trad), lr = layoutMode(react);
  // a desktop size class (desktop-small, -big, -hd) other than Traditional's restyles the page too; compared only when the Traditional page classifies the device
  if ((!lt.menuToggle && lr.menuToggle) || (lt.navLinks > 0 && lr.navLinks === 0) || (lr.device && lr.device !== lt.device) || (lt.detected && lr.size !== lt.size))
    flags.push({ kind: "layout-mode", traditional: lt, reactive: lr,
                 detail: "the Reactive page switched layout (navigation collapsed into a menu toggle, a tablet/phone device class, or another desktop size class) where the Traditional page did not" });
  // a label over the value, per field and phase (focused, blurred), where the Traditional label of that field and phase is not
  const ph = o => `${o.key}|${o.phase || "focused"}`;
  const ot = new Map((trad.overlaps || []).map(o => [ph(o), o])), or_ = react.overlaps || [];
  for (const o of or_) {
    const t = ot.get(ph(o));
    if (o.ratio >= OVERLAP_MIN && !(t && t.ratio >= OVERLAP_MIN))
      flags.push({ kind: "overlap", key: o.key, phase: o.phase || "focused", label: o.label, ratio: o.ratio, traditionalRatio: t ? t.ratio : null });
  }
  if (opts.open) flags.push(...popupFlags(trad, react, opts.open, tol));
  if (trad.messages || react.messages) flags.push(...messageFlags(trad, react));
  const anim = animationFlag(trad.frames, react.frames);
  if (anim) flags.push(anim);
  return { flags, matched: pairs.length, unmatched: unmatched.length, compared };
}
// A field drawn as another control (`control`): a Traditional multi-line text box shown as a single-line input in Reactive, or a select
// shown as an input. Traditional Web draws an Input bound to a long Text as a textarea; a Reactive Input is always one line, so the
// converter's Input loses the lines (seen in every run of two apps). Matched pairs, and an unmatched Traditional textarea with an
// unmatched Reactive text input at about the same place (an anonymous Traditional input has no id or name to match on).
const singleLine = e => e.tag === "input" && /^(|text|search|email|tel|url)$/i.test(e.type || "");
function controlFlags(T, R, pairs, unmatched, tol) {
  const flags = [], usedR = new Set(pairs.map(p => p.r));
  const flag = (a, b, key) => ({ kind: "control", key, traditional: { tag: a.tag, rect: a.rect }, reactive: { tag: b.tag, type: b.type || "", rect: b.rect },
    detail: a.tag === "textarea" ? "a multi-line text box in Traditional is a single-line input in Reactive: replace the Input with a Text Area "
      + "(conversion-residuals.md, Multi-line text box shown as one line)" : `a ${a.tag} in Traditional is a ${b.tag} in Reactive` });
  for (const { t, r, key } of pairs) {
    const a = T[t], b = R[r];
    if (!a.visible || !b.visible) continue;
    if ((a.tag === "textarea" && singleLine(b)) || (a.tag === "select" && singleLine(b))) flags.push(flag(a, b, key));
  }
  for (const i of unmatched) {
    const a = T[i];
    if (a.tag !== "textarea" || !a.visible) continue;
    const j = R.findIndex((b, k) => !usedR.has(k) && b.visible && singleLine(b) &&
      Math.abs(b.rect.x - a.rect.x) <= tol.popupPx && Math.abs(b.rect.y - a.rect.y) <= 2 * tol.popupPx);
    if (j < 0) continue;
    usedR.add(j);
    flags.push(flag(a, R[j], elementKeys(a)[0] || `textarea@${Math.round(a.rect.x)},${Math.round(a.rect.y)}`));
  }
  return flags;
}
// What an opener did on each side (openedAs: popup, page or none), and where the popup sits. `popup-vs-page`: the two sides opened it
// differently (a Traditional popup the Reactive link opens as a page, or one it does not open at all); `popup-geometry`: both opened a
// popup, and its centre or size differs by more than max(popupPx, ratio x the Traditional size).
function popupFlags(trad, react, open, tol) {
  const ta = trad.openedAs, ra = react.openedAs;
  if (ta && ta !== "none" && ra !== ta) return [{ kind: "popup-vs-page", open, traditional: ta, reactive: ra || "none" }];
  const a = trad.dialog, b = react.dialog;
  if (ta !== "popup" || ra !== "popup" || !a || !b) return [];
  const mid = r => [r.x + r.w / 2, r.y + r.h / 2], [ax, ay] = mid(a), [bx, by] = mid(b);
  const off = (d, size) => Math.abs(d) > Math.max(tol.popupPx, tol.ratio * size);
  if (off(bx - ax, a.w) || off(by - ay, a.h) || off(b.w - a.w, a.w) || off(b.h - a.h, a.h))
    return [{ kind: "popup-geometry", open, traditional: a, reactive: b }];
  return [];
}
// Runs in the page (Playwright serialises it): the elements worth comparing, with box and computed style, and the layout signals.
function pageSnapshot({ max, msg }) {
  const shown = (r, c) => r.width > 0 && r.height > 0 && c.visibility !== "hidden" && c.display !== "none" && c.opacity !== "0";
  const isShown = el => { const r = el.getBoundingClientRect(); return shown(r, getComputedStyle(el)); };
  const out = [];
  for (const el of document.querySelectorAll("input,select,textarea,button,a,label,h1,h2,h3,h4,img,nav,header,table,[role],[id]")) {
    if (out.length >= max) break;
    const tag = el.tagName.toLowerCase();
    if (tag === "input" && /^hidden$/i.test(el.type)) continue;
    const r = el.getBoundingClientRect(), c = getComputedStyle(el);
    const field = ["input", "select", "textarea"].includes(tag);
    // A radio button or check box carries the text of its label: a Reactive radio group renames its inputs, so the widget id and name
    // do not match the Traditional ones (otherwise every radio of a form can be flagged "missing" while they are all there).
    const choice = tag === "input" && /^(radio|checkbox)$/i.test(el.type || "");
    const own = choice ? ((el.labels && el.labels[0] && el.labels[0].innerText) || (el.closest("label") && el.closest("label").innerText)
                          || (el.nextElementSibling && el.nextElementSibling.innerText) || "") : "";
    const text = field ? (el.getAttribute("aria-label") || own || "") : (el.innerText || el.getAttribute("aria-label") || el.getAttribute("alt") || "");
    if (tag === "div" && !el.id) continue;
    out.push({ tag, id: el.id || "", name: el.getAttribute("name") || "", type: el.getAttribute("type") || "", role: el.getAttribute("role") || "",
               text: text.trim().replace(/\s+/g, " ").slice(0, 80), visible: shown(r, c),
               rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) },
               style: { display: c.display, position: c.position, fontSize: c.fontSize, height: c.height, width: c.width, visibility: c.visibility, overflow: c.overflow } });
  }
  const toggles = document.querySelectorAll('.menu-icon,.app-menu-icon,.hamburger,[class*="menu-toggle"],[aria-label*="menu" i],button[aria-controls*="menu" i]');
  const navLinks = [...document.querySelectorAll("header a, nav a, .header a, .app-menu a, .Menu a, .menu a")].filter(isShown).length;
  const dialogs = [...document.querySelectorAll('[role="dialog"],dialog[open],.popup-dialog,.os-internal-Popup,.ui-dialog,.osui-popup')].filter(isShown);
  return { url: location.href, bodyClass: document.body ? String(document.body.className).slice(0, 200) : "",
           menuToggleVisible: [...toggles].some(isShown), navLinks,
           dialogs: dialogs.length, dialog: dialogRect(dialogs),
           iframes: [...document.querySelectorAll("iframe")].filter(isShown).length, elements: out, messages: pageMessages(msg, isShown) };
  // the largest dialog shown: where a popup sits and how big it is (a popup opened at the top of the page, or a third of its size, is no
  // match for a centred one, and no element check sees it)
  function dialogRect(list) {
    const rs = list.map(el => el.getBoundingClientRect()).sort((a, b) => b.width * b.height - a.width * a.height);
    return rs.length ? { x: Math.round(rs[0].x), y: Math.round(rs[0].y), w: Math.round(rs[0].width), h: Math.round(rs[0].height),
                         vw: window.innerWidth, vh: window.innerHeight } : null;
  }
  function pageMessages(sel, vis) {
    const found = [];
    for (const kind of Object.keys(sel)) {
      const els = [...document.querySelectorAll(sel[kind])].filter(vis);
      for (const el of els) {
        if (els.some(o => o !== el && o.contains(el)) || !(el.innerText || "").trim() || found.length >= 20) continue;
        const r = el.getBoundingClientRect();
        found.push({ kind, text: el.innerText.trim().replace(/\s+/g, " ").slice(0, 120), cls: String(el.className).slice(0, 80),
                     rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } });
      }
    }
    return found;
  }
}
// Runs in the page: the message elements of one frame, shown or still fading in (opacity 0 counts, display none does not).
function messageFrame(sel) {
  const items = [];
  for (const kind of Object.keys(sel)) {
    [...document.querySelectorAll(sel[kind])].forEach((el, i) => {
      const r = el.getBoundingClientRect(), c = getComputedStyle(el);
      if (c.display === "none" || !(r.width > 0 && r.height > 0) || items.length >= 20) return;
      items.push({ key: `${kind}:${i}`, rect: { x: Math.round(r.x), y: Math.round(r.y) }, opacity: parseFloat(c.opacity), transform: c.transform });
    });
  }
  return items;
}
// Runs in the page: marks the primary button next to the first empty required input (data-t2r-submit), or says why there is none.
function markSubmit(noTrigger) {
  const skip = new RegExp(noTrigger, "i");
  const vis = el => { const r = el.getBoundingClientRect(), c = getComputedStyle(el); return r.width > 0 && r.height > 0 && c.visibility !== "hidden" && c.display !== "none"; };
  const req = [...document.querySelectorAll('input[required],select[required],textarea[required],[aria-required="true"],input.Mandatory,select.Mandatory,textarea.Mandatory,input.mandatory')]
    .filter(e => vis(e) && !e.disabled && !e.readOnly && !/^(hidden|checkbox|radio|file)$/i.test(e.type || ""));
  if (!req.length) return { skip: "no required input" };
  const empty = req.filter(e => !String(e.value || "").trim() || (e.tagName === "SELECT" && e.selectedIndex <= 0));
  if (!empty.length) return { skip: "every required input already has a value" };
  const label = b => String(b.innerText || b.value || b.getAttribute("aria-label") || "").trim();
  for (let scope = empty[0].parentElement; scope; scope = scope.parentElement) {
    const bs = [...scope.querySelectorAll('button,input[type="submit"],input[type="button"],a.Button,a.btn')]
      .filter(b => vis(b) && !b.disabled && label(b) && !skip.test(label(b)));
    if (!bs.length) continue;
    const b = bs.find(x => /primary|Is_Default/i.test(String(x.className))) || bs.find(x => x.type === "submit") || bs[0];
    b.setAttribute("data-t2r-submit", "1");
    return { required: req.length, empty: empty.length, button: label(b).slice(0, 40) };
  }
  return { skip: "no button next to the required inputs" };
}
// Runs in the page on one input: how much of the visible label nearest to it lies over its text area.
// How much of the label next to an input lies over the input's value: the share of the label's text (its glyph band, as tall as its font)
// over the value's text (one line as tall as the input's font, as wide as the value, centred in an input's content box, at the top of a
// textarea's). Text against text, not box against box: a label above a padded input is no overlap, though its box reaches the padding.
// { label, ratio } of the label that overlaps most, or null (no value or no visible label).
function labelOverlap(el) {
  const r = el.getBoundingClientRect(), c = getComputedStyle(el);
  const p = k => parseFloat(c[k]) || 0;
  const content = { x: r.x + p("paddingLeft") + p("borderLeftWidth"), y: r.y + p("paddingTop") + p("borderTopWidth"),
                    w: r.width - p("paddingLeft") - p("paddingRight") - p("borderLeftWidth") - p("borderRightWidth"),
                    h: r.height - p("paddingTop") - p("paddingBottom") - p("borderTopWidth") - p("borderBottomWidth") };
  const value = el.type === "password" ? "\u2022".repeat((el.value || "").length) : String(el.value || "").split("\n")[0];
  if (!value) return null;
  const fs = p("fontSize") || 14, ctx = document.createElement("canvas").getContext("2d");
  ctx.font = c.font || `${fs}px ${c.fontFamily}`;
  const lh = parseFloat(c.lineHeight) || fs * 1.2;
  const box = { x: content.x, w: Math.min(content.w, ctx.measureText(value).width), h: fs,
                y: el.tagName === "TEXTAREA" ? content.y + Math.max(0, (lh - fs) / 2) : content.y + (content.h - fs) / 2 };
  const cands = new Set(el.labels ? [...el.labels] : []);
  for (const id of (el.getAttribute("aria-labelledby") || "").split(/\s+/)) { const x = id && document.getElementById(id); if (x) cands.add(x); }
  const scope = (el.parentElement && el.parentElement.parentElement) || el.parentElement;
  if (scope) for (const x of scope.querySelectorAll('label,[class*="label" i],[class*="placeholder" i]')) if (x !== el && !x.contains(el)) cands.add(x);
  let best = null;
  for (const l of cands) {
    const lc = getComputedStyle(l), txt = (l.innerText || "").trim(), rg = document.createRange();
    rg.selectNodeContents(l);
    const tr = rg.getBoundingClientRect(), lfs = parseFloat(lc.fontSize) || 12;
    if (!txt || !(tr.width > 0 && tr.height > 0) || lc.visibility === "hidden" || lc.display === "none" || lc.opacity === "0") continue;
    const lr = { x: tr.x, y: tr.y + Math.max(0, (tr.height - lfs) / 2), width: tr.width, height: Math.min(tr.height, lfs) };
    const ix = Math.max(0, Math.min(box.x + box.w, lr.x + lr.width) - Math.max(box.x, lr.x));
    const iy = Math.max(0, Math.min(box.y + box.h, lr.y + lr.height) - Math.max(box.y, lr.y));
    const ratio = Math.round((ix * iy) / Math.max(1, lr.width * lr.height) * 100) / 100;
    if (!best || ratio > best.ratio) best = { label: txt.slice(0, 60), ratio };
  }
  return best;
}
// How different two screenshots look, from two grey images of the same width (0-255 per pixel, rows of `w`): the share of `cell` x `cell`
// cells whose mean difference is over `level`, a row only one image has counting as different, and up to 6 regions (fractions of the
// width and height) where the differing cells gather. Pure: tested in node, and run in a page by compareShots. The measurements see
// boxes, fonts and positions; this sees what they do not (a second arrow on a dropdown, a border, an icon, a background, a radio's ring).
function lookScore({ a, b, w, ha, hb, cell = 8, level = 24 }) {
  const h = Math.max(ha, hb), cols = Math.ceil(w / cell), rows = Math.ceil(h / cell);
  const GX = 4, GY = 6, grid = new Array(GX * GY).fill(0), per = new Array(GX * GY).fill(0);
  const hit = [];
  let diff = 0;
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    let sum = 0, n = 0, extra = false;
    for (let y = r * cell; y < Math.min(h, (r + 1) * cell); y++) for (let x = c * cell; x < Math.min(w, (c + 1) * cell); x++) {
      if (y >= ha || y >= hb) { extra = true; continue; }
      sum += Math.abs(a[y * w + x] - b[y * w + x]); n++;
    }
    const g = Math.min(GY - 1, Math.floor((r / rows) * GY)) * GX + Math.min(GX - 1, Math.floor((c / cols) * GX));
    per[g]++;
    if (extra || (n && sum / n > level)) { diff++; grid[g]++; hit.push([c, r]); }
  }
  const regions = grid.map((d, g) => ({ g, share: per[g] ? d / per[g] : 0 })).filter(x => x.share >= 0.15)
    .sort((x, y) => y.share - x.share).slice(0, 6)
    .map(({ g, share }) => ({ left: (g % GX) / GX, top: Math.floor(g / GX) / GY, width: 1 / GX, height: 1 / GY, share: Math.round(share * 100) / 100 }));
  return { share: rows * cols ? Math.round((diff / (rows * cols)) * 1000) / 1000 : 0, regions, cells: hit, cell, rows, cols };
}
// Compares two screenshots in a scratch page (no app origin: two data: images on a canvas) and writes a side-by-side image, Traditional
// left and Reactive right, the differing cells tinted red on the Reactive side: one image per capture for the UI-fidelity analyst.
async function compareShots(page, aPath, bPath, outPath) {
  const A = fs.readFileSync(aPath).toString("base64"), B = fs.readFileSync(bPath).toString("base64");
  const r = await page.evaluate(async ({ A, B, src, W, PW, MAXH }) => {
    const score = new Function(`return (${src})`)();
    const load = s => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error("not an image")); i.src = "data:image/png;base64," + s; });
    const [ia, ib] = await Promise.all([load(A), load(B)]);
    const k = W / Math.max(ia.naturalWidth, ib.naturalWidth);
    const grey = img => {
      const h = Math.max(1, Math.round(img.naturalHeight * k)), c = document.createElement("canvas");
      c.width = W; c.height = h;
      const x = c.getContext("2d"); x.fillStyle = "#fff"; x.fillRect(0, 0, W, h); x.drawImage(img, 0, 0, Math.round(img.naturalWidth * k), h);
      const d = x.getImageData(0, 0, W, h).data, g = new Uint8Array(W * h);
      for (let i = 0; i < W * h; i++) g[i] = (d[4 * i] * 299 + d[4 * i + 1] * 587 + d[4 * i + 2] * 114) / 1000;
      return { g, h };
    };
    const ga = grey(ia), gb = grey(ib);
    const s = score({ a: ga.g, b: gb.g, w: W, ha: ga.h, hb: gb.h });
    const q = PW / Math.max(ia.naturalWidth, ib.naturalWidth), BAR = 28, GAP = 16;
    const ha = Math.min(MAXH, Math.round(ia.naturalHeight * q)), hb = Math.min(MAXH, Math.round(ib.naturalHeight * q));
    const c = document.createElement("canvas"); c.width = 2 * PW + GAP; c.height = BAR + Math.max(ha, hb);
    const x = c.getContext("2d");
    x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height);
    x.fillStyle = "#222"; x.font = "16px sans-serif";
    x.fillText("Traditional", 8, 19); x.fillText(`Reactive (red: differs, ${Math.round(s.share * 100)}% of the page)`, PW + GAP + 8, 19);
    x.drawImage(ia, 0, 0, ia.naturalWidth, ha / q, 0, BAR, Math.round(ia.naturalWidth * q), ha);
    x.drawImage(ib, 0, 0, ib.naturalWidth, hb / q, PW + GAP, BAR, Math.round(ib.naturalWidth * q), hb);
    x.fillStyle = "rgba(255,0,0,0.28)";
    const cq = (s.cell / W) * PW;
    for (const [cc, rr] of s.cells) if (BAR + rr * cq < c.height) x.fillRect(PW + GAP + cc * cq, BAR + rr * cq, cq, cq);
    return { share: s.share, regions: s.regions, png: c.toDataURL("image/png").split(",")[1] };
  }, { A, B, src: lookScore.toString(), W: 480, PW: 900, MAXH: 2400 });
  fs.writeFileSync(outPath, Buffer.from(r.png, "base64"));
  return { share: r.share, regions: r.regions, composite: outPath };
}
// Runs in every Reactive frame of a CSS trial (T2R_TRY_CSS): the trial CSS as the document's last stylesheet, kept last while the app
// adds its own, as a style-only block placed in the layout would be.
function injectCss(css) {
  const put = () => {
    const head = document.head || document.documentElement;
    if (!head) return;
    let s = document.getElementById("t2r-trial-css");
    if (!s) { s = document.createElement("style"); s.id = "t2r-trial-css"; s.textContent = css; }
    if (head.lastElementChild !== s) head.appendChild(s);
  };
  const start = () => { put(); new MutationObserver(put).observe(document.head || document.documentElement, { childList: true }); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
}
// Runs in the page: what decides how one element looks, for the UI-fidelity analyst to find the cause without anyone reading the theme
// by hand: its box, the computed value of each property, the stylesheet rules that match it and set one of them (selector, sheet,
// media, value and !important, in document order, ::before / ::after rules included), and what its ::before / ::after draw.
const PROBE_PROPS = ["width", "height", "margin-top", "margin-right", "margin-bottom", "margin-left", "padding-top", "padding-right",
                     "padding-bottom", "padding-left", "font-size", "line-height", "display", "position", "top", "left", "float",
                     "vertical-align", "box-sizing", "border-top-width", "border-bottom-width", "background-image", "appearance", "content"];
function probeElement({ selector, props }) {
  let el = null;
  try { el = document.querySelector(selector); } catch { return { selector, error: "not a valid selector" }; }
  if (!el) return { selector, found: false };
  const want = props, cs = getComputedStyle(el), r = el.getBoundingClientRect();
  const computed = {};
  for (const p of want) computed[p] = cs.getPropertyValue(p);
  const rules = [];
  const walk = (list, sheet, media) => {
    for (const rule of list) {
      if (rules.length >= 40) return;
      if (!rule.selectorText && rule.cssRules) { walk(rule.cssRules, sheet, rule.conditionText || media); continue; }
      if (!rule.selectorText || !rule.style) continue;
      const parts = rule.selectorText.split(",").map(x => x.trim());
      const hit = parts.find(p => { try { return el.matches(p.replace(/::?(?:before|after)\s*$/i, "") || "*"); } catch { return false; } });
      if (!hit) continue;
      const set = {};
      for (const p of want) { const v = rule.style.getPropertyValue(p); if (v) set[p] = v + (rule.style.getPropertyPriority(p) ? " !important" : ""); }
      if (Object.keys(set).length) rules.push({ selector: hit.slice(0, 200), sheet, ...(media ? { media } : {}), set });
    }
  };
  for (const sh of document.styleSheets) {
    const sheet = (sh.href || (sh.ownerNode && sh.ownerNode.id ? "#" + sh.ownerNode.id : "inline")).split("/").pop().slice(0, 80);
    try { walk(sh.cssRules, sheet, null); } catch { rules.push({ sheet, unreadable: true }); }
  }
  const pseudo = {};
  for (const p of ["::before", "::after"]) {
    const s = getComputedStyle(el, p);
    if (s.content && s.content !== "none" && s.content !== "normal")
      pseudo[p] = { content: s.content.slice(0, 40), width: s.width, height: s.height, border: s.borderTopWidth, backgroundImage: s.backgroundImage.slice(0, 80) };
  }
  return { selector, found: true, rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) },
           classes: String(el.className).slice(0, 200), inline: (el.getAttribute("style") || "").slice(0, 200), computed, rules, pseudo };
}
// The origin lock of a Reactive browser: the app's own origin, data: and about:.
function reactiveRouteOk(origin, url) {
  try { const p = new URL(url); return p.origin === origin || p.protocol === "data:" || p.protocol === "about:"; } catch { return false; }
}
// A screen captured signed out: the brief (visual-screens) marks a sign-in screen `signedOut`, because a browser that signed in is sent on
// from it to the start page (otherwise the "Login" capture shows the start page on both sides, and the form is never compared).
const signedOut = spec => !!(spec && spec.signedOut === true);
const VERB_RX = new RegExp(`\\b(${VERBS})\\b`, "i");
const fileName = s => String(s).replace(/\W+/g, "_").slice(0, 60);
// The probes the brief asks for on one side (`spec.probe`: [{selector, traditional?, props?}], at most 8): `traditional` is the selector on
// the Traditional page when it differs (its ids are not the Reactive ones). Only the idle state of the first viewport is probed.
async function probeAll(page, list, side) {
  const out = [];
  for (const p of list.slice(0, 8)) {
    if (!p || typeof p.selector !== "string") continue;
    const selector = side === "traditional" && typeof p.traditional === "string" ? p.traditional : p.selector;
    const props = Array.isArray(p.props) && p.props.length ? p.props.filter(x => typeof x === "string" && /^[a-z-]{1,40}$/.test(x)).slice(0, 30) : PROBE_PROPS;
    out.push(await page.evaluate(probeElement, { selector, props }).catch(e => ({ selector, error: redact(e && e.message || e).slice(0, 200) })));
  }
  return out;
}
// One side (Traditional or Reactive) of one screen at one viewport: every state, each with a screenshot and a snapshot.
async function captureSide(page, url, spec, vp, dir, side, idleOnly = false, seenMenus = null) {
  const states = {};
  const shot = async state => { const f = `${dir}/${fileName(spec.name)}-${vp.width}x${vp.height}-${fileName(state)}-${side}.png`;
                                try { await page.screenshot({ path: f, fullPage: true }); return f; } catch { return null; } };
  const snap = async () => page.evaluate(pageSnapshot, { max: 600, msg: MSG });
  const load = async () => { const r = await page.goto(url, { waitUntil: "load" }); await settlePage(page, 300, 3000); return r; };
  await page.setViewportSize(vp);
  const r = await load();
  if (!r || !r.ok()) return { error: `the screen did not load (${r ? r.status() : "no response"})`, url };
  states.idle = { ...(await snap()), screenshot: await shot("idle") };
  if (vp === VIEWPORTS[0] && Array.isArray(spec.probe)) states.idle.probes = await probeAll(page, spec.probe, side);
  if (idleOnly) return { url, states };                  // the layout mode (navigation collapsed, tablet class) shows when idle
  // inputs focused, with text typed, then left: a floating label that stays over the text shows only here. The sample is typed key by
  // key (fill() sends no key events, and a label that floats on a key event would stay over the text on both sides, so neither shows)
  // and each field is measured twice: while focused, and once focus has moved on (a label can sit right while focused and fall back
  // over the value on blur).
  const overlaps = [], typed = [];
  const fields = page.locator('input:visible:not([type]), input:visible[type="text"], input:visible[type="password"], input:visible[type="email"], input:visible[type="search"], input:visible[type="tel"], input:visible[type="number"], textarea:visible');
  const n = Math.min(await fields.count(), 6);
  for (let i = 0; i < n; i++) {
    const f = fields.nth(i);
    try {
      const meta = await f.evaluate(el => ({ id: el.id, name: el.getAttribute("name") || "", type: el.type, value: el.value }));
      await f.click({ timeout: 3000 });
      await f.fill("");
      await page.keyboard.type(meta.type === "number" ? "12345" : meta.type === "password" ? "Sample-123" : "t2r sample text");
      const o = await f.evaluate(labelOverlap);
      const key = (idKey(meta.id) && `id:${idKey(meta.id)}`) || (nameKey(meta.name) && `name:${nameKey(meta.name)}`) || `field:${i}`;
      if (o) overlaps.push({ key, phase: "focused", ...o });
      typed.push([f, key]);
      states.typed = states.typed || {};
    } catch { /* not editable */ }
  }
  if (typed.length) {
    await page.evaluate(() => document.activeElement && document.activeElement.blur && document.activeElement.blur()).catch(() => {});
    await page.waitForTimeout(150);                        // a label's float transition
    for (const [f, key] of typed) {
      const o = await f.evaluate(labelOverlap).catch(() => null);
      if (o) overlaps.push({ key, phase: "blurred", ...o });
    }
  }
  if (states.typed) states.typed = { ...(await snap()), overlaps, screenshot: await shot("typed") };
  // menus and dropdowns opened
  await load();
  const toggles = page.locator('[aria-haspopup]:visible, [class*="dropdown" i]:visible, .menu-icon:visible, .app-menu-icon:visible');
  const m = Math.min(await toggles.count(), 3);
  for (let i = 0; i < m; i++) {
    const t = toggles.nth(i);
    try {
      const label = norm(await t.evaluate(el => el.innerText || el.getAttribute("aria-label") || el.id || el.className)).slice(0, 40) || String(i);
      if (VERB_RX.test(label)) continue;
      // A menu of the header / navigation is the same block on every screen: open it on the first screen only (it was about 55% of the screenshots)
      const shared = await t.evaluate(el => !!el.closest('header, nav, .header, .menu, .app-menu, .Menu, .layout-top, [class*="menu" i]'));
      if (!firstOfShared(seenMenus, label, shared)) continue;
      await t.click({ timeout: 3000 });
      await settlePage(page, 200, 1000);
      states[`menu:${label}`] = { ...(await snap()), screenshot: await shot(`menu-${label}`) };
      await page.keyboard.press("Escape");
      if (page.url() !== url) await load();
    } catch { /* not clickable */ }
  }
  // popups opened: only the links / buttons the brief names, never one whose label is a data-changing verb
  for (const what of spec.open || []) {
    if (VERB_RX.test(what)) { states[`open:${what}`] = { skipped: "a data-changing verb" }; continue; }
    try {
      await load();
      const before = await snap();
      const loc = what.startsWith("css=") ? page.locator(what.slice(4)).first() : page.getByText(what, { exact: true }).first();
      // An opener another element covers (a fixed header over a link, in both apps) times out on a real click: the capture then
      // failed in one pass and not the next, and the run stopped on a "reappearing" defect that was only the click. Dispatch the
      // click to the element itself instead, and say so in the capture.
      let clickedBy = "pointer";
      try { await loc.click({ timeout: 5000 }); }
      catch (e) {
        if (!(await loc.count().catch(() => 0))) throw e;          // no such element: the selector is wrong, keep the error
        await loc.scrollIntoViewIfNeeded({ timeout: 2000 }).catch(() => {});
        await loc.dispatchEvent("click", {}, { timeout: 3000 });
        clickedBy = "dispatch";
      }
      await settlePage(page, 300, 2500);
      await framesLoaded(page);                            // a popup's iframe still showing "loading" is no capture of the popup
      const after = await snap();
      const sameUrl = after.url.split("#")[0] === before.url.split("#")[0];
      const openedAs = sameUrl && (after.dialogs > before.dialogs || after.iframes > before.iframes) ? "popup" : sameUrl ? "none" : "page";
      states[`open:${what}`] = { ...after, openedAs, clickedBy, screenshot: await shot(`open-${what}`) };
    } catch (e) { states[`open:${what}`] = { error: redact(e && e.message || e).slice(0, 200) }; }
  }
  // required-field validation: the primary button next to empty required inputs, with every write aborted
  try {
    await load();
    const m = await page.evaluate(markSubmit, NO_TRIGGER);
    if (m.skip) states["trigger:validation"] = { skipped: m.skip };
    else {
      const w0 = blockedWrites;
      BLOCK_WRITES = true;
      try {
        await page.locator('[data-t2r-submit="1"]').first().click({ timeout: 3000 });
        const fr = await frameSequence(page, `${dir}/${fileName(spec.name)}-${vp.width}x${vp.height}-validation-${side}`);
        try { await page.waitForLoadState("networkidle", { timeout: 3000 }); } catch { /* still loading */ }
        states["trigger:validation"] = { ...(await snap()), frames: fr, button: m.button, blockedWrites: blockedWrites - w0, screenshot: await shot("validation") };
      } finally { BLOCK_WRITES = false; }
    }
  } catch (e) { states["trigger:validation"] = { error: redact(e && e.message || e).slice(0, 200) }; }
  return { url, states };
}
// Waits for every child frame (a popup's iframe) to load and the page to settle again, at most about 10 s.
async function framesLoaded(page) {
  const frames = page.frames().filter(f => f !== page.mainFrame());
  if (!frames.length) return;
  await Promise.all(frames.map(f => f.waitForLoadState("load", { timeout: 8000 }).catch(() => {})));
  await settlePage(page, 500, 2500);
}
// The origin lock of the Traditional browser: its own origin, the same host over http or https (the redirect to Login.aspx), data: and about:.
function traditionalRouteOk(turl, url) {
  try { const p = new URL(url); return p.origin === turl.origin || (p.hostname === turl.hostname && /^https?:$/.test(p.protocol)) || p.protocol === "data:" || p.protocol === "about:"; }
  catch { return false; }
}
// A menu of the shared header / navigation is opened on the first screen only: true when this menu is to be opened now (and remembers it).
function firstOfShared(seen, label, shared) {
  if (!seen || !shared) return true;
  if (seen.has(label)) return false;
  seen.add(label);
  return true;
}
// FRAMES screenshots (the viewport) and message boxes over FRAME_SPAN ms, starting when a message shows (or after 1.5 s).
async function frameSequence(page, base) {
  try { await page.waitForSelector(`${MSG.validation},${MSG.feedback}`, { state: "attached", timeout: 1500 }); } catch { /* none yet */ }
  const frames = [], t0 = Date.now();
  for (let i = 0; i < FRAMES; i++) {
    const items = await page.evaluate(messageFrame, MSG).catch(() => []);
    let screenshot = `${base}-f${i}.png`;
    try { await page.screenshot({ path: screenshot }); } catch { screenshot = null; }
    frames.push({ t: Date.now() - t0, screenshot, items });
    const wait = Math.round(((i + 1) * FRAME_SPAN) / (FRAMES - 1)) - (Date.now() - t0);
    if (i < FRAMES - 1 && wait > 0) await page.waitForTimeout(wait);
  }
  return frames;
}
// Where the failed sign-in attempts are recorded: t2r-runs/failed-login.json in the project (the file guard keeps the manager from
// writing it, and a new run does not clear it), keyed by host and a hash of the test user: one attempt per app per UTC day.
function attemptsFile() {
  return `${projectDir()}/t2r-runs/failed-login.json`;
}
function projectDir() {
  return process.env.T2R_PROJECT_DIR || process.env.CLAUDE_PROJECT_DIR || process.env.COPILOT_PROJECT_DIR || ".";
}
// The run folder the session works on: <project>/t2r-runs/<folder>/run, the folder t2r-runs/current.json names (run_paths.py).
function currentRunDir() {
  try {
    const f = JSON.parse(require("fs").readFileSync(`${projectDir()}/t2r-runs/current.json`, "utf8")).folder;
    if (typeof f === "string" && /^[\w.-]{1,120}$/.test(f) && f !== "." && f !== "..") return `${projectDir()}/t2r-runs/${f}/run`;
  } catch { /* no run started */ }
  return `${projectDir()}/t2r-runs/_none/run`;
}
// Claims today's failed sign-in for host + user in `file`: true (and recorded) when none was made today, false otherwise. A file that
// cannot be read counts as no attempt only when it does not exist; one that cannot be written means no attempt (never a second one).
function claimFailedLogin(file, host, user, now = new Date()) {
  const key = `${String(host).toLowerCase()}|${crypto.createHash("sha256").update(String(user)).digest("hex").slice(0, 16)}`;
  const day = now.toISOString().slice(0, 10);
  let done = {};
  if (fs.existsSync(file)) {
    try { done = JSON.parse(fs.readFileSync(file, "utf8")); } catch { return false; }
    if (!done || typeof done !== "object" || Array.isArray(done)) return false;
  }
  if (typeof done[key] === "string" && done[key].slice(0, 10) === day) return false;
  done[key] = now.toISOString();
  try {
    fs.mkdirSync(require("path").dirname(file), { recursive: true });
    fs.writeFileSync(file, JSON.stringify(done));
  } catch { return false; }
  return true;
}
// One failed sign-in on one app, in a fresh context locked to its origin: the test user with a made-up wrong password.
async function failedLogin(browser, base, side, dir) {
  if (process.env.T2R_NO_FAILED_LOGIN) return { skipped: "T2R_NO_FAILED_LOGIN is set" };
  if (!CREDS) return { skipped: "no test account" };
  const origin = new URL(base).origin;
  const c = await browser.newContext();
  try {
    await c.route("**/*", route => { let ok = false; try { ok = new URL(route.request().url()).origin === origin; } catch { /* abort */ } return ok || assetOk(route.request()) ? route.continue() : route.abort(); });
    const p = await c.newPage();
    await p.setViewportSize(VIEWPORTS[0]);
    await p.goto(base, { waitUntil: "networkidle" });
    const pw = p.locator('input[type="password"]:visible').first();
    if (!(await pw.count())) return { skipped: "no sign-in form" };
    // recorded before the attempt: a crash never leads to a second one
    if (!claimFailedLogin(attemptsFile(), new URL(base).host, CREDS.user))
      return { skipped: `a failed sign-in was already made on ${new URL(base).host} today (or ${attemptsFile()} cannot be used): one per app per day` };
    await p.locator('input[type="text"]:visible, input[type="email"]:visible').first().fill(CREDS.user);
    await pw.fill(wrongPassword(CREDS.password));
    await p.keyboard.press("Enter");
    const frames = await frameSequence(p, `${dir}/login-${VIEWPORTS[0].width}x${VIEWPORTS[0].height}-failed-login-${side}`);
    try { await p.waitForLoadState("networkidle", { timeout: 8000 }); } catch { /* still loading */ }
    const f = `${dir}/login-${VIEWPORTS[0].width}x${VIEWPORTS[0].height}-failed-login-${side}.png`;
    let screenshot = f;
    try { await p.screenshot({ path: f, fullPage: true }); } catch { screenshot = null; }
    return { ...(await p.evaluate(pageSnapshot, { max: 600, msg: MSG })), frames, screenshot };
  } catch (e) { return { error: redact(e && e.message || e).slice(0, 200) }; }
  finally { await c.close().catch(() => {}); }
}
const sideOf = a => ({ screenshot: a.screenshot, url: a.url, ...(a.frames && { frames: a.frames.map(f => f.screenshot) }),
                       ...(a.openedAs && { openedAs: a.openedAs }), ...(a.dialog && { dialog: a.dialog }) });
// The same-origin URL of a screen: an absolute path or URL on another origin is refused.
function screenUrl(base, path) {
  const u = new URL(path, base);
  if (u.origin !== new URL(base).origin) throw new Error(`screen path ${path} leaves the app's origin`);
  return u.href;
}
// Signs a capture page in when `base` shows a sign-in form, with the environment credentials and the form handling of authenticate(),
// or, with no test account, by the user's hand in the visible window (as authenticate() does). {why} when it cannot (nobody signed in,
// or the form is still there after submitting), {signedIn: true} when it signed in.
async function signInPage(page, base, label = "the app") {
  await page.goto(base, { waitUntil: "networkidle" }).catch(() => {});
  const pw = page.locator('input[type="password"]:visible').first();
  if (!(await pw.count())) return {};
  if (!CREDS) {
    const onLogin = () => { const p = new URL(page.url()).pathname; return LOGIN_PATH.test(p) || /login\.aspx$/i.test(p); };
    return (await waitForManualSignIn(page, async () => (await pw.count()) > 0 || onLogin(), label)) ? { signedIn: true }
      : { why: `app shows a sign-in form, no test credentials were given, and nobody signed in within ${loginWait()} s` };
  }
  await page.locator('input[type="text"]:visible, input[type="email"]:visible').first().fill(CREDS.user);
  await pw.fill(CREDS.password);
  await submitCredentials(page, pw);                       // Enter, else the button (as authenticate() does)
  return (await page.locator('input[type="password"]:visible').count()) ? { why: "sign-in did not succeed" } : { signedIn: true };
}
// A capture of a screen that is not a sign-in screen whose idle page is the sign-in page: the browser was signed out.
function landedOnSignIn(c) {
  const url = c && c.states && c.states.idle && c.states.idle.url;
  try { return !!url && LOGIN_PATH.test(new URL(url).pathname); } catch { return false; }
}
// The look of one paired capture: `cap.look` {share, regions, composite}, and a `look` flag when more of the page differs than
// TOLERANCE.lookShare. A comparison that fails leaves `look.error` and never stops the pass.
async function look(scratch, cap, aShot, bShot, outPath) {
  if (!aShot || !bShot) return;
  try { cap.look = await compareShots(scratch, aShot, bShot, outPath); }
  catch (e) { cap.look = { error: redact(e && e.message || e).slice(0, 200) }; return; }
  if (cap.look.share > TOLERANCE.lookShare) {
    cap.flags = cap.flags || [];
    cap.flags.push({ kind: "look", key: "page", share: cap.look.share, regions: cap.look.regions, composite: cap.look.composite });
  }
}
async function visualPass(chromium, rctx, ORIGIN, BASE) {
  const closers = [];
  const tu = tradUrl();
  if (!tu) return writeVisual({ blocked: "no Traditional URL: runtime-target.json has no traditionalUrl, and TRAD_URL / --trad-url are not set" });
  let turl;
  try { turl = new URL(tu); } catch { return writeVisual({ blocked: `the Traditional URL is not valid: ${tu}` }); }
  if (!LOCAL_HOSTS.includes(turl.hostname) && !ALLOWED_HOSTS.has(turl.hostname.toLowerCase()))
    return writeVisual({ blocked: `refusing non-local Traditional host ${turl.hostname}: it is allowed the same way as APP_URL's (the request, or ~/.t2r/runtime.json)` });
  let screens;
  try { screens = JSON.parse(fs.readFileSync(process.env.T2R_VISUAL_SCREENS, "utf8")); } catch { screens = null; }
  if (!Array.isArray(screens)) return writeVisual({ blocked: "T2R_VISUAL_SCREENS does not name a JSON list of screens" });
  screens = screens.slice(0, 60);
  const tbase = turl.href.endsWith("/") ? turl.href : turl.href + "/";
  const rbase = ORIGIN + BASE;
  const browser = await chromium.launch({ headless: false });   // only for the failed sign-in probe: its contexts are thrown away
  const seenMenus = { t: new Set(), r: new Set() };
  // `spec` is the screens brief this capture ran (check-runtime reads the popups' inputs and openers from it: capture_problems)
  const out = { traditionalUrl: tbase, reactiveUrl: rbase, viewports: VIEWPORTS.map(v => `${v.width}x${v.height}`), tolerance: TOLERANCE, spec: screens, screens: [], errors: [] };
  try {
    // The Traditional app answers http://localhost/App/ with a redirect to https://localhost/App/Login.aspx, whose certificate is self-signed:
    // accept it on a local host, and let the origin lock follow the redirect to the same host over https (another host stays refused).
    const tdir = `${process.env.T2R_PROFILE}-traditional`;
    const tctx = await openProfile(chromium, tdir, { headless: false, ignoreHTTPSErrors: LOCAL_HOSTS.includes(turl.hostname) });
    closers.push(() => closeProfile(tctx, tdir));
    await tctx.route("**/*", route => {                    // the same origin lock as the Reactive context
      if (writeBlocked(route)) return route.abort();
      let ok = false;
      ok = traditionalRouteOk(turl, route.request().url()) || assetOk(route.request());
      return ok ? route.continue() : route.abort();
    });
    // The Traditional app's own failed requests (status 400 or more): check-runtime calls a Reactive console error for the same
    // module-relative path inherited from the Traditional app (a font both apps lack), not a defect of the conversion
    out.traditionalFailedResponses = [];
    try {
      tctx.on("response", r => {
        const s = typeof r.status === "function" ? r.status() : 0;
        if (s >= 400 && out.traditionalFailedResponses.length < 50) {
          out.traditionalFailedResponses.push({ status: s, url: redact(String(r.url() || "").split(/[?#]/)[0]).slice(0, 200) });
        }
      });
    } catch { /* ignore */ }
    const tpage = tctx.pages()[0] ?? await tctx.newPage(), rpage = await rctx.newPage();
    if (TRY_CSS) { await rpage.addInitScript(injectCss, TRY_CSS); out.trialCss = results.trialCss; }
    // a sign-in screen is captured signed out (spec.signedOut), in a fresh pair of contexts with the same origin locks: never signed in
    let outPages = null;
    const signedOutPages = async () => {
      if (outPages) return outPages;
      const t = await browser.newContext({ ignoreHTTPSErrors: LOCAL_HOSTS.includes(turl.hostname) });
      await t.route("**/*", route => (!writeBlocked(route) && (traditionalRouteOk(turl, route.request().url()) || assetOk(route.request()))) ? route.continue() : route.abort());
      const r = await browser.newContext({ ignoreHTTPSErrors: LOCAL_HOSTS.includes(new URL(ORIGIN).hostname) });
      await r.route("**/*", route => (!writeBlocked(route) && (reactiveRouteOk(ORIGIN, route.request().url()) || assetOk(route.request()))) ? route.continue() : route.abort());
      outPages = { t: await t.newPage(), r: await r.newPage() };
      if (TRY_CSS) await outPages.r.addInitScript(injectCss, TRY_CSS);
      return outPages;
    };
    // the screenshot comparison runs in a page of its own that loads nothing (the two images go in as data)
    const scratch = await (await browser.newContext()).newPage();
    await scratch.route("**/*", route => /^(data|about):/.test(route.request().url()) ? route.continue() : route.abort());
    const ts = await signInPage(tpage, tbase, "the Traditional app");
    if (ts.why) return writeVisual({ ...out, blocked: `the Traditional ${ts.why}` });
    // The Reactive context is the checks' own: a check that signed out can leave it signed out, so that every capture is the sign-in
    // page. It is signed in again here, and a capture that still lands on the sign-in page is signed in and taken once more.
    const rs = await signInPage(rpage, rbase, "the Reactive app");
    if (rs.why) return writeVisual({ ...out, blocked: `the Reactive ${rs.why}` });
    if (rs.signedIn) out.reactiveSignedInAgain = true;
    const dir = `${OUT}/visual`;
    fs.mkdirSync(dir, { recursive: true });
    for (const spec of screens) {
      if (!spec || typeof spec.name !== "string") continue;
      const entry = { name: spec.name, captures: [] };
      out.screens.push(entry);
      try {
        entry.traditionalUrl = screenUrl(tbase, spec.traditional || `${spec.name}.aspx`);
        entry.reactiveUrl = screenUrl(rbase, spec.reactive || spec.name);
      } catch (e) { entry.error = String(e.message); continue; }
      const pages = signedOut(spec) ? await signedOutPages() : { t: tpage, r: rpage };
      if (signedOut(spec)) entry.signedOut = true;
      for (const vp of VIEWPORTS) {
        const idleOnly = vp !== VIEWPORTS[0] && process.env.T2R_VISUAL_FULL !== "1";
        const both = () => Promise.all([captureSide(pages.t, entry.traditionalUrl, spec, vp, dir, "traditional", idleOnly, seenMenus.t),
                                        captureSide(pages.r, entry.reactiveUrl, spec, vp, dir, "reactive", idleOnly, seenMenus.r)]);
        let [t, r] = await both();
        let ended = signedOut(spec) ? [] : [["traditional", t, pages.t, tbase], ["reactive", r, pages.r, rbase]].filter(([, c]) => landedOnSignIn(c));
        if (ended.length) {
          for (const [side, , p, base] of ended) await signInPage(p, base, `the ${side} app`);
          [t, r] = await both();
          ended = [["traditional", t], ["reactive", r]].filter(([, c]) => landedOnSignIn(c));
          if (ended.length) {
            entry.captures.push({ viewport: `${vp.width}x${vp.height}`, error: { session: `the ${ended.map(x => x[0]).join(" and ")} capture is the sign-in page: the session ended and signing in again did not hold` } });
            continue;
          }
          entry.signedInAgain = true;
        }
        if (t.error || r.error) { entry.captures.push({ viewport: `${vp.width}x${vp.height}`, error: { traditional: t.error, reactive: r.error } }); continue; }
        for (const state of Object.keys(t.states)) {
          const a = t.states[state], b = r.states[state];
          const cap = { viewport: `${vp.width}x${vp.height}`, state, traditional: sideOf(a), reactive: b ? sideOf(b) : null };
          if (state === "trigger:validation" && !a.skipped && !a.error && b && b.skipped) {   // Traditional validates, Reactive has nothing to
            cap.flags = [{ kind: "validation", key: "required", issue: `Reactive: ${b.skipped}`, traditional: { button: a.button } }];
            entry.captures.push(cap); continue;
          }
          if (a.error || a.skipped || !b || b.error || b.skipped) { cap.error = a.error || a.skipped || (b ? b.error || b.skipped : "the Reactive page has no such state (no matching menu or field)"); entry.captures.push(cap); continue; }
          Object.assign(cap, diffSnapshots(a, b, { open: state.startsWith("open:") ? state.slice(5) : null }));
          if (a.probes || b.probes) cap.probes = { traditional: a.probes || [], reactive: b.probes || [] };
          await look(scratch, cap, a.screenshot, b.screenshot, `${dir}/${fileName(spec.name)}-${vp.width}x${vp.height}-${fileName(state)}-look.png`);
          entry.captures.push(cap);
        }
      }
      writeVisual(out);
    }
    // the failed sign-in, once per app per day (t2r-runs/failed-login.json), on the screen the brief marks "login" (else one named Login)
    const t = await failedLogin(browser, tbase, "traditional", dir), r = await failedLogin(browser, rbase, "reactive", dir);
    const spec = screens.find(x => x && x.login === true) || screens.find(x => x && /^login$/i.test(String(x.name))) || { name: "Login" };
    let entry = out.screens.find(x => x.name === spec.name);
    if (!entry) { entry = { name: spec.name, captures: [] }; out.screens.push(entry); }
    const cap = { viewport: `${VIEWPORTS[0].width}x${VIEWPORTS[0].height}`, state: "trigger:failed-login", traditional: sideOf(t), reactive: sideOf(r) };
    if (t.error || t.skipped || r.error || r.skipped) cap.error = t.error || t.skipped || r.error || r.skipped;
    else { Object.assign(cap, diffSnapshots(t, r)); await look(scratch, cap, t.screenshot, r.screenshot, `${dir}/login-failed-login-look.png`); }
    entry.captures.push(cap);
    writeVisual(out);
  } finally {
    for (const c of closers) await c().catch(() => {});
    await browser.close();
  }
  const flags = out.screens.flatMap(s => s.captures.flatMap(c => c.flags || []));
  out.summary = { screens: out.screens.length, flags: flags.length, byKind: flags.reduce((m, f) => ({ ...m, [f.kind]: (m[f.kind] || 0) + 1 }), {}) };
  writeVisual(out);
}
module.exports = { assetOk, DEFAULT_ASSET_HOSTS, controlFlags, submitCredentials, labelOverlap, pageSnapshot, MSG, popupFlags, landedOnSignIn, lookScore, compareShots, geometryFlags, reactiveRouteOk, signedOut, injectCss, probeElement, PROBE_PROPS, traditionalRouteOk, firstOfShared, idKey, nameKey, elementKeys, matchElements, diffSnapshots, layoutMode, tradUrl, screenUrl, ALLOWED_HOSTS, motion, animationFlag,
                   messageFlags, wrongPassword, claimFailedLogin, TOLERANCE, TOLERANCE_DEFAULT, loadTolerance };
if (require.main === module) {
  main()
    .catch(e => { results.blocked = `driver stopped: ${redact(e && e.message || e).slice(0, 300)}`; })
    .finally(async () => { try { if (ctx) await closeProfile(ctx, process.env.T2R_PROFILE); } catch { /* ignore */ } finish(); });
}
