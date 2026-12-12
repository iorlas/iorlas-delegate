# Delegate: agreed design (grilling session, 2026-12-12)

Decisions are Denis's unless marked `(proposed)`. Inputs: `docs/dev/reassess-ui.md`, `docs/dev/ui-design.md`, `docs/dev/ui-mockup.html`, Haiku analysis of 25 real sessions.

## Purpose
- Primary user: the calling AI (Claude Code, Codex, any harness). It starts workers, then continues from their results.
- Denis second. He opens the page rarely and with a purpose: what is running, is anything wrong, how much limit is left. He almost never reads transcripts; he checks them to find blockers on a new stack.
- Completion belongs to the calling (owner) session only. The page cannot start work; no `POST /api/resume`. `resume` stays an AI tool (saves tokens: the worker keeps its context).
- One machine, `cwd` chosen by the AI. Orchestrator can be any harness; workers can be any harness.
- Safety is not the concern; cost and transparency are. Later: a Claude-Code-style command authorizer for third-party harnesses (bead).

## What the AI states (tool surface stays tiny)
- `role` required, `model` optional (alias, id or `harness:id`), `cwd`, `title`, `owner`, `brief`. No sandbox, no harness, no effort, no needs.
- Roles: `scout` (low tier), `build` (mid, write), `think` (high; analyze, plan, review).
  Scout/think return text only, including the full contents of requested files they could not save; they skip bookkeeping and task trackers
  even if project instructions demand them. Any authorized file output, including reports, uses build. One worker contract lives in policy.
- Role = tier + default needs (`write`, `shell`, `web`, `mcp:<name>`), looked up by the script; never reclassified from prose.
- Named model = preferred start inside ITS tier. Unavailable or out of credits: next model in the same tier, never a weaker tier. The result says what ran. Reverses the 0.63.0 no-fallback rule.
- Needs the machine cannot meet fail before launch, with the reason and options ("mcp:k not available to codex workers; do it yourself or use X"). No MCP proxy.
- Implemented: sandbox decided per harness by the script, with machine-local overrides. Codex defaults open for every role;
  Claude keeps auto permissions and its PreToolUse hook; OpenCode profiles require their command sandbox.
  Codex exec has no pre-execution hook in the adapter: open scout/think command tripwires detect after the fact and request stop.
  File-change tool events do not reach the command callback; HEAD/branch snapshots do not detect ordinary file edits.
  A non-write git violation adds a problems entry. A pre-execution authorizer remains future work.
- Pi is explicit (`model="pi"` or `model="pi:provider/model-id"`), absent from default tiers. Outside configured tiers,
  a named Pi uses the role's tier for fallback. Readiness requires PI 1.8.0; provider login remains visibly unverified until a request.
  Pi has no sandbox: only `open` is accepted in models.json. Explicit PiAccess disables project trust, and the adapter disables
  extensions/MCP/skills/prompt templates/themes. Scout/think receive reading tools and the same final-text contract; only build
  receives bash/edit/write. Tool allowlists do not isolate filesystem, network or processes. Cmd and file-tool stream observations
  use Codex's after-the-fact tripwires; final file/ref snapshots apply, and secret reads cannot be prevented or undone by observation.
- Wasted read-only runs: one typed shell classification distinguishes fatal writes from unclassified commands and known reads.
  Only Codex's after-the-fact stream continues unclassified commands such as python3/node, recording one summary per run.
  Shell grammar is excluded; unique command words keep first-seen order across attempts, showing five then ` +N more`.
  Redirection, known writes, git mutations, secret paths and foreign-process kills still stop read-only runs with reason `read_only`.
  Claude hooks and OpenCode retain whitelist denial before execution.
- Sessions and background Notify share outcome/detail/problems and read-only recovery text: commands may have executed;
  inspect partial work before an authorized new build run, or request final text for analysis. Plain resume keeps the restriction.
  No role-changing resume. Done answers beyond Notify's 4000-character cap expose `full answer: <result.json path>` in both outputs;
  callers can copy the persisted `summary.text` into a project file.

## Machine-local config
- `<config>/delegate/models.json`: `{"tiers": {"high": [...], "mid": [...], "low": [...]},
  "sandbox": {"codex": "open", "opencode": "sandboxed"}}`. Both objects optional; defaults in code, supplied keys override.
  Harness names and `open`/`sandboxed` values are validated. Unsupported Claude/OpenCode mode changes fail by harness name.
  A model a person has no subscription for is dropped from its tier. Burn order derives from the tier lists.

## Evidence (backend, 0.64.0)
- Worker records, per non-zero exit, up to 1,500 characters of output tail and a typed reason (denial, crash signal, missing tool, missing
  file).
- Exit semantics are command-aware: `rg`/`grep` exit 1 (no match) and `diff` exit 1 (differences) are not failures, and a chain's last status is not the whole story. Seen in 4 of 25 sessions, and again in the uv build (a verifying `rg` shown as a red failure with no output). Counts of failed commands and the issues strip use the typed reason, not the raw exit code.
- Finished session gets a script-computed `problems` list; state stays `done`. The page and `sessions` show "done with problems". Reason: 2 of 25 real sessions were "done" with Chrome crashing, 0 of 60 screenshots captured.
- Tokens per session (in, cached, out), summed across all attempts, and quota percent; no dollars (`cost` is 0.0 in every session).
  Expensive = more than 3x the median input tokens for the same model and at least 1,000,000 input tokens.
