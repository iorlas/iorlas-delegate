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
Never choose a model in the orchestration prompt unless the user names one.

Optional machine-local `app_dirs.config_dir("delegate")/models.json` (XDG_CONFIG_HOME supported):
```json
{
  "tiers": {"high": ["astra", "sol"]},
  "sandbox": {"codex": "open"},
  "providers": {"local-m5": {"parallel": 1, "models": ["qwen", "qwen-open"]}}
}
```
Only supplied tiers override defaults; an empty list disables a tier.
Unknown tier names or aliases fail; aliases must occur at most once per tier. Models outside all effective tiers are unavailable,
except explicitly requested Pi models.
Provider caps apply across all Delegate sessions sharing the data directory. Models accept aliases, cataloged IDs or
`harness:model-id`; each model belongs to at most one provider. Provider names use letters, digits, `_` or `-` (1–160 characters).
`parallel` must be an integer >=1; unknown config keys and models fail at load. Unconfigured models run without a cap.
Busy providers keep the session `launching` with `queued: provider local-m5 busy (1 of 1)` visible in sessions, wait and console.
Queue time does not count toward worker inactivity limits; stop cancels a queued session. Admission is not FIFO.
Default tier lists live in `routing.TIERS`; no configuration is required.
Sandbox modes and enforcement differ by harness; see [Worker policy](docs/dev/integrations.md#worker-policy).
Codex build uses danger-full-access by default (`sandbox.codex = open`); `sandboxed` selects workspace-write with network disabled.
Scout/think always use read-only. Fallback applies the same mode; resume retains the saved sandbox.
The policy hook applies to every role, including read-only roles.
Sessions and console Info expose the Codex sandbox; per-attempt receipts remain in Info’s Raw fields. Read-only roles are not a general isolation guarantee.

Runs survive the MCP session. Tool results include the owner, transcript location or a reason it is missing,
the activity file and a live-view link (`#session-id` opens that session).
Workers use any-agent's per-harness inactivity limits; a silent worker fails with `hung: no activity for N s (limit M s)`.
The registry is durable under `~/.local/share/delegate` (XDG_DATA_HOME or DELEGATE_DATA_DIR supported).
The owner is the calling session: `CLAUDE_CODE_SESSION_ID`, else `CODEX_THREAD_ID` (unverified), else `unscoped`;
`run` takes an optional `owner` display name, otherwise the page shows host, folder and short id.

Models: `run` takes a required `role` and an optional `model`, the name the user gave: an alias (`sol`, `luna`, `astra`, `sonnet`,
`haiku`, `opus`, `fable`, `deepseek`, `grok`, `glm`, `opencode`, `pi`, `qwen`, `qwen-open`; case-insensitive), a cataloged model id, or `harness:model-id` for anything else.
The role sets permissions and effort. An explicit model runs only that model: an unready request fails before creating a session,
with the readiness reason and upgrade advice when available. Quota failures stop without fallback.
Role-only requests filter unready models and try the rest of the role's tier on unavailability or quota failure, never a lower tier.
An unknown name returns the valid ones; `sessions` with `scope=models` lists the catalog with per-model readiness,
tier membership, effective tier lists and sandbox mode per harness. Single-session results show the requested model next to the model that ran.
The catalog is `CATALOG` in `routing.py`.

Pi is an explicit lane: use `model="pi"` for its native provider/model or `model="pi:provider/model-id"` for a specific one.
It is absent from default tiers. The Qwen aliases are explicit-only, even when listed in local tiers.
Pi readiness and access limits are documented under [Pi integration](docs/dev/integrations.md#pi-integration).

### Watch flow

1. After `run` or `resume`, use the watch command in its result. In Claude Code with `Monitor`, monitor
   the command with `--follow --timeout 1800`: each stdout line becomes a notification. Act on each event;
   the stream ends with `all quiet: no active sessions` when this owner has no active workers.
2. On expiry (`watch ended: no more events (timeout)`, exit 2), re-arm Monitor if work remains.
   Follow defaults to 30 minutes; failed/stuck events are printed without ending the stream. Quiet exit is 0.
   It prints a status on startup and active-session ID changes (at most 160 characters), with no periodic output.
   Optional `--heartbeat MIN` adds silence summaries, at most every MIN minutes (minimum 5).
3. On hosts without Monitor, including Codex, run one-shot `watch` in the background; act on its line
   and re-run after every exit. It exits on the first event batch: 0 for done/stopped/interrupted,
   1 for failed/stuck, 2 for timeout (`no events`). Its `--timeout SECONDS` defaults to six hours.

The enabled plugin ships a Stop guard for Claude Code and local Codex (review/trust it in Codex's `/hooks`).
When this owner has active sessions without a live watch, the guard asks the agent to arm one before ending its turn.
A second Stop pass only warns; errors fail open. It reads the hook's `session_id`, never its transcript.
The guard runs offline with a 700 ms check deadline; before the plugin environment is installed it fails open.
Other hosts use result warnings and the watch flow above. All `run`, `resume` and `sessions` results report watch state.
`watch-check [--owner ID-OR-LABEL] [--json]` is silent with exit 0 when quiet or armed, otherwise prints the reason and exits 2.
The watch holds an exclusive owner lock for its lifetime; the OS releases it even on SIGKILL.
Metadata (`watch.armed.json`) records its mode and last poll, without establishing liveness.

Monitor delivery was measured by the coordinator in the Claude Desktop Code tab on 2026-12-14.
The local follow CLI was checked with two real Luna scouts on 2026-12-14; Monitor delivery from this
Codex worker and other hosts was not measured.
Both modes watch the calling owner (`scope=this`), including sessions launched later while waiting.
`--owner ID-OR-LABEL` selects another owner; ambiguous labels require an id.
Each poll reports all newly completed, failed, stopped/interrupted or stuck sessions on one flushed line.
Recent unreported completions (30 minutes) are included on startup; already-stuck sessions are inspected
with `sessions` or `wait ID`. Both modes share a durable per-owner cursor, preventing repeated events.
Stuck means no `activity.jsonl` progress for ten minutes, shortened to 90% of the harness silence limit
(or first-event limit while launching). Provider queues never count; a long tool call can count as stuck.
`DELEGATE_STUCK_AFTER_S` overrides the threshold for diagnostics. Stuck is an observation; it does not stop the worker.
The retained `Notify: <project-python> -B <server.py> wait <id>` command follows one session and also exits 1 when stuck.
`wait --timeout SECONDS` exits 2 while still active; otherwise 0 for done and 1 for any other end.
Before each tool call, a completion prefix reports this owner's newly finished runs.
See [Completion delivery](docs/dev/integrations.md#completion-delivery) for acknowledgement and delivery limits.
For a done answer longer than 4000 characters, Notify and single-session descriptions expose
`full answer: <path>`; copy its `summary.text` into a project file when authorized.
Read-only recovery is described in [Worker policy](docs/dev/integrations.md#worker-policy).

Updates: a running session swaps to a newer installed version at its next request only when the `uv.lock` bytes match
(all `delegate` modules are imported fresh;
a failed import keeps the old code and logs to stderr) and announces `tools/list_changed`; the shared page server is
replaced when older. A changed or unreadable lock keeps the running code and adds
"Update ready: reconnect the delegate server to apply it." to tool results.
The stdin/JSON-RPC loop in `server.py` also needs a reconnect to change.

Live page: one shared, detached loopback server (`python -m delegate.web`, started lazily by the first tool call)
reuses its recorded port across restarts and upgrades (default 57391 in the private range; `DELEGATE_WEB_PORT` overrides).
If the port stays busy for five seconds, it picks a free port and records `moved_from` and `move_reason` in `<data>/web.json`;
that port is reused on later starts. One server per data directory (`web.lock`); a different server
on the same port, such as a VM's forwarded one, is recognised by its data directory and ignored. The page serves the built React console
from `console/dist` (committed; no Node needed at runtime); an absent build returns 503, `console not built`.
The console shows Codex's reported plan limits, sessions by owner, activity, tokens, observed model speed and issues, and can stop a run.
The server exits after an hour idle with no active worker. A finished worker also fires a macOS notification
(`DELEGATE_NOTIFY=0` turns it off).
No token: the page binds 127.0.0.1 only and refuses a foreign Host or Origin (that is what stops a web page in your browser from
calling it). Anything beyond one local user belongs in a reverse proxy. The MCP app panel was dropped: Claude Desktop gives panels no way to call tools.
`PYTHONPATH=src uv run --locked python -m delegate sessions --all --json` and `stop SESSION` also work without a server.
Workers must not run git mutations. Resume retains the last selected harness, model, cwd and vendor reference.
Workers in owner-selected linked worktrees receive temporary mise trust for config files at the exact requested cwd;
see the [trust boundary](docs/dev/integrations.md#worker-policy) before selecting an untrusted worktree.

Evidence: command cards show output tails and typed reasons; failures open expanded. See
[Registry and evidence](docs/dev/integrations.md#registry-and-evidence) for failure classification and token accounting.
The page displays and copies the full final answer; completed answers with problems appear amber.
Session detail lists each attempt's harness, model, state, reason and tokens. The Spend page (`#/spend`) shows 7/30 local
calendar days by model, role or owner, with daily token bars, cached share and a table alongside observed Codex quota.
The quota meter says “observed limit use, not cost”. Command minutes coverage is available in a collapsed section.
`sessions` lists the newest 10 runs within seven days, one line per run: short id, state, model, title, compact tokens and
the first problem (at most 60 characters), or only the outcome reason for a failure. It counts older runs omitted;
`scope=all` lists all owners and history, newest first. List rows omit transcript paths, full-answer paths and recovery guidance;
single-session run/resume results and Notify retain detailed diagnostics. The page keeps its own history.

Console API: `GET /api/spend?days=30` aggregates attempt tokens by day, role, model, harness and owner.
`GET /api/ping` identifies the data root and plugin version; `GET /api/overview` returns limits, live sessions plus
the newest 500 non-live sessions created within 30 days, speed medians and issues. Active sessions are always listed
and do not consume the history cap; combined rows are newest first. `GET /api/session?id=<32 hex>&after=<line offset>` returns
one row, the full answer, brief (up to 32,000 characters), incremental activity and Codex per-turn tokens.
`POST /api/stop` accepts `{"session":"<id>"}` with the same-origin header; continuation stays with the calling AI.
All worker text is JSON data, separate from static HTML. See the [API contract](docs/dev/console-api.md).

Runtime: `src/delegate/`; tests: `tests/rebuild/` plus structural and policy tests.
Development setup: `just tools`, then `uv sync --locked`. Tool pins live in `.config/mise.toml` and `.config/mise.lock`.
Validate: `just check`; `just release-check` is the release gate.
The regular gate checks Python, the launcher and the console, including coverage and a temporary build comparison.
See [integration details](docs/dev/integrations.md) for readiness, attempt records, custody limitations and source provenance.
