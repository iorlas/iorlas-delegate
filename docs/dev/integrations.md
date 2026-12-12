# Delegate integration

Delegate is independent of iorlas-task-loop. It no longer publishes runs or limits for the task-loop dashboard.

The stdio MCP entry point is `/bin/sh launch.sh`. Tools: `run`, `sessions`, `stop`, `resume`.
`run` accepts a brief, required role (`scout`, `build`, `think`) and optional model (alias, cataloged id or `harness:id`).
Roles map to low/mid/high tiers and low/medium/high effort; only `build` permits project writes.
Every file write, including a report, requires build. `policy.instructions(cwd, write)` appends the scout/think output contract
after project instructions: return the whole result as final text, never edit files or run repository bookkeeping/task trackers,
and supply requested file contents with an explicit statement that they could not be saved. Build keeps its existing contract.
Ordered catalog aliases in `src/delegate/routing.py` define each tier. Only installed, supported, login-ready models qualify.
DeepSeek also requires the exact zero-price model check. No ready model fails before launch, naming each candidate and its reason.
Optional machine-local `app_dirs.config_dir("delegate")/models.json`:
`{"tiers":{"high":["astra","sol"]},"sandbox":{"codex":"open"}}`. Both objects are optional; one loader validates the file.
Only supplied tiers override defaults; empty lists disable tiers. Unknown aliases or tier names fail, as do duplicate aliases within a tier.
Models absent from every effective tier are unavailable. `sessions scope=models` reports membership, effective lists and sandbox modes.

A named model selects its highest containing tier and starts first when ready; an uncataloged `harness:id` uses the role's tier.
Unavailable models are skipped; quota/credit failures classified by any-agent advance through the remaining ready models
in the same tier, each at most once. Other failures stop. The fallback queue stores `(harness, model)` pairs, including
alternates on the same harness. Readiness is checked again before each launch; a newly unavailable candidate also advances.
Each attempt saves its outcome, vendor ref, usage and transcript information. A fallback receives the prior attempt's
result and is instructed to inspect any partial work before continuing. Resume pins the last selected harness/model/ref;
it does not reroute. Generic OpenCode has an empty model suggestion (native default); named providers retain fixed IDs.

Registry data lives under `app_dirs.data_dir("delegate")` (`DELEGATE_DATA_DIR` overrides it).
`CLAUDE_CODE_SESSION_ID` identifies the parent; absence is explicitly `unscoped`.
Tool results include parent id, transcript path or unavailability reason, and activity file path.
The JSON console API and Host/Origin-protected loopback page read the same registry.
MCP EOF or termination closes its listener, while each detached finite supervisor stays with its worker.
Stop validates native PID/start/boot identity through stream-proc; unknown identity is never permission to signal.
A missing result never means success. Strong custody after supervisor SIGKILL remains a shelf limitation.
Gone processes get a two-second registry grace for the supervisor's final result; reused identities interrupt immediately.

Evidence uses any-agent 0.25's `Timeline(output_cap=1500)`: finished command records carry `out` (tail), `out_cut`, and
`reason`, classified from the full reported output before truncation. Codex supplies combined stdout/stderr as seen by the AI;
delegate does not capture a second raw command stream. The existing session activity byte cap still applies.
Delegate's small command-aware rule treats exit 1 from `rg`, `grep`, `egrep`, `fgrep`, `diff`, `cmp`, `test`, and `[` as benign,
unless the typed reason is denial, crash, missing tool/file or network. Only the first word of the last `&&`/`;` segment counts
(including `cd` prefixes); pipeline/background status is left to the typed reason. This rule belongs in any-agent later.
At finish, recorded command evidence produces up to five diagnostic `problems` strings in `result.json`,
without changing `done` to `failed`.
Codex stream policy adds one unclassified-command summary per run, independently of that cap. Command words are unique across attempts
in first-seen order; at most five appear, followed by ` +N more` when others remain. Attempts retain all words in `unclassified`.
Registry rows expose these plus all-attempt `result.json.tokens` (`in`, `cached`, `out`; unknown stays null) and `turns`.
The backend returns worker strings verbatim as JSON data; the built React client renders Markdown without raw HTML.
Session detail reads the full final answer from the result, independently of activity capture limits.
For done answers longer than the Notify display cap (4000 characters), registry rows expose `full_answer`, the persisted `result.json` path.
`server.describe` and Notify's `wait` print it as `full answer: <path>`; the full contents remain in `summary.text`.
MCP `sessions` this/all uses creation time: newest first, seven days inclusive, at most 40 rows, with the omitted count;
the same filter applies to its file metadata. Page history is independent. No cost field is exposed.

