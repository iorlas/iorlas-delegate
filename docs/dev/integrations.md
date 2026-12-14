# Delegate integration

Delegate is independent of iorlas-task-loop. It no longer publishes runs or limits for the task-loop dashboard.

The [README](../../README.md) owns installation, tool usage, roles, model selection and machine-local configuration.

At each launch, harness `effort_levels(model)` validates role effort against known capabilities (Codex reads its model cache).
Unknown capabilities pass through. Known capabilities use the nearest offered low/medium/high level; ties prefer lower effort.
Vendor-only levels are never selected for roles; a known list with no role level fails before launch.
`policy.instructions(cwd, write)` appends the role's output contract after project instructions.
Workers receive an absolute saved-brief reference to reread after compaction and before final delivery, checking acceptance criteria
and WHAT ELSE. Codex pins it in `developer_instructions`, Claude/Pi in the system prompt, OpenCode in the task prompt.
Resume with new instructions retains a reference to the prior saved brief.
Codex uses `CodexAccess.compaction_token_limit=250_000` for fresh and resumed attempts; its model context window stays native.
Fresh Claude launches format the internal attempt UUID with dashes for the vendor; stored internal ids and resume refs are unchanged.
Installed, supported, login-ready models qualify; Pi instead admits an exact CLI pin with provider login unverified.
DeepSeek also requires the exact zero-price model check. Release evidence uses any-agent’s bounded public lookup
and one-hour cache (including offline misses); it never changes admission.
`sessions scope=models` groups installed/latest/behind/upgrade advice by CLI, sharing OpenCode profiles. Pinned harnesses show their pin and pinned install command instead of latest/behind advice.
Attempts and results retain `harness_version` (stream evidence first, readiness fallback) and typed `harness_update` evidence.
Unsupported-model failures retain the vendor error and report the installed CLI, exact upgrade command and retry advice.
Readiness is checked again before each launch;
a newly unavailable candidate in a role-only request advances through the fallback queue.
Explicit requests have no fallback; the attempt checks that its harness/model matches the requested selector before execution. The queue stores `(harness, model)` pairs,
including alternates on the same harness; only quota/credit execution failures advance it. Other failures stop.
`finish_attempt` owns execution classification, transcript export and cleanup. Delegate projects its typed problems
into JSON with stage, exception type and message, retaining the existing human diagnostics and policy reason remapping.
A separately observed final answer survives ordinary post-processing failures; a policy hit suppresses that recovery.
Any-agent reports summary-construction failures with stage `summary`, preserving raw execution evidence.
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

All shelf sources share the immutable
`any-agent-v0.35.0` tag: it contains app-dirs 0.3.0, atomic-io 0.5.0, child-env 0.5.0,
process-lock 0.7.0, stream-proc 0.20.1 and any-shell-policy 0.2.2, keeping workspace dependency sources coherent.
Any-agent's `run` uses `harness.limits` from `Limits.for_harness`; results, wait and console retain the hung detail, while sessions lists `hung`.

## Project instructions

AGENTS.md is the single instruction file. CLAUDE.md contains only `@AGENTS.md`, importing that source without duplicating its text.
Claude Code sessions that read only CLAUDE.md therefore receive the complete project instructions, including in nested worktrees.
Blueprint 0.43.7 accepts this import-only layout; no owner override or waiver is needed.

## Pi integration

The Qwen aliases target provider `m5`: `qwen` selects `m5/qwen4-oq4e` (the stable lane),
and `qwen-open` selects `m5/qwen4-uncensored`. The latter's models line warns against unattended or write roles;
this is usage advice, not a verified claim about refusal behavior. Both share Pi's readiness and open access below.

Pi uses `PiHarness` and `PiAccess(trust_project=False)`.
Shared `any_agent.readiness.readiness` finds the executable through the injected PATH and enforces the Pi pin from any-agent (currently 1.10.0),
the exact version documented by shelf. Upgrade Pi with `pi update`.
Missing executables, unknown versions and version drift fail before launch.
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

## Provider concurrency

The machine-local `models.json` provider schema and example live in the [README](../../README.md).
Before an attempt, its supervisor polls non-blocking exclusive `fcntl.flock` slots at
`<data dir>/limits/<provider>.<slot>.lock`, sleeping 100 ms between passes. All owners share these slots.
The supervisor retains its slot through fallback attempts on the same provider, releases it before switching providers,
and closes it on completion or cancellation. Descriptors are not inherited by harness workers; supervisor death releases
its lock through the OS. Lock files remain as empty coordination points, without PID records or stale-lock cleanup.
A surviving worker after supervisor SIGKILL remains subject to the custody limitation below.
While queued, `state=launching` retains the existing `reason` field; sessions, wait and console expose it.
The watchdog starts only inside `agent.run`, after acquisition. Waiting never advances the fallback queue.
Stop marks a queued session for cancellation; its supervisor observes that flag on the next poll and publishes `stopped`.
No providers configured means no concurrency cap. Ordering is not guaranteed FIFO.

