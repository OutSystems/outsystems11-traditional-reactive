# Contributing to outsystems11-traditional-reactive-internal

This repo holds one agent skill (`skills/trad-to-reactive-agentic-loop/`, for Claude Code and GitHub Copilot CLI), its agents (`agents/`), the
hook scripts that check its gates, and their tests. See [README.md](./README.md) for what it does and
[ARCHITECTURE.md](./ARCHITECTURE.md) for how the parts fit.

## Development setup

You need `git`, Python 3 (the command is `python`; on Windows `python3` is often a Store stub), Bash (Git Bash on
Windows), and the [GitHub CLI](https://cli.github.com/). Node and Playwright are needed only to run the runtime tester
against a real app, which contributors never do against a customer system.

```bash
git clone https://github.com/OutSystems/outsystems11-traditional-reactive-internal.git
cd outsystems11-traditional-reactive-internal
```

To try a change, install the skill and its agents for your agent runtime as README.md, Install describes (Claude Code: copy
`skills/trad-to-reactive-agentic-loop/` to `~/.claude/skills/` and `agents/*.md` to `~/.claude/agents/`; GitHub Copilot CLI: copy the
skill to `~/.copilot/skills/` and run `install.py --runtime copilot`), and keep the copies in step with the repo.

## Building and testing

Run the tests from `skills/trad-to-reactive-agentic-loop/`:

```bash
python tests/run_parallel.py
```

It runs each test class in its own process, several at a time (about a minute on 20 CPUs); `python -m unittest discover -s tests -v`
runs the same tests one after another.

Run it, on Windows and Linux when you can, before opening a pull request.
A change to a hook or script comes with a test for the case it
fixes. A change to a rule file in `reference/rules/` must keep `tests/test_rules_integrity.py` green (links resolve, every
`t2r_tools` command named exists, the analyst contracts are current, the facts that must have one answer still do).
After changing `reference/agent-roster.md`, run `python scripts/sync_contracts.py --agents-dir ../../agents`; after
changing a source of `reference/rules/security-digest.md`, update the digest and run `python scripts/t2r_tools.py check-digest --update`.

`tests/effectiveness.yml` lists behaviour scenarios to run by hand in an agent session.

## Code standards

- Scripts use only the Python standard library and must run on Windows and Linux.
- The repository stores LF, and every checkout gets LF whatever `core.autocrlf` says (`.gitattributes` sets `* text=auto eol=lf`).
- Never run `scripts/drive.js` or any gate script against a live Service Studio, Platform server or customer app.
  Use synthetic input in a temp folder.
- Rule files: keep each fact in one place and point to it from elsewhere.
- Skill and rule text states general logic that applies to any module, never a fix for one module's case.
- Do not commit `t2r-runs/`, `__pycache__/` or `*.pyc`.

## Pull request process

- Open the PR against `main`.
- Ownership is set in `.github/CODEOWNERS`.
- Squash merge single-concern changes.

## Useful commands

| Command | Description |
|---------|-------------|
| `git switch -c <short-description>` | Create a work branch off `main` |
| `gh pr create` | Open a PR |
| `gh pr checks` | Show the current PR's checks |