The page is the committed build in `console/dist`, served at `/` and `/assets/*` by `delegate.web`; runtime needs no Node.
Missing build: 503 `console not built`. Static paths are confined to the build directory, and index responses use `no-store`.
`GET /api/ping` returns `root` and plugin `version`, without scanning sessions, and is the page-server identity probe.
`GET /api/overview` returns `now`, `root`, `quota` (null when absent), `rows`, `speed` and `issues`.
`GET /api/spend?days=30` groups all-attempt tokens by local creation day, role, model, harness and owner.
Spend and overview share a one-second registry snapshot; detail retains per-attempt diagnostics.
Rows include every live session or session created within 30 days, newest first, at most 500; activity summaries are cached by mtime/size.
`GET /api/session?id=<32 hex>&after=<line index>` adds full answer, brief (max 32,000 characters), activity, `next`, `capped`,
transcript, session directory and per-turn tokens. Offsets count complete physical lines, including corrupt lines; torn tails retry.
`capped` reports the worker's activity capture cap. Codex turns come only from result transcript paths, cached by path/mtime/size;
speed uses the seven-day median of output tokens divided by time since the previous valid token-count event, with sample count.
The first valid event supplies the time baseline; shared resumed transcripts contribute once.
Issues use the [console API contract](console-api.md) thresholds; global quota issues carry an empty `session` id.
`POST /api/stop` remains `{"session":"<id>"}` with an explicit same-origin header; there is no browser resume endpoint.
The HTML snapshot endpoint and Python HTML renderer are removed.

Workers receive script-selected sandbox choices, scrubbed credentials, repository instructions, and git/secret rules.
`routing.SANDBOX` defaults Codex and Claude to `open`; every OpenCode profile (opencode, deepseek, grok, zai) to `sandboxed`.
`models.json` overrides supplied harnesses; unknown names or values other than `open`/`sandboxed` fail with the offending harness key.
Codex open maps to `danger-full-access` regardless of role; sandboxed maps build to `workspace-write` (network disabled),
scout/think to `read-only`. Approvals remain `never`. The typed access policy carries the request's sandbox on launch and resume.
Claude retains `auto` permission mode and its private PreToolUse filter: the adapter exposes no equivalent safe sandbox switch.
OpenCode retains any-agent's mandatory command sandbox and pinned provider profiles. Unsupported mode changes for these harnesses fail
by name rather than reporting a mode that was not applied. The AI tool schema has no sandbox option.

Role semantics remain independent of mode: only build permits project writes. Claude's hook checks before execution.
For open Codex scout/think, detection is after the fact: the Codex exec adapter has no pre-execution hook.
The worker always binds read-only shell filtering to `not request.write`, retaining secret and git-write stream detection in every mode.
`shell.read_only_check` returns a typed fatal/unclassified/ok result. Claude and OpenCode deny unclassified commands before execution.
Only Codex's stream path continues unclassified commands (for example python3 or node), recording
`ran unclassified commands in read-only role: awk, python3` once per run. Assignments, shell keywords, case arms and bare globs
are removed before classification; commands inside those constructs are still checked. Explicit writes remain fatal.
Any-agent gates Codex's callback to `Cmd` events; file-change `Tool` events do not reach it. A fatal command asks the supervisor to stop
the worker but may already have executed. The existing git snapshots compare HEAD and branch, not ordinary working-tree file changes;
a non-write run with `git_violation` prepends `wrote files despite read-only role` to `problems`.
These text filters are accident filters, not credential isolation or guaranteed write prevention. A pre-execution command authorizer is
future work. Signals go through stream-proc only.
Read-only stops preserve detail with reason `read_only`, including git mutations, secret paths and foreign-process kills.
Build stops retain reasons `secrets` (actual path arguments) or `policy` (git/process rules).
Heredoc source, printed text and search expressions do not count as secret path arguments. Sessions and console show the stop detail.
`evidence.result_text` shares closing diagnostics between `server.describe` and `__main__.wait`: outcome reason, detail, problems,
and read-only recovery guidance. That guidance warns that commands may already have executed, asks for inspection before an authorized
new build run, offers final text for analysis, and states that plain resume keeps the restriction. Resume cannot change roles.

Dependencies are declared in `pyproject.toml` and locked in `uv.lock`; shelf packages come by immutable git tag;
no vendoring; the plugin starts through `launch.sh` and needs uv and git on the machine.
The launcher uses Python 3.12 and keeps its environment in the user cache, keyed by the install path and lock contents.
Workers and the page server inherit that interpreter through `sys.executable`. Notify commands quote it for the shell.
Hot upgrades require identical lock bytes; otherwise tool results request a reconnect.
