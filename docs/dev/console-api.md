# Console API contract (0.66.0)

## Visual verification

Run `just console shot` (overview) or `just console shot fleet` from any directory inside the repo.
Prerequisites: `just tools`, `pnpm --dir console install --frozen-lockfile` from the repo root,
and the browser-lanes `ab` launcher on PATH or at `~/.local/bin/ab`.
The recipe runs Vite with fixtures on a chosen free loopback port, prints the URL, polls readiness
for at most 100 attempts (one-second requests, 0.2-second pauses), then uses `ab scratch --mode desktop`
with a unique recipe-owned identity. It waits for the worker list and prints the full-page PNG path
under a retained temporary directory alongside `vite.log`. On exit or interruption it stops its own
Vite PID and closes its own scratch tab. A port claimed during startup fails rather than switching ports.
No live backend or browser login is needed.

The React console (console/, built to console/dist, committed) is the only client. JSON, loopback only, same Host/Origin guard as today. All times are epoch seconds (float). Rows never contain HTML. The old HTML snapshot (`/api/sessions` returning `{"html"}`), `panel.html` and the HTML rendering in `panel.py` are removed when the console ships: no compatibility.

## Routes
- `GET /` and `GET /assets/<file>`: static files from `console/dist` (index.html; hashed assets; correct content types; no directory traversal; `Cache-Control: no-store` for index.html). Missing dist: 503 with a plain message "console not built".
- `GET /api/ping` -> `{"root": "<data dir>", "version": "<plugin version>"}` (liveness probe used by `reachable()`; cheap).
- `GET /api/overview` -> `{"now", "root", "quota", "rows", "corrupt", "issues", "history_truncated", "history_omitted"}`:
  - `quota`: as `quota.snapshot` gives today (per provider: windows of label, used, window_minutes (numeric duration), resets_at; the console shows every window under its own label) or `null`.
  - `corrupt`: `{session id: reason}` for selected sessions whose records cannot be read; older delivered summaries are not checked; unreadable delivery state is reported. They are left out of `rows`.
  - `rows`: every session without `result.json`, plus the ten newest finished sessions by `result.json` mtime. All undelivered finished results are also included, regardless of age. Combined newest first.
    Row fields include `launcher_name` (nullable exact host conversation title), `session_id, parent_id, owner, owner_label,
    title, state, host, harness, model, actual_model, harness_version, harness_update, requested, effort, role, created_at,
    started_at, ended_at, stop_requested, stuck (bool), delivered (bool: parent collected the result), answered (bool: a closing answer was recorded), last_activity_at, tokens, usage_incomplete, commands, problems`.
  - `parent_id` is the full launching conversation scope, never a worker ID; `unscoped` is unidentified.
    `owner` is the nullable caller-supplied conversation name; `owner_label` includes generated fallbacks.
    Group by full launcher ID. `launcher_name` resolves at read time: Claude's last matching `custom-title` record from
    the final 512 KiB of `~/.claude/projects/*/<UUID>.jsonl`, or Codex's `thread_name` in the bounded local session index.
    Only strict UUIDs are looked up; Claude transcript symlinks escaping the projects directory are refused.
    Transcript locations are cached per launcher; missing or deleted files are rediscovered.
    Names are cached by path, ID, mtime and size. Absent names retain the newest explicit owner label and generated fallback.
    Short IDs start at eight characters and extend until unique; the exact name is the title, the ID stays secondary.
  - `harness_version`: CLI version string, empty when unknown; `harness_update`: null or `{installed, latest, behind, upgrade, pinned}`
    from the launch readiness check. Unknown versions/commands are null; behind is advisory and never affects admission.
    The session header shows the installed version and pin, or a quiet behind mark for unpinned harnesses,
    with the upgrade/install command as its tooltip.
  - `history_truncated`: whether any finished rows were omitted; `history_omitted`: their count, without a retention cutoff.
    Overview shows `N older sessions`, linking to History. Spend and quota remain independent of this display window.
  - `issues`: `[{"session","kind","text"}]`, kinds: `quiet` (no activity for 2 min while running), `failing` (>=25% failed commands over
  >=4), `denied`, `crashed`, `expensive` (input tokens > 3x the median for the same model and at least 1,000,000 input tokens), `limit` (a
  fresh quota pace watch, will-run-out or exhausted now), `spawns` (>= 10 sessions from one owner in 10 min; session = the owner's newest).
- `GET /api/history?offset=0` -> `{rows, issues, next, remaining}`: finished sessions newest first, at most 50 per request.
  Nonnegative decimal offsets have at most nine digits; malformed/repeated offsets return 400. History fetches on entry and
  on `Load older sessions`; existing filters search only loaded rows. No global search endpoint.
- `GET /api/spend?days=30` -> `{"now", "days", "calendar_days", "period_start", "rows", "totals", "speed", "lanes", "lanes_error"}`. Integer `days` defaults to 30 and clamps to 1..30;
  malformed or repeated values return 400. Includes today and the preceding `days - 1` local calendar days, by session creation
  date (future sessions excluded). Uses the existing one-second full registry snapshot shared with History and the idle loop.
  Unlike overview's display cap, spend covers all sessions in the requested period.
  - `lanes`: configured lanes with an attempt in the selected window, by admission time (creation time when absent).
    Each row contains `name`, `kind`, `spent_usd`, `reserve_usd`, `budget_usd`, `sessions`, `unknown_costs`,
    `exhausted_until` and `transitions: [{route, reason, count}]`. Dollar totals use the lane's configured period,
    not the display window; subscriptions have null spend and ceiling. Ledger accounting includes unresolved reserves
    and costs across period resets. Unknown costs visibly block the lane. Typed window exhaustion shows the latest
    active exhausted reset; session-local exhaustion without a reset has no timestamp.
    Transitions group persisted `spent_usd`, `window_exhausted` and `credit_exhausted` evidence by route within each lane.
    This section reads the existing ledger records directly; token rows retain their shared snapshot and native sessions.
    See [lane admission](integrations.md#api-spend-admission-stage-2) for the accounting rules.
  - `lanes_error`: null normally. Missing configuration gives empty lanes; invalid configuration gives empty lanes and
    one plain error line. Unreadable accounting gives empty lanes and a reconciliation message. Credential sources and
    values are never projected or resolved by the console.
  - `speed`: `[{"model","harness","tokens_per_s","turns","window_days": 7}]`, rolling per-model median of output-tokens-per-second over real turns in the last 7 days; omitted model = no data. Sessions ended more than seven days ago are not read. Never from benchmarks.
  - `period_start`: epoch seconds of the first bucket’s local midnight, for filtering session contributors.
  - `calendar_days`: ordered ISO dates (`YYYY-MM-DD`) for every bucket, including empty days, in the server’s local calendar.
    Clients use these keys directly, without browser timezone conversion.
  - `rows`: `[{"day": "YYYY-MM-DD", "role", "model", "harness", "parent_id", "owner_label", "sessions", "in", "cached", "out", "reasoning", "usage_incomplete", "unknown_sessions"}]`.
    Usage is attributed to each attempt's actual model (requested model when unavailable), including failed attempts.
    Missing role is `unknown`, missing model is `default`; owner uses the newest explicit conversation name or overview fallback. A session counts once per distinct
    day/role/model/harness/parent_id group, including when it reports no usage. Repeated attempts in the same group count once.
  - `totals`: `{"in", "cached", "out", "reasoning", "sessions", "usage_incomplete", "unknown_sessions", "top_session_tokens"}`.
    Sessions are distinct across the response; summing group sessions can exceed this count when fallback spans models.
    Client regrouping sums group memberships and labels that limitation.
    Spend aggregation sums the known observations of each token field, including partial and failed attempts.
    A field is null only when every included attempt lacks that observation; an empty aggregate is measured zero.
    `reasoning` (part of `out`) is summed the same way but is null when no attempt reported it; it never makes usage
    unknown or incomplete. Spend rows show `tokenText` (fresh + cached in / out + reasoning), the same helper as sessions.
    `usage_incomplete` is true when any count is missing or an attempt is explicitly incomplete, null when completeness
    is unknown, otherwise false. Numeric aggregates marked incomplete are lower bounds and displayed with `≥`.
    `unknown_sessions` counts distinct sessions with at least one missing input, cached or output count, once even across
    repeated attempts. Each row counts these sessions within its group; totals deduplicate across the whole period.
    `top_session_tokens` contains up to three largest per-session known input + output sums, descending, over the full
    spend period, independent of the overview history cap. Sessions with entirely unknown core usage are excluded;
    measured zero and partial observations are included. These sums do not change the stored session/attempt records.
    Input includes cached input. Volume adds known input and output, remaining null only when both are unknown.
    Chart bars show known uncached input + output, with cached input lighter. Partial days show their known bars and a
    hatched remainder; entirely unknown days are hatched without numeric bars. Empty days remain zero.
    Shares and top-three concentration use the known input + output total as denominator and are labelled `of known usage`;
    they describe the observed distribution, not bounds on the eventual percentages. Cache ratios use known counts.
    Entirely unknown groups and missing ratio operands display `unknown`. Measured zero remains zero (zero denominator: 0%).
  - Token rows use no currency conversion. The adjacent Codex meter comes from overview and is labeled
    `observed limit use, not cost`, including its observation age. No reserve policy or quota enforcement is inferred.
- `GET /api/session?id=<32 hex>&after=<n>` -> the row plus `{"host_session_id" (nullable recorded host reference), "brief" (full, max 32000), "answer" (full closing text or ""), "activity": [item...], "next": <int>, "capped": bool, "transcript": {"path"|null, "unavailable"|null}, "session_dir", "attempts": [{"harness", "model", "state", "reason", "tokens": {"in", "cached", "out"}, "usage_incomplete"}], "turns": [{"at","in","cached","out","model","duration","usage_incomplete"}]}`. `activity` items are the parsed activity.jsonl lines after offset `after` (a line index; default 0), each with its line index `n`; `next` is the offset to pass next time (incremental polling; the client appends). Unknown id 404 `{"error": "unknown session"}`; malformed id 400.
- `POST /api/stop` `{"session"}` unchanged.
- Session detail also includes nullable `lane_name` and `route`; the header shows both when a lane was used.
- No resume route (design decision).
- Client GET requests have a 10-second deadline, including response body decoding. Failed polls show a Disconnected notice
  with the seconds since the last successful poll; polling resumes automatically and success clears the notice.
  POST stop is sent once and never automatically retried.

## Activity item (existing keys plus)
`k` (message|command), `s` (running|finished), `t`, `at` (start), `d` (ms, finished command), `x` (exit code|null), `id`, `o` (output tail, <=1500 chars, optional), `cut` (bool), `reason` (ok|failed|denied|crashed|missing_tool|missing_module|missing_file|network|no_match|differs|false), `w` (any-agent's gap field, optional), `n` (line index, added by the server).

`module` is an optional Python module name carried with typed `missing_module` failures.
Command reasons are recorded by any-agent before display truncation and returned unchanged; absent reasons remain unknown.

## Turns
`turns` come from the Codex rollout's per-turn `token_count` events (`last_token_usage`), empty list when the transcript is missing or the harness gives none. any-agent’s `rollout_turns` deduplicates repeated running totals and reports each request’s preceding `turn_context` model.
`duration` is seconds since the previous valid report (null for the first/nonpositive interval), including tool/idle time.
Speed uses output / duration; the report’s model wins over session metadata. Invalid counts stay null; incomplete core
counts set `usage_incomplete`.

## Attempt totals and navigation
Session tokens in `result.json.tokens`, registry rows and API responses sum all recorded attempts, successful and failed.
The final `summary` remains the final attempt's answer and usage; full attempt records retain their original summaries.
Unknown token fields stay null in session detail; Spend views sum known observations as labelled lower bounds. Session and attempt `usage_incomplete` markers are preserved alongside counts.
The console route is `#/spend`; `#/ledger` redirects there. Command minutes coverage remains a collapsed section because
it measures elapsed command coverage and unobserved time rather than tokens, fetching details only when opened.

Observed session, attempt and turn token fields (`in`, `cached`, `out`) are numbers or null.
The client displays missing observations as `unknown`, including cache share when input or cached usage is unknown.
Command failure classification comes exclusively from the backend typed `reason`; a missing reason stays unknown.
Speed samples require finite, nonnegative output and a finite positive elapsed interval; missing output has no speed.

Quota pace uses observation time, never poll time: projected = used / ((at - (resets_at - window_minutes * 60)) /
(window_minutes * 60)), uncapped. Healthy <80%, watch 80–100%, will-run-out >100%. Reset passed, invalid values,
future observations and negative elapsed time are unknown; age >=300 seconds is stale. Fresh 100% is exhausted now.
Before max(600 seconds, 5% of the window) show gathering pace; zero after that is healthy without an ETA.
Meters show observed remaining capacity. Bar and Spend share classification; global limit issues use these same guards.
The bar popover loads seven calendar days of Delegate tokens by provider lazily via `/api/spend?days=7`,
showing each provider's token fields and share of known input + output. Unknown usage remains visible.
