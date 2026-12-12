# Delegate integration

Delegate is independent of iorlas-task-loop. It no longer publishes runs or limits for the task-loop dashboard.

The stdio MCP entry point is `/bin/sh launch.sh`. Tools: `run`, `sessions`, `stop`, `resume`.
`run` accepts a brief, required role (`scout`, `build`, `think`) and optional model (alias, cataloged id or `harness:id`).
Roles map to low/mid/high tiers and low/medium/high effort; only `build` permits project writes.
At each launch, harness `effort_levels(model)` validates role effort against known capabilities (Codex reads its model cache).
Unknown capabilities pass through. Known capabilities use the nearest offered low/medium/high level; ties prefer lower effort.
Vendor-only levels are never selected for roles; a known list with no role level fails before launch.
Every file write, including a report, requires build. `policy.instructions(cwd, write)` appends the scout/think output contract
after project instructions: return the whole result as final text, never edit files or run repository bookkeeping/task trackers,
and supply requested file contents with an explicit statement that they could not be saved. Build keeps its existing contract.
Ordered catalog aliases in `src/delegate/routing.py` define each tier. Installed, supported, login-ready models qualify;
Pi instead admits an exact CLI pin with provider login explicitly unverified (see below).
DeepSeek also requires the exact zero-price model check. No ready model fails before launch, naming each candidate and its reason.
Optional machine-local `app_dirs.config_dir("delegate")/models.json`:
`{"tiers":{"high":["astra","sol"]},"sandbox":{"codex":"open"}}`. Both objects are optional; one loader validates the file.
Only supplied tiers override defaults; empty lists disable tiers. Unknown aliases or tier names fail, as do duplicate aliases within a tier.
Models absent from every effective tier are unavailable except explicitly requested Pi models.
`sessions scope=models` reports membership, effective lists and sandbox modes.

A named model selects its highest containing tier and starts first when ready; an uncataloged `harness:id` uses the role's tier.
Unavailable models are skipped; quota/credit failures classified by any-agent advance through the remaining ready models
in the same tier, each at most once. Other failures stop. The fallback queue stores `(harness, model)` pairs, including
alternates on the same harness. Readiness is checked again before each launch; a newly unavailable candidate also advances.
`finish_attempt` owns execution classification, transcript export and cleanup. Delegate projects its typed problems
into JSON with stage, exception type and message, retaining the existing human diagnostics and policy reason remapping.
A separately observed final answer survives ordinary post-processing failures; a policy hit suppresses that recovery.
Any-agent 0.29.0 reports summary-construction failures with stage `summary`, preserving raw execution evidence.
Without a final answer the attempt stays failed. Delegate retains `summary` when it carries answer text, output tail,
a measured return code (including zero), vendor reference or reported token counts; an empty summary is omitted.
This projection applies to the session result, its `attempts` copies and persisted attempt records.
Each attempt saves its outcome, vendor ref, usage and transcript information after cleanup, before fallback.
An uncertain write is read back before fallback; a missing or different record ends the session as unknown without replaying it.
Final session publication reads back uncertain state/result writes and retries once when the expected record is absent.
An unreconciled publication failure records a persistence error with unknown state; `result.json` remains the completion marker.
Cancellation persists the interrupted attempt and finalizes the session before propagating, including cleanup failures.
Readiness evidence admits ready candidates and explicitly unverified Pi only; other unverified candidates are rejected. A fallback receives the prior attempt's
result and is instructed to inspect any partial work before continuing. Resume pins the last selected harness/model/ref;
it does not reroute. Generic OpenCode has an empty model suggestion (native default); named providers retain fixed IDs.

Pi uses any-agent 0.29.0's `PiHarness` and `PiAccess(trust_project=False)`. All shelf sources now share the immutable
`any-agent-v0.30.0` tag: it contains the latest tagged app-dirs 0.3.0, atomic-io 0.5.0, child-env 0.5.0,
process-lock 0.6.0, stream-proc 0.20.0 and any-shell-policy 0.2.1, keeping workspace dependency sources coherent.
`model="pi"` selects the native provider/model; `model="pi:provider/model-id"` passes that id through unchanged.
Pi is absent from default tiers. An explicit request outside configured tiers starts with Pi and falls back within the role's tier.
Shared `any_agent.readiness.readiness` finds the executable through the injected PATH and enforces the Pi 1.8.0 pin,
the exact version documented by shelf. Missing executables, unknown versions and version drift fail before launch.
Pi's provider-independent login probe returns `None`; this means ready with a visible `provider login unverified` warning,
not a failed login. A definite negative probe still fails. The first request surfaces provider authentication errors as an attempt
failure, without credential inspection or a setup prompt. No authenticated canary is implied by readiness.