## Registry and evidence

Registry data lives under `app_dirs.data_dir("delegate")` (`DELEGATE_DATA_DIR` overrides it).
Owner selection follows the [README](../../README.md); the registry stores it as `parent_id`.
Tool results include parent id, transcript path or unavailability reason, and activity file path.
The JSON console API and Host/Origin-protected loopback page read the same registry.
MCP EOF or termination leaves the detached page listener and each finite supervisor running.
Stop validates native PID/start/boot identity through stream-proc; unknown identity is never permission to signal.
A missing result never means success. Strong custody after supervisor SIGKILL remains a shelf limitation.
Gone workers get up to 60 seconds for a matching supervisor to finalize; when the supervisor is gone too, the registry grace is two seconds. `server.Server.resume` also rejects a matching supervisor or a surviving/unknown harness worker.

Evidence uses any-agent's `Timeline(output_cap=1500)`: finished command records carry `out` (tail), `out_cut`, and
`reason`, classified from the full reported output before truncation. Codex supplies combined stdout/stderr as seen by the AI;
delegate does not capture a second raw command stream. The existing session activity byte cap still applies.
Any-agent's `command_exit` computes typed command meanings from full command/output before display truncation;
its `Timeline` persists `CommandReason` values, including benign `no_match`, `differs` and `false`.
Delegate decodes activities and uses `fold_commands` to retain the latest finished record per scoped attempt id;
id-less records remain distinct. `Activity.exit_meaning.kind` determines failures without reinterpreting stored tails.
The console exposes the recorded reason unchanged. Delegate owns diagnostic prose, persistence and retention. Typed `missing_module` failures render as `Python module unavailable: X` from `Activity.module`; absent executables retain `missing tool`.
Activity strings are redacted through `activity.redact` before truncation/persistence and at the shared JSONL read boundary,
covering console display and JSON export of older records. See [manual stored-activity scrub](activity-redaction.md).
At finish, recorded command evidence produces up to five diagnostic `problems` strings in `result.json`,
without changing `done` to `failed`.
Codex stream policy adds one `command policy findings: ...` summary per run, independently of that cap. Findings are deduplicated across
attempts in first-seen order; at most five appear, followed by ` +N more`. Each attempt retains up to 100 findings of 160 characters
in `policy_findings`; full commands are not copied into these diagnostics.
Registry rows expose these plus all-attempt `result.json.tokens` (`in`, `cached`, `out`; unknown stays null) and `turns`.
The backend returns worker strings verbatim as JSON data; the built React client renders Markdown without raw HTML.
Session detail reads the full final answer from the result, independently of activity capture limits.
Registry rows expose `full_answer` for the long-answer recovery described in the [README](../../README.md).
MCP list file metadata follows the session filter described in the [README](../../README.md). No cost field is exposed.

## Completion delivery

