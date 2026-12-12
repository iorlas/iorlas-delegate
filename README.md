# iorlas-delegate

Detached worker sessions through a small stdio MCP server backed by any-agent.
Python 3.12+, POSIX.
Dependencies are declared in `pyproject.toml` and locked in `uv.lock`; shelf packages come by immutable git tag;
no vendoring; the plugin starts through `launch.sh` and needs uv and git on the machine.

Install: `/plugin install iorlas-delegate --marketplace iorlas/iorlas-marketplace` (the plugin registers its MCP server).
Other hosts: run `/bin/sh /path/to/iorlas-delegate/launch.sh` as a stdio MCP server.
The environment stays outside the plugin at `${XDG_CACHE_HOME:-$HOME/.cache}/iorlas-delegate/envs/<hash>`;
the hash includes the install path and lock contents. First launch installs the locked dependencies.
The tools are `run`, `sessions`, `stop`, and `resume`; `run` takes a brief and role:
`scout` finds facts (low tier, low effort), `build` changes files (mid tier, medium effort),
`think` analyzes, plans and evaluates (high tier, high effort, no project writes).
Scout and think return the whole result as final text, including unsaved file contents when a file was requested.
They must skip repository bookkeeping and task trackers even when project instructions require them.
Use `build` for every authorized file write, including reports.
The first ready model in the role's tier runs; unavailable or quota-limited attempts fall back within that tier.
Never choose a model in the orchestration prompt unless the user names one.

Optional machine-local `app_dirs.config_dir("delegate")/models.json` (XDG_CONFIG_HOME supported):
`{"tiers":{"high":["astra","sol"]},"sandbox":{"codex":"open"}}`.
Only supplied tiers override defaults; an empty list disables a tier.
Unknown tier names or aliases fail; aliases must occur at most once per tier. Models outside all effective tiers are unavailable,
except explicitly requested Pi models.
Default tier lists live in `routing.TIERS`; no configuration is required.
DeepSeek and Grok use OpenCode with pinned provider profiles; OpenCode requires its supported command sandbox.
Sandbox defaults: Codex and Claude `open`; OpenCode, DeepSeek, Grok and Zai `sandboxed`.
Codex `open` uses `danger-full-access` for every role; `sandboxed` uses `workspace-write` for build and `read-only` otherwise.
Claude retains its existing `auto` permissions and PreToolUse guard; the adapter has no equivalent safe sandbox switch.
Unsupported mode changes for Claude or OpenCode profiles fail with the harness name, as do unknown harness names or invalid values.
Only build permits project writes. With any-agent 0.30.0 and Codex CLI 0.177.3, fresh/resumed Codex launches use a blocking
PreToolUse hook: scout/think deny proven shell writes and every patch; unclassified commands remain allowed.
All Codex roles guard credential paths, foreign-process kills and Git mutations before execution.
After execution, command-text findings (including write verbs and git mutations) only record problems.
Actual secret-path arguments and foreign-process kills stop read-only runs with reason `read_only`.
Claude's PreToolUse hook and OpenCode keep strict whitelist denial before execution.
Codex file-change tool events do not reach that callback. Final file/ref snapshots record observed changes as problems
without changing state or outcome. See [integration details](docs/dev/integrations.md) for custody limits.

Runs survive the MCP session. Tool results include the owner, transcript location or a reason it is missing,
the activity file and a live-view link (`#session-id` opens that session).
The registry is durable under `~/.local/share/delegate` (XDG_DATA_HOME or DELEGATE_DATA_DIR supported).
The owner is the calling session: `CLAUDE_CODE_SESSION_ID`, else `CODEX_THREAD_ID` (unverified), else `unscoped`;
`run` takes an optional `owner` display name, otherwise the page shows host, folder and short id.

Models: `run` takes a required `role` and an optional `model`, the name the user gave: an alias (`sol`, `luna`, `astra`, `sonnet`,
`haiku`, `opus`, `fable`, `deepseek`, `grok`, `glm`; case-insensitive), a cataloged model id, or `harness:model-id` for anything else.
The role sets permissions and effort; a named model sets the tier (highest if shared) and starts first when ready.
On unavailability or quota failure, the rest of that tier is tried in preference order, never a lower tier. An uncataloged `harness:model-id` uses the role's tier
for fallback. An unknown name returns the valid ones; `sessions` with `scope=models` lists the catalog with per-model readiness,
tier membership, effective tier lists and sandbox mode per harness. Sessions show `(asked Sol)` next to the model that ran.
The catalog is `CATALOG` in `routing.py`.

Pi is an explicit lane: use `model="pi"` for its native provider/model or `model="pi:provider/model-id"` for a specific one.
It is absent from default tiers; an explicit Pi request uses the role's tier for fallback.
Readiness requires `pi` on PATH at exactly 1.8.0 (the any-agent 0.27.0 contract); provider login is reported as unverified.
The first request reports an authentication failure if credentials are missing or expired; delegate never inspects credential files.
Pi has no sandbox: its mode is fixed `open`, and `{"sandbox":{"pi":"sandboxed"}}` in models.json fails.
Project trust is disabled (`--no-approve`); extensions, MCP, skills, prompt templates and themes are disabled by the adapter.
Only build receives bash/edit/write tools. Scout/think keep their text-only contract and reading tools, which can still read
any file the process can access. Stream tripwires and final file observations apply as for Codex, after execution;
they provide no filesystem, network or process isolation and cannot prevent or undo reads.