Pi has no built-in sandbox. Its only models.json mode is `open`; `sandboxed` is rejected by harness name.
Routing sends an empty LaunchInputs sandbox and explicit PiAccess; it grants no filesystem, network or process isolation.
The adapter uses `--no-approve`, disables extensions/MCP/skills/prompt templates/themes and selects reading tools for scout/think,
adding bash/edit/write for build. Project trust and these tool lists are not isolation. The role contract is unchanged.
The factory broadens shelf's Tool-only policy event gate to include Cmd events, so bash and file-tool starts both reach delegate's
after-the-fact stream filter. Pi tool arguments remain JSON in activity; policy extracts only their path, not content or search patterns.
As for Codex, command text findings record problems; actual secret-path arguments and foreign-process kills request stop.
File edits are observations, not grounds to terminate. Reads may already have happened when a tool event is observed.
Final file/ref snapshots still apply. Fresh/resumed launches retain the same access and role; native JSONL transcript lookup,
settlement and usage accounting are owned by shelf.

Registry data lives under `app_dirs.data_dir("delegate")` (`DELEGATE_DATA_DIR` overrides it).
`CLAUDE_CODE_SESSION_ID` identifies the parent; absence is explicitly `unscoped`.
Tool results include parent id, transcript path or unavailability reason, and activity file path.
The JSON console API and Host/Origin-protected loopback page read the same registry.
MCP EOF or termination leaves the detached page listener and each finite supervisor running.
Stop validates native PID/start/boot identity through stream-proc; unknown identity is never permission to signal.
A missing result never means success. Strong custody after supervisor SIGKILL remains a shelf limitation.
Gone workers get up to 60 seconds for a matching supervisor to finalize; when the supervisor is gone too, the registry grace is two seconds. Resume waits until the supervisor no longer matches.

Evidence uses any-agent 0.29.0's `Timeline(output_cap=1500)`: finished command records carry `out` (tail), `out_cut`, and
`reason`, classified from the full reported output before truncation. Codex supplies combined stdout/stderr as seen by the AI;
delegate does not capture a second raw command stream. The existing session activity byte cap still applies.
Any-agent's `command_exit` computes typed command meanings from full command/output before display truncation;
its `Timeline` persists `CommandReason` values, including benign `no_match`, `differs` and `false`.
Delegate decodes activities and uses `fold_commands` to retain the latest finished record per scoped attempt id;
id-less records remain distinct. `Activity.exit_meaning.kind` determines failures without reinterpreting stored tails.
The console exposes the recorded reason unchanged. Delegate owns diagnostic prose, persistence and retention.
At finish, recorded command evidence produces up to five diagnostic `problems` strings in `result.json`,
without changing `done` to `failed`.
Codex stream policy adds one `command policy findings: ...` summary per run, independently of that cap. Findings are deduplicated across
attempts in first-seen order; at most five appear, followed by ` +N more`. Each attempt retains up to 100 findings of 160 characters
in `policy_findings`; full commands are not copied into these diagnostics.
Registry rows expose these plus all-attempt `result.json.tokens` (`in`, `cached`, `out`; unknown stays null) and `turns`.
The backend returns worker strings verbatim as JSON data; the built React client renders Markdown without raw HTML.
Session detail reads the full final answer from the result, independently of activity capture limits.
For done answers longer than the Notify display cap (4000 characters), registry rows expose `full_answer`, the persisted `result.json` path.
`server.describe` and Notify's `wait` print it as `full answer: <path>`; the full contents remain in `summary.text`.
MCP `sessions` uses creation time, newest first: `scope=this` shows the newest 10 within seven days inclusive,
with an omitted count; `scope=all` includes every owner and all history. File metadata uses the same filter.
Page history is independent. No cost field is exposed.