The plugin's `hooks/hooks.json` registers one Stop command for Claude Code and local Codex.
[Claude's hook reference](https://code.claude.com/docs/en/hooks#stop) documents `session_id`, `transcript_path`,
`stop_hook_active` and the exit-0 JSON `{decision: "block", reason: "..."}` contract.
[Codex's hook reference](https://developers.openai.com/codex/hooks) documents the same Stop contract,
plugin `hooks/hooks.json` discovery and `CLAUDE_PLUGIN_ROOT` compatibility. Codex requires hook review/trust.
The existing worker policy installer uses invocation-local Codex `hooks.PreToolUse` with plugins disabled;
it protects tool execution and does not install coordinator hooks. The bundled Stop hook guards enabled plugin hosts.
`hooks/stop.py` validates a UUID owner from stdin, then runs only that owner's `watch-check` offline with a 700 ms deadline.
It never opens `transcript_path`. A repeated Stop pass warns on stderr instead of blocking, and every error fails open.
Other hosts retain result warnings plus watch/follow. Actual host continuation needs verification after plugin install;
the CLI protocol tests alone do not establish that the host honors the decision.


The [README Watch flow](../../README.md#watch-flow) owns the agent recipe and measured host support.
`server.py watch [--owner ID-OR-LABEL] [--timeout SECONDS]` uses the same owner resolution as `sessions scope=this`.
Watch polls at most once per second and prints one line containing every event in that poll.
One-shot exits on the first batch; `--follow` shares the same claim loop and cursor, continuing until quiet or timeout.
Follow reports active-ID changes, bounds status lines to 160 characters, and optionally emits `--heartbeat MIN` summaries
(minimum five minutes). It exits 0 when no active sessions remain, or 2 at its default 30-minute timeout; event failures do not end it.
It reports terminal transitions after startup plus unreported terminal results from the preceding 30 minutes.
Already-stuck sessions at startup remain silent until activity resumes and they become stuck again.
An owner-locked atomic `sessions/<parent>/watch.json` cursor stores session-id/state event ids and a time floor.
It retains at most 1024 ids and advances the floor before eviction, preventing replay after re-arming.
Watch claims are independent of MCP's `reported` markers; a completion observed after startup still qualifies if MCP reported it.
A cursor claim before stdout has the same crash-before-delivery limitation as completion markers below.
Exit 0 means done/stopped/interrupted; 1 means failed/stuck (including mixed batches); 2 means timeout (`no events`, default six hours).

`watch.stuck` is the shared pure predicate for Watch, wait, sessions and the console JSON `stuck` boolean.
Running, nonqueued launching and verification phases qualify after ten minutes without activity-file progress,
capped at 90% of the harness silence limit (first-event limit for launching). Queued provider sessions never qualify.
`DELEGATE_STUCK_AFTER_S` is a positive finite diagnostic override. File modification time, falling back to admission/creation time,
is the activity clock; long tool calls and capped activity logs can therefore be judged stuck. No worker is stopped automatically.
`wait ID` prints the same stuck line and exits 1. MCP schemas/descriptions and worker execution are unchanged.

Completion also has the retained background Notify and the script-owned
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

## Console integration

The [README Console API](../../README.md) owns endpoints and retention. `delegate.web` confines static paths
to the build directory; index responses use `no-store`. The ping identity probe does not scan sessions.
Overview returns null quota when absent.
Spend and overview share a one-second registry snapshot; detail retains per-attempt diagnostics.
`history_truncated` and `history_omitted` report omitted history.
Activity summaries are cached by mtime/size.
Session detail also returns `next`, `capped`, transcript and session directory.
Offsets count complete physical lines, including corrupt lines; torn tails retry.
`capped` reports the worker's activity capture cap. Codex turns come only from result transcript paths, cached by path/mtime/size;
any-agent owns `rollout_turns` parsing, repeated-total deduplication, per-report model attribution and measured durations.
Speed uses the seven-day median of output tokens divided by each report’s positive duration, with sample count;
this includes tool/idle time. Missing durations or output supply no sample; shared resumed transcripts contribute once.
Quota discovery and labels stay in delegate; `quota_windows` validates each window independently and delegate selects the newest
event timestamp across discovered tails. Invalid/nonfinite windows disappear; unreadable rollouts are skipped.
Any-agent 0.34.0 supplies per-invocation `Summary.usage()` counts; `.cumulative` is thread history and is never summed.
Workers project those counts into per-attempt tokens and `usage_incomplete`.
Results stored before this pin bump retain their original numbers: resumed Codex totals can be overcounted. No migration is performed. Registry session totals use `sum_usage`: any missing count makes that aggregate field null.
Spend groups sum known counts as lower bounds, marking missing counts incomplete; an entirely unknown field remains null.
Explicit incomplete usage keeps measured lower bounds and its marker; unknown completeness remains null. The console displays unknown counts/shares and labels incomplete lower bounds.
Issues use the [console API contract](console-api.md) thresholds; global quota issues carry an empty `session` id.
The HTML snapshot endpoint and Python HTML renderer are removed.

## Worker policy

Workers receive script-selected sandbox choices, a scrubbed environment, repository instructions, and git/secret rules.
For a linked worktree of an existing non-bare checkout, `environment.worktree_env` adds only existing, non-symlink
`mise.toml`, `.mise.toml` and `.config/mise.toml` files at the exact requested cwd to the child's `MISE_TRUSTED_CONFIG_PATHS`.
Git's common-directory layout and backlink must agree. No parent, worktree root above cwd, sibling, or directory-wide
trust is added; inherited owner grants remain. This is per attempt (including fallback and resume), never persistent `mise trust`.
The threat model assumes the owner chose this cwd in a repository whose code they already trust: mise config can execute code.
A linked worktree is not proof of safe contents. Do not select a worktree containing untrusted changes, including downloaded code.
Ordinary downloaded checkouts, non-Git directories and bare repositories receive no automatic grant; inspect their config and
run `mise trust <config-file>` yourself when appropriate. The repository cannot grant trust from its own never-trusted config.

### Current access guarantees

`routing.SANDBOX` defaults Codex build and Claude to `open`; every OpenCode profile (opencode, deepseek, grok, zai) to `sandboxed`.
`models.json` overrides supplied harnesses; unknown names or values other than `open`/`sandboxed` fail with the offending harness key.
Codex build uses `danger-full-access` by default (`sandbox.codex = open`); `sandboxed` selects `workspace-write` with network disabled.
Codex scout/think always force `read-only`, regardless of mode. Fallback applies the same mode; resume retains the saved sandbox.
Approvals remain `never`. Verification ownership and limits live in [Verification receipts](verification.md).
The typed access policy carries the effective sandbox on launch and resume; launch failures never retry open.
State, result and each attempt retain the Codex `sandbox`; other harnesses leave it empty.
Sessions and console Info display the effective mode; Info’s Raw fields retain every attempt.
Claude retains `auto` permission mode; `policy.inputs` installs its private PreToolUse filter with the strict
read-only command whitelist for scout/think. The adapter exposes no equivalent safe sandbox switch.
`harnesses.make` configures OpenCode profiles with any-agent's macOS `sandbox-exec` command sandbox; named providers retain pinned profiles.
The shell sandbox denies outbound IP network access and configured credential paths. Build shells may write in cwd,
temporary directories, caches and launcher-managed roots. Scout/think shells restrict cwd writes to `.scratch`,
while still allowing temporary, cache and launcher-root writes outside cwd. Device paths are exempt from the write restriction.
OpenCode's permission table denies edit tools for scout/think, credential reads, web fetch/search and task delegation,
and restricts external-directory access. OpenCode itself stays outside the shell sandbox to reach its model provider.
There is no strict `read_only_check` pre-execution whitelist for OpenCode shell commands; its delegate callback sees
completed commands (`CmdEnd`), not a synchronous authorization hook.
Unsupported mode changes for Claude/OpenCode fail by name. The AI tool schema has no sandbox option.

`policy.inputs` configures `CodexAccess.policy_hook` to call delegate's absolute Python interpreter and policy script with
`--codex` (plus `--read-only` for scout/think), using `PolicyHook(on_failure="block")`. Verified with Codex CLI 0.177.3,
fresh and resumed exec install the same synchronous PreToolUse filter without changing the requested sandbox.
`hook_input` normalizes shell/patch payloads; delegate reuses its secret-path, foreign-process and Git-mutation rules
for every role. Scout/think deny every patch and shell checks classified `fatal`; `unclassified` commands such as Python
remain allowed and the stream/snapshot paths still record observations. Patch paths include additions, updates, deletions and moves.
Denials write `deny(reason)` JSON with exit zero; invalid input/internal failures exit nonzero so the harness blocks.
Codex and Claude hooks append bounded, redacted refusal receipts to the session's `policy-blocks.jsonl` (0600),
using per-attempt launch environment paths. Closing diagnostics count these as `blocked by policy`.
Only exact attempt-scoped tool-use IDs exclude refused commands from execution failure counts; missing IDs leave those counts unchanged.
Command heads are display data, never matching evidence. Stream policy findings and snapshot observations remain separate diagnostics.
Shelf isolates hook configuration from user/project hooks and disables plugins; managed hooks remain authoritative.
The hook is an accident filter: hosted/specialized tools and later `write_stdin` input lack full hook coverage.
The interpreter and script must remain available. Re-run `tests/live/codex_hook.py` when upgrading the CLI.

### Observations after execution

Role semantics remain independent of sandbox mode. Pre-execution denials let the worker adapt.
`policy.stream_policy`, selected by `worker.run_attempt` for Codex and Pi, runs
after the command has already run: every read-only-filter finding, including redirection, substitution, unknown commands and write verbs,
only records a problem and never ends the run. Git-write text findings likewise only record after execution, including for build.
After-the-fact stops require an actual secret-path argument or a foreign-process kill. Verified file changes record problems and leave state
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
HEAD/branch changes are included in the same observation. Observed file or ref changes prepend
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

The launcher environment and hot-upgrade behavior are described in the [README](../../README.md).
This pin bump changes the lock bytes, so running sessions must restart to load it.
Workers and the page server inherit `sys.executable`; Notify commands quote it for the shell.
Shell parsing/classification lives in `any_shell_policy`; there are no local `shell.py` or `matchers.py` modules.
