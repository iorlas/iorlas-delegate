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
`list scope=models` groups installed/latest/behind/upgrade advice by CLI, sharing OpenCode profiles. Pinned harnesses show their pin and pinned install command instead of latest/behind advice.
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
Readiness evidence admits ready candidates and explicitly unverified Pi only; other unverified candidates are rejected. A fallback receives a
handoff to inspect partial work plus up to 300 redacted characters of the unavailability reason, without the full prior result. Resume pins the last selected harness/model/ref;
it does not reroute. Generic OpenCode has an empty model suggestion (native default); named providers retain fixed IDs.

All shelf sources share the immutable
`any-agent-v0.40.0` tag: it contains app-dirs 0.3.0, atomic-io 0.5.0, child-env 0.5.0,
process-lock 0.7.0, stream-proc 0.20.1 and any-shell-policy 0.2.2, keeping workspace dependency sources coherent.
Any-agent's `run` uses `harness.limits` from `Limits.for_harness`; results, tasks and console retain the hung detail, while `list` shows `hung`.

## Project lanes (Stage 1)

Optional machine-local `app_dirs.config_dir("delegate")/lanes.json` defines exclusive Claude lanes and routes:
```json
{
  "lanes": {
    "acme-api": {"harness": "claude", "kind": "api_key", "credential": {"env": "ACME_AUTH"}},
    "personal-sub": {"harness": "claude", "kind": "subscription"}
  },
  "routes": {
    "acme": {"pinned": true, "steps": [{"lane": "acme-api"}]},
    "personal": {"pinned": true, "steps": [{"lane": "personal-sub"}]}
  }
}
```
Project selection lives only in the adjacent `projects.json`:
```json
{"projects": {"/work/acme": {"route": "acme"}, "/work/personal": {"route": "personal"}}}
```
Canonical cwd selects the longest directory-component prefix after resolving symlinks. Configured machines reject unmatched
projects (also if `projects.json` is absent), duplicate canonical paths and unknown fields. A rule without `route` uses native routing;
without either file native routing continues. Per-role tiers and explicit escalation live in
[project policy](../../README.md#project-policy). Every route is exclusive even with
`pinned: false`; tier order is retained within Claude and explicit models obey the same boundary. Single-step routes fail visibly on
exhaustion or unavailable launch. Ordered routes follow the advance rules below. Subscription uses the selected CLI login.
API credentials reference only an uppercase environment variable name. Supervisors retain their private environment;
general children, verifiers, snapshots, console and unrelated probes drop every configured source. Readiness checks CLI/version
and key presence with a placeholder, never the real key; it makes no authenticated API canary. Only harness launch resolves the
selected source through `LaunchInputs.auth` and `api_key_env`. Missing keys fail with the variable name only.
Session identity retains the route; launch retains lane name and kind. The request retains the source name for binding checks.
Resume and launch reject changed/removed bindings, including changed source names and project selection. Resolved values are
redacted from Delegate records and activity. Credential helpers and keychain references remain deferred and rejected;
subscription login folders use `login_dir` as described below.

### Training consent

Matched project rules default to `"allow_training": false`; `unknown` counts as may-train, like `yes`.
The user, not Delegate, asserts the training fact for their accounts. Example lane in `lanes.json`:
`{"harness": "claude", "kind": "subscription", "training": "no"}`.
In `projects.json`, use `"/work/client": {"route": "client", "allow_training": false}` and
`"/work/own": {"allow_training": true}`. Without a bound lane, `models.json` accepts
`{"training": {"codex": "no"}}` when the account's terms justify it.
`projects.training` resolves lane fact, then machine override, then catalog default, then `unknown`.
`projects.check` enforces consent for routing, explicit models, fallback and admission, including pinned resumes;
role-only candidates are skipped before readiness probes. Admission rechecks current configuration before launch.
No matched rule leaves native routing unchanged; no interactive consent prompt is used.
See [training consent](../../README.md#training-consent) for complete configuration examples and catalog defaults.

### Sign in a client login

Workers use the `claude` command-line login, NOT the Claude Desktop app. Desktop sign-ins are separate.
Use one login folder per account. Choose an absolute path and keep the same path string forever:
do not use `~` or a symlink. `$HOME` below expands to an absolute path in your terminal.

1. Create the folder:
   ```sh
   mkdir -p $HOME/.claude-dataart
   ```
2. Sign in with the **CLIENT's account** in the browser:
   ```sh
   CLAUDE_CONFIG_DIR="$HOME/.claude-dataart" env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN -u CLAUDE_CODE_OAUTH_TOKEN claude auth login
   ```
   Add `--sso` if the client uses SSO. If it points you to `/login`, run
   `CLAUDE_CONFIG_DIR="$HOME/.claude-dataart" claude` and type `/login`.
3. Check the login:
   ```sh
   CLAUDE_CONFIG_DIR="$HOME/.claude-dataart" claude auth status
   ```
   Expect exit 0 and `loggedIn: true`. Repeat these steps with `$HOME/.claude-angels-of-care` for Angels of Care.
4. Configure the adjacent machine-local `lanes.json` and `projects.json`. Replace `/Users/owner` with your actual
   absolute home path (JSON does not expand `$HOME`), and `/work/...` with your project folders:

   ```json
   {
     "lanes": {
       "dataart": {"harness": "claude", "kind": "subscription", "login_dir": "/Users/owner/.claude-dataart"},
       "angels-of-care": {"harness": "claude", "kind": "subscription", "login_dir": "/Users/owner/.claude-angels-of-care"},
       "personal": {"harness": "claude", "kind": "subscription"},
       "personal-api": {"harness": "claude", "kind": "api_key", "credential": {"env": "PERSONAL_AUTH"}}
     },
     "routes": {
       "dataart": {"steps": [{"lane": "dataart"}]},
       "angels-of-care": {"steps": [{"lane": "angels-of-care"}]},
       "personal": {"steps": [{"lane": "personal"}]},
       "personal-api": {"steps": [{"lane": "personal-api"}]}
     }
   }
   ```
   ```json
   {"projects": {
     "/work/DataArt": {"route": "dataart"},
     "/work/Angels-of-Care": {"route": "angels-of-care"},
     "/work/personal": {"route": "personal"},
     "/work/personal-api": {"route": "personal-api"}
   }}
   ```

`login_dir` is subscription-only. Parsing resolves the absolute path once and rejects duplicate resolved folders;
admission checks that the folder exists. A lane without `login_dir` uses the default CLI login, even if the supervisor
has its own `CLAUDE_CONFIG_DIR`. Workers and readiness probes select the same folder, including on resume.
Only the lane name is saved in session records; the folder is resolved from configuration again on resume.
Client login failures never fall back to personal or another client's login. Diagnostics name the lane and show a
sign-in command with a placeholder folder; substitute the configured absolute path privately in your terminal.

Do not run many parallel workers on one login: refresh-token races have been reported upstream. A login can expire
(`claude auth status` shows `loginExpiresAt` in newer versions); the lane then fails visibly until you sign in again.
Managed client organizations may refuse other accounts through `forceLoginOrgUUID`.
Each folder separates CLI login, settings and sessions. On macOS its absolute path keys the Keychain entry;
Linux and containers store login credentials in that folder. Keep credentials out of Delegate configuration and chat.

### API spend admission (Stage 2)

API lanes accept `budget_usd` and `period: {"monthly": DAY}` (UTC, days 1–31, clamped in shorter months) or
`period: {"since": "2026-12-01T00:00:00Z"}`. Without a period, retained history counts. The root `reserve_usd` defaults to 2;
routes accept `session_cap_usd`, passed as the remaining native invocation budget across attempts and resumes of the assignment.
Dollar amounts must be finite and positive; subscriptions reject budgets, periods and session caps and are excluded from API accounting.
Admission scans persisted `attempt-*.json` across every parent, deduplicates attempt IDs and sums harness costs with Decimal arithmetic
by admission time, including failed and cancelled work. Session totals and embedded attempt copies never count again.
Keep current-period accounting records: deleting them lowers derived spend. Corrupt evidence fails closed.
One machine-wide admission lock, beside provider slots, protects checking settled spend plus outstanding reserves against the ceiling
and persisting a new reservation. Queue waits hold neither that lock nor a reservation. Durable settlement replaces the reserve with
reported cost; a measured zero remains zero. Missing costs after possible execution and uncertain/crashed attempts block API
admission until their attempt evidence is reconciled; unresolved reserves survive period resets. Flat reserves allow overshoot by
concurrent sessions' costs above their reservations; this is not a hard billing cap. Use provider concurrency one for approximately
one-session overshoot. Richer visibility comes later.

### Ordered lane steps (Stage 3)

For example, add a monthly API lane and a personal route to the same configuration:
```json
{
  "lanes": {
    "personal-api": {
      "harness": "claude", "kind": "api_key", "credential": {"env": "PERSONAL_AUTH"},
      "period": {"monthly": 1}
    },
    "personal-sub": {"harness": "claude", "kind": "subscription"}
  },
  "routes": {
    "personal": {
      "steps": [
        {"lane": "personal-api", "until": {"spent_usd": 150}},
        {"lane": "personal-sub", "until": {"window_exhausted": true}}
      ]
    }
  }
}
```
Select it with `{"projects": {"/work/personal": {"route": "personal"}}}` in `projects.json`.
Admission evaluates steps in order, again under the machine-wide admission lock before reserving. `spent_usd` advances when that
lane's current-period settled spend plus outstanding reserves reaches the threshold. The lane's own `budget_usd` remains an
absolute ceiling in every route. Monthly/manual period resets return new requests to the first eligible step. Non-last steps require
exactly one stop condition; the final step omits `until` or uses `window_exhausted: true`. Dollar stops require an API lane with a
period. Duplicate lanes, unknown fields and multiple consumer subscriptions in a route are rejected. Routes containing a subscription
cannot carry a session dollar cap.

Only any-agent's typed `window_exhausted` or `credit_exhausted` execution evidence permits retrying the same session on the next
admissible step, once per step, through the existing fallback loop. Generic 429s, authentication/login failures, transient throttling
and readiness failures never switch payment methods. Both pinned and unpinned routes stay inside their steps. Explicit-model requests
and resumes retain single-attempt semantics; resume keeps its original lane and fails if that step cannot admit.

Exhaustion is derived from persisted attempts, without a second store. Window exhaustion suppresses the lane until every reported
exhausted window resets. Missing reset times suppress it only within the current session. API credit exhaustion with a period lasts
until that period resets (or its manual `since` boundary changes); without a period or reset time it is session-local. Unknown costs,
uncertain persistence and surviving processes still prevent replay. If no step admits, the visible failure names the route, its lane
names and the reason, never a credential value. Each attempt retains its launch lane and `result.outcome.exhaustion`; the outcome's
`evidence` contains safe rate-limit/reset records and the transition reason (`spent_usd`, `window_exhausted` or `credit_exhausted`).
Unsupported-model harness and upgrade evidence also lives in `result.outcome.evidence`, keeping the outcome and Session field counts fixed.

## CLI and MCP

`just live-smoke` launches this worktree through the plugin manifest over stdio, retaining the caller's real
environment and logins while isolating Delegate records in a temporary data directory. It spends two tiny model
calls (the catalog's cheapest Claude and Codex aliases), skipping unavailable harnesses with a reason; no runnable
harness is a failure. It checks MCP tools, Tasks completion and Headline status. `dev/release.py` requires it immediately
after `just release-check`, before release changes; working native CLI logins are required for the calls.

`server.VERBS` owns the names, required arguments, parameter schemas and byte-stable descriptions.
Each name selects its same-named `Server` handler; `Server.call` performs shared validation, execution and rendering.
The CLI projects those schemas through shelf `verb-cli` 0.8.0, adding brief-file input, positional IDs for list/stop,
`run --session ID`, scope flags and JSON rendering. No MCP host is needed. The former CLI-only `--parent` flag is removed; default scope
uses the detected parent, and `--all` includes every parent. Unresolved stops fail on both surfaces.

`verbs.App` owns a FastMCP transport and generates schemas from annotated signatures; its public API does not offer
raw, byte-preserving tool schema registration or delegate's negotiated Tasks extension. Using `verb-cli` directly
keeps the existing MCP transport and Tasks behavior, without another dispatch or changes to shelf.

## Composition boundaries

`harnesses` discovers every module in `delegate.harness` through pkgutil/importlib and joins its `ADAPTER`.
Each adapter owns construction (including provider profiles), access options, sandbox mapping, hook handling,
readiness exceptions, disposable-root naming and protection metadata. `Adapter.cli` implements any-agent's `Harness` protocol.
Protection metadata is aggregated once; instruction filenames sort alphabetically so AGENTS.md retains precedence.
`catalog.py` owns alias/model data and default tier order; adapters reference its model records and routing remains a generic engine.
Quota probes use every adapter's factory so provider profiles apply.

`hosts` discovers each module's `HOST`. Native host adapters reuse any-agent's `host_conversation` identity/title lookup.
A detected host without its session ID raises before a registry is created: Claude markers require CLAUDE_CODE_SESSION_ID;
Codex markers require CODEX_THREAD_ID. With no host markers, the tested standalone behavior remains Unknown/unscoped.
Supervisors receive DELEGATE_PARENT_ID, DELEGATE_HOST_KIND and optional DELEGATE_HOST_SESSION_ID to retain the original
scope after environment scrubbing; registry and worker code never interpret vendor variables.
The plugin distribution manifest path belongs to `packaging.MANIFEST`, independent of worker harnesses.
Direct server and hook launches run the same adjacent `_bootstrap.py` before importing the package.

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
Shelf supplies command and file-tool events to delegate's after-the-fact stream filter with normalized paths.
As for Codex, command text findings record problems; an actual secret-path argument requests stop; a foreign-process kill is unverifiable after the fact and is not observed.
File edits are observations, not grounds to terminate. Reads may already have happened when a tool event is observed.
Final file/ref snapshots still apply. Fresh/resumed launches retain the same access and role; native JSONL transcript lookup,
settlement and usage accounting are owned by shelf.

## Provider concurrency

The machine-local `models.json` provider schema and example live in the [README](../../README.md).
Before an attempt, its supervisor polls non-blocking exclusive `fcntl.flock` slots at
`<data dir>/limits/<provider>.<slot>.lock`, sleeping 100 ms between passes. All owners share these slots.
The supervisor retains its slot through fallback attempts on the same provider, releases it before switching providers,
and closes it on completion or cancellation. Each worker is launched through `hold.py`, which takes the sibling `<provider>.<slot>.held`
lock and execs the harness with the descriptor inherited; a slot is free only when both files are unlocked. Supervisor SIGKILL
therefore keeps the slot until the last process holding that descriptor exits. Lock files remain as empty coordination points,
without PID records or stale-lock cleanup.
While queued, `state=launching` retains the existing `reason` field; `list`, tasks and console expose it.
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
Gone workers get up to 60 seconds for a matching supervisor to finalize; when the supervisor is gone too, the registry grace is two seconds. `server.Server._resume` also rejects a matching supervisor or a surviving/unknown harness worker.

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
Registry rows expose these plus all-attempt `result.json.tokens` (`in` incl. `cached`, `out` incl. `reasoning`; `reasoning` only when the harness reports it; unknown stays null; views show fresh + cached in / visible out + reasoning) and `turns`.
The backend returns worker strings verbatim as JSON data; the built React client renders Markdown without raw HTML.
Session detail reads the full final answer from the result, independently of activity capture limits.
Registry rows expose `full_answer` for the long-answer recovery described in the [README](../../README.md).
MCP list file metadata follows the session filter described in the [README](../../README.md). No cost field is exposed.

## Completion delivery

The [README](../../README.md#completion) owns the host workflow.
The server implements [July 2026 discovery and capability negotiation](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning)
and the [Tasks extension](https://modelcontextprotocol.io/extensions/tasks/overview).
`run` (fresh or with `session`) returns `resultType: "task"` only with the per-request tasks capability.
`tasks/get` and `tasks/cancel` require that capability on every request; its absence returns -32021
with `data.requiredCapabilities.extensions` identifying the Tasks extension.
`tasks/get` projects registry state: queued/running/unknown are working, done is completed,
failed/interrupted are completed with `result.isError: true`, stopped is cancelled.
The [Tasks status specification](https://modelcontextprotocol.io/seps/2663-tasks-extension#task-status)
includes tool errors in completed tasks and forbids failed for non-JSON-RPC errors; the
[released July schema](https://github.com/modelcontextprotocol/ext-tasks/blob/main/schema/2026-07-28/schema.ts)
likewise reserves failed for JSON-RPC errors. Worker failures are tool outcomes, not server protocol failures.
Their status messages retain the failure glyph and text. Terminal completion embeds
the closing answer and receipts; cancellation calls the existing stop path, skipping already terminal tasks.
Every poll supplies a `statusMessage` in the [Headline format](#headline-status-format).
Activity advances `lastUpdatedAt`. Unknown task IDs return invalid params (-32602).
Cancelled diagnostics remain in the result payload. No notification cursors are needed.
The stdio reader dispatches tool calls to eight workers and cancellation to a separate lane; writes are serialized.
EOF drains calls for up to 600 seconds, then answers unfinished requests with an internal error.
`DELEGATE_TRACE=1` logs only sanitized request timing and protocol metadata to stderr.

Terminal `tasks/get` and single-session `list` reads durably set `state.json.delivered` after constructing
the result. Task creation, listings, cancellation and console reads never acknowledge results.
Registry and console rows expose `delivered: bool`; outstanding terminal rows bypass MCP list recency limits.
Acknowledgement changes neither the result marker nor task timestamps, so repeated polls replay the same result.
A lost wake-up leaves the result outstanding. A lost terminal response can be read again even if acknowledged;
this is a server-side read acknowledgement, not transport receipt or proof the parent model consumed it.
Legacy `initialize` remains for hosts without Tasks; MCP processes load updates on reconnect.
`upgrade.version()` remains shared with the page listener; dependency-aware MCP module swaps are removed.

The plugin's MCP command and args stay constant across versions: `/bin/sh -c 'exec /bin/sh "$CLAUDE_PLUGIN_ROOT/launch.sh"'`.
Claude Code [exports `CLAUDE_PLUGIN_ROOT` to MCP stdio subprocesses](https://code.claude.com/docs/en/plugins/manifest-reference#where-each-variable-resolves);
the unbraced variable leaves path expansion to the shell instead of embedding a versioned path in the launch config.
A changed `transportFingerprint` preventing task rebinding across upgrades remains an unverified hypothesis (delegate-7amd).
This can only help across upgrades: same-version Reconnect already failed on 0.135.0, so it does not establish a fix for that failure.

`stuck.is_stuck` serves `list`, task status messages and the console JSON `stuck` boolean.
Active sessions qualify after ten minutes without activity, capped at 90% of the harness silence limit
(first-event limit while launching). Provider queues never qualify. `DELEGATE_STUCK_AFTER_S` overrides
this diagnostic threshold. Activity-file mtime falls back to start/creation time; long tool calls can appear stuck.
This observation never stops a worker or changes its task status.

### Headline status format

`{glyph} {role}{title} · {what} · {time}[ · {cmds}][ · {gate}][ · {tokens}] · {model}[ ┃ → {say}]`

Status text is cleaned and secret-redacted before truncation, with a final 300-character cap.
Claude Code folds line breaks into spaces in /tasks, so the headline is one line; text wraps by width.
The state glyph is ✅ for done (⚠️ for a build whose receipt disposition is rejected), ⏹ for stopped or stopping,
❌ for failed/interrupted, ⚠️ for stuck, ▶ for running, and ⏳ for queued, launching, verifying or unknown.
Role markers are 🔭 scout, 🔨 build and 🧠 think; each running verb (and `thinking`) also leads with one emoji,
unknown verbs taking the `running` one. Both sit in tables in `task_status.py` for replacement if a host cannot render them.
The title defaults to the first saved brief line at creation and is capped at 40 characters, then falls back to the first eight session-id characters.

The 50-character `what` clause reports queued (optionally `, provider busy N/M`, without the provider name), launching,
stopping, verifying, done, cancelled, `failed: {label}` or unknown. Running without open activity says `thinking`.
Otherwise it shows `{verb}: {command}`, appending its open duration after 60 seconds.
Stuck shows `quiet Nm`, adding ` in: {command}` when activity is open; a long command can appear quiet.
Commands use the executable basename plus arguments, capped at 32 characters; tools use the argument basename.
Verbs classify testing, checking, editing, searching, reading and building commands; the fallback is running.
Read tools say reading; edit/write/multiedit/apply_patch say editing; grep/glob/search/ls say searching;
web/webfetch/websearch say browsing; other tools say `using {name}`.

The newest command/tool whose latest record per scoped id is still running supplies current activity.
It comes from complete activity records, retaining tool names, through the shared mtime/size summary cache.
Counts show finished commands and nonzero failures (`23 cmds, 2 failed`), omitted when no commands finished.
Terminal builds with receipts add `gate {disposition}, N files` from candidate changes.
Terminal token counts use compact input/output (`1.2M in/18k out`), omitted when both are unknown.
Time is seconds below a minute, minutes below an hour, then `1h05m`; terminal time freezes at completion.
Model aliases are preferred, otherwise the last slash-delimited segment is used, capped at 16 characters.
The optional 90-character say clause uses the latest worker message's last line while live, or the answer's first
non-empty line with leading Markdown markers stripped when terminal. Stopped/stopping tasks omit it.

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

## Worker context caps

`models.json` accepts `{"context":{"default":"250k","harness":{"claude":"1M"},"model":{"sonnet":250000}}}`.
Unset = inherit: pass nothing. Model > harness > default; integer tokens and `k`/`M` strings are accepted.
Only Claude is configurable here (minimum 100000 tokens); unsupported harness overrides fail, and default applies only to Claude.
`context.Caps.resolve` owns precedence. `worker.launch_spec` injects plain integer `CLAUDE_CODE_AUTO_COMPACT_WINDOW`
after `environment.worker_env`, lane login scrubbing and the vendor launch spec; fresh/resumed workers share this path.
No harness global settings are written. Codex retains its existing trigger; OpenCode/Pi channels remain follow-up work.
The pinned stream parser has no `compact_boundary` event support; compaction counts need upstream support first.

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

`harnesses.ADAPTERS` defaults Codex build and Claude to `open`; every OpenCode profile (opencode, deepseek, grok, zai) to `sandboxed`.
`models.json` overrides supplied harnesses; unknown names or values other than `open`/`sandboxed` fail with the offending harness key.
Codex build uses `danger-full-access` by default (`sandbox.codex = open`); `sandboxed` selects `workspace-write` with network disabled.
Codex scout/think always force `read-only`, regardless of mode. Resume retains the saved sandbox.
`Adapter.access(write, mode)` derives the effective sandbox and its display label. Role-only fallback prioritizes model availability:
any ready candidate may follow an unavailable or quota-limited attempt, including a harness with weaker isolation.
Approvals remain `never`. Verification ownership and limits live in [Verification receipts](verification.md).
The typed access policy carries the effective sandbox on launch and resume; launch failures never retry open.
State, result and each attempt retain `sandbox`: Codex's vendor sandbox, or `open`/`sandboxed` for other harnesses.
Sessions and console Info display the effective mode; Info’s Raw fields retain every attempt.
Claude retains `auto` permission mode; `policy.inputs` installs its private PreToolUse filter with the strict
read-only command whitelist for scout/think. The adapter exposes no equivalent safe sandbox switch.
`Adapter.make` configures OpenCode profiles with any-agent's macOS `sandbox-exec` command sandbox; named providers retain pinned profiles.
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
`policy.stream_policy`, selected by `worker.run_attempt` through harness.observation_only, runs
after the command has already run: every read-only-filter finding, including redirection, substitution, unknown commands and write verbs,
only records a problem and never ends the run. Git-write text findings likewise only record after execution, including for build.
After-the-fact stops require an actual secret-path argument. Verified file changes record problems and leave state
and outcome unchanged. Signals go through stream-proc only; text filters are accident filters, not isolation or guaranteed prevention.

`any_shell_policy.read_only_check` returns fatal/unclassified/ok for pre-execution authorization. Heredoc bodies and quoted
comparison operators are data. Executable substitutions are recursively checked with the same classifier. Assignments, shell keywords, case arms and bare
globs are removed before classification; commands inside those constructs are still checked. The stream path records all non-ok results.
Shelf selects command and file observations per harness, including completed OpenCode tools. Tool reports alone are not verified writes.
Read-only hard stops preserve reason `read_only`; build hard stops retain `secrets`.
Foreign-process kills are denied only by the pre-execution hooks (a recoverable denial, never a stop). `kill PID` passes when
the target's environment (`ps eww`) carries this attempt's `DELEGATE_POLICY_ATTEMPT`, which daemons inherit; `$!`/`%N` jobs pass; `pkill`/`killall` are refused.
When a run ends, `policy.sweep` stops (via stream-proc `stop_pid`, by pid) every process whose `ps eww` environment carries that attempt's
token, so detached servers from test runs do not outlive it; the shared console server is launched from the orchestrator's environment and carries none.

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
`evidence.result_text` shares closing diagnostics between session descriptions and task completion: outcome reason, detail, problems,
and read-only recovery guidance. That guidance warns that commands may already have executed, asks for inspection before an authorized
new build run, offers final text for analysis, and states that plain resume keeps the restriction. Resume cannot change roles.

Launcher and update behavior are described in the [README](../../README.md).
Workers and the page server inherit `sys.executable`.
Shell parsing/classification lives in `any_shell_policy`; there are no local `shell.py` or `matchers.py` modules.