Completion has two channels: background Notify when the calling AI runs the command, and the script-owned
``Finished since you last looked: ... Run `sessions` for details.`` prefix checked before every tool call, including errors
and `scope=models`. An unreported run is terminal (`done`, `failed`, `stopped`, `interrupted`), has the calling registry's
`parent_id` (the `scope=this` key), ended within seven days and strictly after the owner's `since` timestamp,
and has no session-directory `reported` marker. On the first tool call, `Registry.since` atomically writes the current time
to `sessions/<parent>/since` under an owner lock; competing servers preserve the same seed. Earlier completions stay silent,
while runs started before the seed but ended afterward qualify. Each owner has its own independent seed.
Reconciled interruptions use `interrupted_at` when `ended_at` is absent. The prefix uses shared problems text,
caps each entry at 160 characters and excludes full-answer paths and recovery prose. Full diagnostics and paths remain in
sessions and Notify output. It lists at most five runs and counts the remainder with ` +N more`.
It cannot include the run the call is about to launch;
stop still returns its ordinary session description. The prefix is independent of the session-list filter;
a newly ended, older-created run can appear there alone.
`Registry.reported` checks and atomically writes the marker under the session lock before the result returns;
concurrent callers cannot claim the same prefix entry. Notify's `wait` marks only terminal output, never `unknown` or a timeout.
Resume creates a new directory and clears its marker; the prior run's acknowledgement remains intact.
There is a delivery race: a process crash or lost response after marking but before the host receives the result can lose
the notice. No host acknowledgement exists; `sessions` still retains the run. A completion after the initial scan waits
for the next tool call. Neither channel changes tool descriptions, schemas or the standing token budget.

The page is the committed build in `console/dist`, served at `/` and `/assets/*` by `delegate.web`; runtime needs no Node.
Missing build: 503 `console not built`. Static paths are confined to the build directory, and index responses use `no-store`.
`GET /api/ping` returns `root` and plugin `version`, without scanning sessions, and is the page-server identity probe.
`GET /api/overview` returns `now`, `root`, `quota` (null when absent), `rows`, `speed` and `issues`.
`GET /api/spend?days=30` groups all-attempt tokens by local creation day, role, model, harness and owner.
Spend and overview share a one-second registry snapshot; detail retains per-attempt diagnostics.
Rows include every live session plus the newest 500 non-live sessions created within 30 days, combined newest first.
Active sessions do not consume the history cap; `history_truncated` and `history_omitted` report omitted history.
Activity summaries are cached by mtime/size.
`GET /api/session?id=<32 hex>&after=<line index>` adds full answer, brief (max 32,000 characters), activity, `next`, `capped`,
transcript, session directory and per-turn tokens. Offsets count complete physical lines, including corrupt lines; torn tails retry.
`capped` reports the worker's activity capture cap. Codex turns come only from result transcript paths, cached by path/mtime/size;
any-agent 0.28.1 owns `rollout_turns` parsing, repeated-total deduplication, per-report model attribution and measured durations.
Speed uses the seven-day median of output tokens divided by each report’s positive duration, with sample count;
this includes tool/idle time. Missing durations or output supply no sample; shared resumed transcripts contribute once.
Quota discovery and labels stay in delegate; `quota_windows` validates each window independently and delegate selects the newest
event timestamp across discovered tails. Invalid/nonfinite windows disappear; unreadable rollouts are skipped.
Workers project `Summary.usage()` into per-attempt tokens and `usage_incomplete`. Registry and spend use `sum_usage`: any missing
count makes that aggregate field null. Explicit incomplete usage keeps measured lower bounds and its marker; unknown
completeness remains null. The console displays unknown counts/shares and labels incomplete lower bounds.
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

