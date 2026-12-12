# Agent Instructions

See [README.md](README.md) for the authoritative dependency and launch requirements.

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

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal -->
## Beads Issue Tracker

Use `bd` for project task tracking and `bd remember` for persistent knowledge; no markdown task or memory files.
Run `bd prime` for workflow context. See [.agents/skills/beads/SKILL.md](.agents/skills/beads/SKILL.md).
Issues live in the local Dolt database; sync uses `refs/dolt/data` on the Git remote.
`.beads/issues.jsonl` is a passive export, never the source of truth; do not import it during normal operation.

Use `bd ready`, `bd show <id>`, `bd update <id> --claim`, and `bd close <id>` for issue operations.
At handoff, record remaining work, run appropriate quality gates and report changed files, validation and issue status.
The minimal profile does not authorize Git mutations or Dolt remote sync; the coordinator owns those operations.
<!-- END BEADS INTEGRATION -->

## Project map and constraints

Read `docs/dev/constitution.md` before changing anything. Read `docs/dev/integrations.md` before changing worker launches, limits or stored state.
Runtime code is the flat `src/delegate/` package; `server.py` launches stdio MCP. Its MCP tool descriptions are the orchestrator's only instructions; role suggestions and machine-local order live in `routing.py`.
Signals are sent only by stream_proc. Caps and no-growth ratchets live in `tests/test_rules.py`.
Python 3.12+, uv, macOS/Linux and POSIX only.

## Validation and release

`just check` is the development gate. The full unittest suite is `uv run --locked python -m unittest discover -s tests`.
Before a release, run `just release-check`; red means no release. Bump `.claude-plugin/plugin.json` and the iorlas-marketplace entry on every release.
The pyrefly baseline, ruff ignores and src/ table in `tests/rules_ratchet.json` may only shrink; src/ takes no new baseline entry.
