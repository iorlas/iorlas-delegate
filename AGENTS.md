# Project Instructions for AI Agents

This file provides instructions and context for AI coding agents working on this project.

## Constitution

Read `docs/dev/constitution.md` before changing anything: Denis's standing rules (no duplication, no backward compatibility, small, terse, script decides) and what we learned the hard way. Read `docs/dev/integrations.md` before changing how workers launch or limits are computed.

Runtime code lives in the flat `src/delegate/` package; `src/delegate/server.py` launches stdio MCP.
The MCP tool descriptions in `src/delegate/server.py` are the only instructions the orchestrator gets (no skill). Role suggestions and machine-local order live in routing.py.
See README.md for the authoritative dependency and launch requirements.
Signals are sent only by stream_proc. Caps and no-growth quality ratchets remain in `tests/test_rules.py`.

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:1105d646 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/core-concepts/sync-concepts.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->


## Build & Test

```bash
uv run --locked python -m unittest discover -s tests
uv run --locked python -m unittest discover -s tests -p test_fallback.py -v
```

Dotted-module test runs fail because `tests/hermetic.py` is an import bootstrap, not an executable.
Console screenshots: `just console shot [overview|fleet]` from any repo subdirectory; see [console verification](docs/dev/console-api.md#visual-verification).

## Conventions & Patterns

- Python 3.12+, dependencies installed through uv; macOS, Linux (also in containers), POSIX only.
- Bump `.claude-plugin/plugin.json` and the iorlas-marketplace entry on every release.
- Before every release (bump, push, tag), run `just release-check`: the `justfile` owns the gates.
  `just check` runs all adopted gates, including pytest, console and Blueprint; release adds full unittest discovery.
- Workers iterate with `just check` or one test file; run `just release-check` once, at the end, never in a loop.
  Measured 2026-12-14: one worker re-ran the 2-minute gate 4 times (75% of its command time). Its `console-check`
  step fails while `console/dist` is uncommitted; that is expected, report it and stop.
  Red means no release. The pyrefly baseline, ruff ignores and src/ ratchets may only shrink; src/ takes no new baseline entry.

## Coordinator and shell requirements

Git belongs to the coordinator: workers must not create commits, branches, worktrees, merges, resets,
stashes, tags or pushes. Never read credential files. Report sandbox denials; never work around them.
Explicit coordinator restrictions and task instructions take precedence over the workflow below.

## Non-Interactive Shell Commands

**ALWAYS use non-interactive flags** with file operations to avoid hanging on confirmation prompts.

Shell commands like `cp`, `mv`, and `rm` may be aliased to include `-i` (interactive) mode on some systems, causing the agent to hang indefinitely waiting for y/n input.

**Use these forms instead:**
```bash
# Force overwrite without prompting
cp -f source dest           # NOT: cp source dest
mv -f source dest           # NOT: mv source dest
rm -f file                  # NOT: rm file

# For recursive operations
rm -rf directory            # NOT: rm -r directory
cp -rf source dest          # NOT: cp -r source dest
```

**Other commands that may prompt:**
- `scp` - use `-o BatchMode=yes` for non-interactive
- `ssh` - use `-o BatchMode=yes` to fail instead of prompting
- `apt-get` - use `-y` flag
- `brew` - use `HOMEBREW_NO_AUTO_UPDATE=1` env var

See `.agents/skills/beads/SKILL.md` for tracker details. The coordinator owns Dolt remote sync.

Current development tool pins are `.config/mise.toml` and `.config/mise.lock`. `just check` includes the adopted Blueprint gates.