Completion has two channels. `run` and `resume` results end with `Notify: <project-python> -B <server.py> wait <id>`.
When the calling AI remembers to run it in the background
(a background Bash command), it exits when the worker ends and prints the state, outcome reason and detail, problems,
the closing answer (cut at 4000 characters) and
the transcript path, so the harness tells the model and the user keeps working. `wait` also takes `--timeout SECONDS`
(exit 2 while still running; 0 done, 1 any other end). Nothing blocks and no tool schema grows.
The script always checks before every tool call and prepends ``Finished since you last looked: ... Run `sessions` for details.``
for this owner's unreported completions from the past seven days (five at a time, then ` +N more`).
The first tool call atomically seeds `sessions/<parent>/since` with the current time, silencing earlier completions.
Only runs ending after that owner's seed qualify, including runs that started before it. Each prefix entry is capped at
160 characters and includes only compact problems; single-session descriptions and Notify retain full-answer paths.
The prefix and terminal `wait` output acknowledge completion in a durable `reported` marker, preventing repeat notices.
Resume creates a fresh run without that marker, so its next completion is reported again.
For a done answer longer than 4000 characters, single-session descriptions and Notify print `full answer: <path>` pointing to `result.json`;
copy its `summary.text` into a project file when authorized.
Read-only stops explain that commands may already have executed: inspect partial work before a new `role=build` run for file output,
or request final text for analysis. Plain resume retains the same restriction.

Updates: a running session swaps to a newer installed version at its next request only when the `uv.lock` bytes match
(all `delegate` modules are imported fresh;
a failed import keeps the old code and logs to stderr) and announces `tools/list_changed`; the shared page server is
replaced when older. A changed or unreadable lock keeps the running code and adds
"Update ready: reconnect the delegate server to apply it." to tool results.
The stdin/JSON-RPC loop in `server.py` also needs a reconnect to change.

Live page: one shared, detached loopback server (`python -m delegate.web`, started lazily by the first tool call)
keeps one port (prefers 47853, `DELEGATE_WEB_PORT` overrides, any free port when taken; recorded in `<data>/web.json`),
so the link is the same across sessions until the server exits. One server per data directory (`web.lock`); a different server
on the same port, such as a VM's forwarded one, is recognised by its data directory and ignored. The page serves the built React console
from `console/dist` (committed; no Node needed at runtime); an absent build returns 503, `console not built`.
The console shows Codex's reported plan limits, sessions by owner, activity, tokens, observed model speed and issues, and can stop a run.
The server exits after an hour idle with no active worker. A finished worker also fires a macOS notification
(`DELEGATE_NOTIFY=0` turns it off).
No token: the page binds 127.0.0.1 only and refuses a foreign Host or Origin (that is what stops a web page in your browser from
calling it). Anything beyond one local user belongs in a reverse proxy. The MCP app panel was dropped: Claude Desktop gives panels no way to call tools.
`PYTHONPATH=src uv run --locked python -m delegate sessions --all --json` and `stop SESSION` also work without a server.
Workers must not run git mutations. Resume retains the last selected harness, model, cwd and vendor reference.

Evidence: command cards include up to 1,500 characters of recorded output tail and a typed reason; failures open expanded.
Benign exit 1 from search, comparison and predicate commands is neutral. A completed worker stays `done`, with an amber
`done with problems` label when command evidence shows failures. The page displays and copies the full final answer.
Session rows sum input/output tokens and cached input across every fallback attempt, including failures, never dollars.
Session detail lists each attempt's harness, model, state, reason and tokens. The Spend page (`#/spend`) shows 7/30 local
calendar days by model, role or owner, with daily token bars, cached share and a table alongside observed Codex quota.
The quota meter says “observed limit use, not cost”. Command minutes coverage is available in a collapsed section.
`sessions` lists the newest 10 runs within seven days, one line per run: short id, state, model, title, compact tokens and
the first problem (at most 60 characters), or only the outcome reason for a failure. It counts older runs omitted;
`scope=all` lists all owners and history, newest first. List rows omit transcript paths, full-answer paths and recovery guidance;
single-session run/resume results and Notify retain detailed diagnostics. The page keeps its own history.
Codex output is the combined stdout/stderr supplied to the AI, not a separate raw stream capture.

Console API: `GET /api/spend?days=30` aggregates attempt tokens by day, role, model, harness and owner.
`GET /api/ping` identifies the data root and plugin version; `GET /api/overview` returns limits, live sessions plus
30 days of history (newest first, cap 500), speed medians and issues. `GET /api/session?id=<32 hex>&after=<line offset>` returns
one row, the full answer, brief (up to 32,000 characters), incremental activity and Codex per-turn tokens.
`POST /api/stop` accepts `{"session":"<id>"}` with the same-origin header; continuation stays with the calling AI.
All worker text is JSON data, separate from static HTML. See the [API contract](docs/dev/console-api.md).

Runtime: `src/delegate/`; tests: `tests/rebuild/` plus structural and policy tests.
Validate: `just check-all` (or `uv run --locked python -m unittest discover -s tests` for the suite).
See [integration details](docs/dev/integrations.md) for readiness, attempt records, custody limitations and source provenance.