- Retention: vendor transcripts stay forever; the page shows 30 days; tool results show at most 7 days.

## Console (0.65.0)
- Home: limit meters, issues strip, tree orchestrator session to its live workers. Each row: purpose (title, else first 60 characters of the brief), age, last activity, tokens, failed commands. No "Needs review" group: finished sessions go to a 30-day History.
- Issues v1: quiet 2 min; failure rate at or above 25% over at least 4 commands; any denial or crash; more than 3x median input tokens and
  at least 1,000,000 input tokens; limit at or above 80%; 10 or more spawns from one owner in 10 minutes. Thresholds tuned after a month.
- Drill-down into a session: brief, speed, failing commands, live activity.
- Markdown: worker messages and results render as Markdown (tables, fences, headings, lists; 8 of 24 stored answers had a table). Adopt `react-markdown` + `remark-gfm` (no raw HTML, no images, links `rel=noopener`); untrusted text stays inert and the hostile-input test moves with it. Replaces the hand-rolled 6-line subset (reassess F6).
- Stack: React, Tailwind, TypeScript, Vite. Precompiled: `dist/` is committed and served as static files by the stdlib server; install needs no Node. A test rebuilds from source and fails when the committed files differ. Shelf has no front-end packages, so extract from this project later. The mockup becomes the console target.

## Stats: time, tokens, speed (console, 0.65.0+)
- Tokens, never dollars (a dollar figure can lie: caches, subscriptions, free tiers). Per session, per owner, per model, per day: in, cached, out.
- Speed: output tokens per second per model, shown globally beside the limit meters (one small tile per model) and per session. Source for Codex: the rollout's per-turn `token_count` events carry a timestamp and `last_token_usage.output_tokens` (13 turns in one sampled session); speed of a turn = output tokens / time since the previous event. Verified for Codex only; Claude and OpenCode transcripts must be checked. Needs a recorded per-turn series (timestamp, in, cached, out) next to activity, not only session totals.
- Lag views (Astra brainstorm, session 3d68d4fe, judged): silence is labelled "unobserved", never "thinking" (today's records cannot separate model time, generation, network wait and idle). Build in the console: (1) session strip: elapsed time on x, command/tool blocks, message ticks, hatched unobserved gaps, red failure pins; (2) shared-clock swimlanes: one worker per row on one wall clock with a moving now-line, click opens the strip; (3) minutes ledger: stacked bars per session and per model, absolute minutes, sample counts shown. Later: silence staircase, accordion of silence. Reject: paired race ghosts as a benchmark, and the 'solar system' (angle hides duration). Needs the full activity read incrementally (not the 40-line tail), start/end times per command, the `w` gap field, per-turn token series. No benchmark runs: speed is computed per session from real work only (rolling per-model median over real turns, sample size shown). A Codex-versus-Claude comparison appears by itself once Claude workers run real tasks.

Spend visibility is implemented at `#/spend` (the ledger route redirects): 7/30 local calendar days, daily token stacks
and a matching model/role/owner table beside observed Codex quota. Failed attempts contribute usage under their own model.
Input includes cached input; cached tokens are drawn lighter. No dollars or reserve policy. Overview and spend share a
short-lived session cache. Command minutes coverage remains collapsed because it measures elapsed time rather than usage.

## Build order
1. 0.63.1: `wait` no longer trusts a momentary `interrupted` (grace counted from first sight). Implemented; registry grace also prevents the transient state from being persisted.
2. 0.64.0 backend: roles, tiers, `models.json`, needs preflight, same-tier fallback, failure evidence, `problems`, token roll-up, bug `delegate-l9h`.
3. 0.65.0 console on Vite.
4. Later beads: pre-execution authorizer, prune command, MCP strategy. Per-harness sandbox settings are implemented.

## Notification
Completion has two channels: Notify when the calling AI remembers to run the background command, and the script-owned
``Finished since you last looked: ... Run `sessions` for details.`` prefix checked before every tool call.
Only the calling owner's terminal sessions ended within seven days and without a `reported` marker qualify.
The first tool call atomically seeds that owner's `sessions/<parent>/since` with the current time; only sessions ended
strictly afterward qualify. Old completions stay silent; runs started earlier but ended later are still reported.
The seed is independent per owner and locked against competing first calls.
The prefix lists five, then ` +N more`, using shared problems text capped at 160 characters per entry.
Full-answer paths and recovery prose stay in sessions and Notify output. The prefix never includes a run that call starts.
Default `sessions` shows unreported first with 300-character answer previews. Terminal `wait` output also marks completion seen.
Resume starts a fresh run without a marker, leaving the old run's acknowledgement intact.
Atomic markers are claimed under the session lock before returning, so competing calls do not repeat a prefix entry.
A lost response after marking can lose a notice; sessions remain inspectable. A finish after the scan appears next call.
Tool descriptions and schemas stay unchanged: the prefix explains itself and costs no standing tokens.

## Completion race (fixed)
Registry grace allows a just-exited supervisor’s result to land before persisting `interrupted`.
The short completion race is covered by registry and wait tests.