Any-agent 0.30.0's `CodexAccess.policy_hook` supplies delegate's absolute Python interpreter and policy script with
`--codex` (plus `--read-only` for scout/think), using `PolicyHook(on_failure="block")`. Verified with Codex CLI 0.177.3,
fresh and resumed exec install the same synchronous PreToolUse filter without changing the requested sandbox.
`hook_input` normalizes shell/patch payloads; delegate reuses its secret-path, foreign-process and Git-mutation rules
for every role. Scout/think deny every patch and shell checks classified `fatal`; `unclassified` commands such as Python
remain allowed and the stream/snapshot paths still record observations. Patch paths include additions, updates, deletions and moves.
Denials write `deny(reason)` JSON with exit zero; invalid input/internal failures exit nonzero so the harness blocks.
Shelf isolates hook configuration from user/project hooks and disables plugins; managed hooks remain authoritative.
The hook is an accident filter: hosted/specialized tools and later `write_stdin` input lack full hook coverage.
The interpreter and script must remain available. Re-run `tests/live/codex_hook.py` when upgrading the CLI.

Role semantics remain independent of mode: only build permits project writes. Text heuristics may block only before execution
(Codex/Claude PreToolUse and OpenCode), where a false positive denies one command and lets the worker adapt. Codex's stream callback runs
after the command has already run: every read-only-filter finding, including redirection, substitution, unknown commands and write verbs,
only records a problem and never ends the run. Git-write text findings likewise only record after execution, including for build.
After-the-fact stops require hard evidence: an actual secret-path argument, a foreign-process kill, or a verified filesystem change.
Currently only secret-path arguments and foreign-process kills stop a Codex run. Verified file changes record problems and leave state
and outcome unchanged. Signals go through stream-proc only; text filters are accident filters, not isolation or guaranteed prevention.

`any_shell_policy.read_only_check` returns fatal/unclassified/ok for pre-execution authorization. Heredoc bodies and quoted
comparison operators are data. Executable substitutions are recursively checked with the same classifier. Assignments, shell keywords, case arms and bare
globs are removed before classification; commands inside those constructs are still checked. The stream path records all non-ok results.
Any-agent gates Codex's callback to `Cmd` events; file-change `Tool` events do not reach it. Tool reports alone are not verified writes.
Read-only hard stops preserve reason `read_only`; build hard stops retain `secrets` or `policy` for foreign-process kills.

`git.snapshot` owns before/after observations. It retains cwd HEAD/branch metadata and, for non-write runs, uses
`git status --porcelain=v1 -z --untracked-files=all` scoped to cwd, with optional index locking disabled. Dirty paths include mtime/size
so editing an already-dirty file is visible. Outside a repository it scans cwd mtime/size. Both paths ignore `.git`, `node_modules`,
`__pycache__`, `.venv` and retain at most 20,000 files. Capped scans compare only retained paths present in both snapshots; unreadable
snapshots do not invent changes. Changes beyond the cap, ignored paths and writes reverted before the final snapshot may be missed.
`git_violation` still describes HEAD/branch changes. Observed file or ref changes prepend
`files changed in the working tree during a read-only run: <up to 5 paths> +N more; may not come from this worker` (refs alone omit paths), without changing state or outcome.
Concurrent changes are reported as observations without attributing them to the worker.

`tests/fixtures/read_only_corpus.jsonl` contains sanitized real command starts from local session activity. Refresh manually with
`python tests/harvest_read_only_corpus.py`: only scout/think requests or results with an empty problems list qualify. Commands are
deduplicated, complete and at most 600 characters; secret-path text, credential/token patterns, other home paths and foreign kills are
excluded, with at most 300 retained commands. The corpus checks that stream classification never ends a run; separate pre-execution
tests still deny known writes and foreign-process kills.
Heredoc source, printed text and search expressions do not count as secret path arguments. Sessions and console show the stop detail.
`evidence.result_text` shares closing diagnostics between `server.describe` and `__main__.wait`: outcome reason, detail, problems,
and read-only recovery guidance. That guidance warns that commands may already have executed, asks for inspection before an authorized
new build run, offers final text for analysis, and states that plain resume keeps the restriction. Resume cannot change roles.

Dependencies are declared in `pyproject.toml` and locked in `uv.lock`; shelf packages come by immutable git tag;
no vendoring; the plugin starts through `launch.sh` and needs uv and git on the machine.
The launcher uses Python 3.12 and keeps its environment in the user cache, keyed by the install path and lock contents.
Workers and the page server inherit that interpreter through `sys.executable`. Notify commands quote it for the shell.
Hot upgrades require identical lock bytes; otherwise tool results request a reconnect.
