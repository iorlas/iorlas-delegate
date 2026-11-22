# iorlas-delegate

Detached worker sessions through a small stdio MCP server backed by any-agent.
Python 3.12+, POSIX. Dependencies ship in `skills/delegate/_vendor/`.

Start with `python3 -B src/delegate/server.py` in your MCP host.
The tools are `run`, `sessions`, `stop`, and `resume`; `run` takes a brief and role
(`scout`, `implement`, `review`, `design`) or an explicit harness/model/effort.
The role table selects ready harnesses in codex, deepseek, grok, claude order and falls back on quota failures.
Never choose a model in the orchestration prompt unless the user names one.

Optional machine-local order: `~/.config/delegate/preferences.json` (XDG_CONFIG_HOME supported),
`{"order":["codex","deepseek","grok","claude"]}`. No configuration is required.
DeepSeek and Grok use OpenCode with pinned provider profiles; OpenCode requires its supported command sandbox.

Runs survive the MCP session. Tool results include the parent session id, transcript location or a reason it is missing,
and the activity file. The embedded snapshot and live localhost page share the durable registry under
`~/.local/share/delegate` (XDG_DATA_HOME or DELEGATE_DATA_DIR supported).
`CLAUDE_CODE_SESSION_ID` scopes the current parent; missing identity is `unscoped`.
`PYTHONPATH=src python3 -m delegate sessions --all --json` and `stop SESSION` also work without a server.
Workers leave git changes uncommitted. Resume retains the last selected harness, model, cwd and vendor reference.

Runtime: `src/delegate/`; tests: `tests/rebuild/` plus structural and policy tests.
Validate: `python3 -m unittest discover -s tests`; vendor integrity: `python3 dev/vendor.py check`.
See [integration details](docs/dev/integrations.md) for readiness, attempt records, custody limitations and source provenance.
