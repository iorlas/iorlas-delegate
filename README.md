# iorlas-delegate

Detached worker sessions through a small stdio MCP server backed by any-agent.
Python 3.12+, POSIX.
Dependencies are declared in `pyproject.toml` and locked in `uv.lock`; shelf packages come by immutable git tag;
no vendoring; the plugin starts through `launch.sh` and needs uv and git on the machine.

Install: `/plugin install iorlas-delegate --marketplace iorlas/iorlas-marketplace` (the plugin registers its MCP server).
Other hosts: run `/bin/sh /path/to/iorlas-delegate/launch.sh` as a stdio MCP server.
The environment stays outside the plugin at `${XDG_CACHE_HOME:-$HOME/.cache}/iorlas-delegate/envs/<hash>`;
the hash includes the install path and lock contents. First launch installs the locked dependencies.
The tools are `run`, `list`, and `stop`; a fresh `run` takes a brief and role:
`scout` finds facts (low tier, low effort), `build` changes files (mid tier, medium effort),
`think` analyzes, plans and evaluates (high tier, high effort, no project writes).
Scout and think return the whole result as final text, including unsaved file contents when a file was requested.
They must skip repository bookkeeping and task trackers even when project instructions require them.
Use `build` for every authorized file write, including reports.
Choose a model explicitly when the user names one or project policy calls for escalation; the orchestrator decides ticket risk.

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
except explicitly requested Pi models and models admitted by project policy.
Provider caps apply across all Delegate sessions sharing the data directory. Models accept aliases, cataloged IDs or
`harness:model-id`; each model belongs to at most one provider. Provider names use letters, digits, `_` or `-` (1–160 characters).
`parallel` must be an integer >=1; unknown config keys and models fail at load. Unconfigured models run without a cap.
Busy providers keep the session `launching` with `queued: provider local-m5 busy (1 of 1)` visible in sessions and console.
Queue time does not count toward worker inactivity limits; stop cancels a queued session. Admission is not FIFO.
Default tier lists live in `routing.TIERS`; no configuration is required.
Optional [project lanes](docs/dev/integrations.md#project-lanes-stage-1) in the adjacent `lanes.json` define Claude
subscriptions, API credential environment variables and ordered routes. `projects.json` selects those routes by project;
machines with `lanes.json` reject uncovered projects, including when `projects.json` is absent.
Sandbox modes and enforcement differ by harness; see [Worker policy](docs/dev/integrations.md#worker-policy).
Codex build uses danger-full-access by default (`sandbox.codex = open`); `sandboxed` selects workspace-write with network disabled.
Scout/think always use read-only. Fallback applies the same mode; resume retains the saved sandbox.
The policy hook applies to every role, including read-only roles.
Sessions and console Info expose the Codex sandbox; per-attempt receipts remain in Info’s Raw fields. Read-only roles are not a general
isolation guarantee.

Runs survive the MCP session. Tool results include the owner, transcript location or a reason it is missing,
the activity file and a live-view link (`#session-id` opens that session).
Workers use any-agent's per-harness inactivity limits; a silent worker fails with `hung: no activity for N s (limit M s)`.
The registry is durable under `~/.local/share/delegate` (XDG_DATA_HOME or DELEGATE_DATA_DIR supported).
The owner is the calling session: `CLAUDE_CODE_SESSION_ID`, else `CODEX_THREAD_ID` (unverified), else `unscoped`;
`run` takes an optional `owner` display name, otherwise the page shows host, folder and short id.

Models: a fresh `run` takes a required `role` and an optional `model`, named by the user or selected for project escalation: an alias
(`sol`, `luna`, `astra`, `sonnet`,
`haiku`, `opus`, `fable`, `deepseek`, `grok`, `glm`, `opencode`, `pi`, `qwen`, `qwen-open`; case-insensitive), a cataloged model id, or
`harness:model-id` for anything else.
The role sets permissions and effort. An explicit model runs only that model: an unready request fails before creating a session,
with the readiness reason and upgrade advice when available. Quota failures stop without fallback.
Role-only requests filter unready models and try the rest of the role's tier on unavailability or quota failure, never a lower tier.
An unknown name returns the valid ones; `list` with `scope=models` lists the catalog with per-model readiness,
tier membership, effective tier lists and sandbox mode per harness. Single-session results show the requested model next to the model that
ran.
The catalog is `CATALOG` in `routing.py`.

Pi is an explicit lane: use `model="pi"` for its native provider/model or `model="pi:provider/model-id"` for a specific one.
It is absent from default tiers. Qwen aliases are explicit-only in machine tiers; project policy can admit role-only routing.
Pi readiness and access limits are documented under [Pi integration](docs/dev/integrations.md#pi-integration).

### Worker context caps

In `~/.config/delegate/models.json` (or the configured Delegate config directory):

```json
{"context": {"default": "250k", "harness": {"claude": "1M"}, "model": {"sonnet": 250000}}}
```

Unset = inherit: Delegate passes nothing. Lookup is model > harness > default; values are integer tokens or
`k`/`M` strings. Model keys accept aliases, cataloged IDs or `harness:model-id`. Unknown keys and values below
Claude's 100000-token minimum fail. Currently only Claude accepts explicit context overrides; `default` applies
only to Claude. Codex retains its existing 250000-token trigger. OpenCode profiles and Pi await per-launch channels.
Claude receives `CLAUDE_CODE_AUTO_COMPACT_WINDOW` as plain integer tokens in the child environment after scrubbing,
for fresh and resumed workers. Harness global settings and the owner's sessions are untouched.
`list scope=models` shows `context=<tokens>` when set.

### Project policy

Machine-local `projects.json`, beside `models.json` and `lanes.json`, sets model order and permissions per role:

```json
{
  "projects": {
    "/work/local": {"roles": {
      "scout": {"tier": ["qwen"], "escalate": []},
      "build": {"tier": ["qwen"], "escalate": []},
      "think": {"tier": ["qwen"], "escalate": []}
    }},
    "/work/review": {"route": "personal", "allow_training": true, "roles": {
      "think": {"tier": ["sonnet"], "escalate": ["opus"]}
    }}
  }
}
```

The first repo uses only Qwen with native/local routing (and the provider cap from `models.json` above).
The second uses the `personal` route: ordinary reviews use Sonnet; for high-risk tickets the orchestrator decides
the risk and explicitly passes `model="opus"`. Escalation lists are separate for each role and never enter automatic fallback.
An omitted role uses machine defaults. A configured role permits explicit models only from its `tier` or `escalate` list;
role-only routing tries ready models in `tier` order and keeps fallback inside that list. Lane boundaries still apply.
Paths must be absolute; canonical cwd selects the longest directory-component prefix, including through symlinks.
Nested rules replace the parent rule entirely. An omitted `route` selects no route.
Unknown fields, aliases or route names, ambiguous paths, duplicate aliases, empty tiers and overlapping tier/escalate lists fail.
Resume keeps its saved model and lane and revalidates policy; a removed permission fails visibly.
Without `projects.json`, machine model tiers still apply; configured lane machines require an explicit project rule.

### Training consent

Every matched project rule defaults to `"allow_training": false`. Training facts are `no`, `yes` or `unknown`;
`unknown` counts as may-train and requires consent, just like `yes`. The user, not Delegate, asserts these facts for their accounts.
For a client account whose terms prevent training, set the lane in `lanes.json`:

```json
{"lanes": {"client": {"harness": "claude", "kind": "subscription", "training": "no"}},
 "routes": {"client": {"steps": [{"lane": "client"}]}}}
```

In `projects.json`, keep clients governed and explicitly consent for your own repositories:

```json
{"projects": {"/work/client": {"route": "client", "allow_training": false},
              "/work/own": {"allow_training": true}}}
```

Without a bound lane, `models.json` accepts harness facts, for example `{"training": {"codex": "no"}}` when your account warrants it.
A bound lane's fact wins over machine overrides; otherwise overrides win over catalog defaults: local Pi `no`, DeepSeek `yes`,
everything else `unknown`. Role-only routing and fallback skip refused candidates; explicit models and resumes fail visibly.
Admission checks again before launch, with no interactive prompt. Projects without a matching rule retain native routing.

### Sign in

Run these in your terminal when a login expires:

| Harness | Sign-in command |
| --- | --- |
| Codex | `codex login` |
| Claude | `claude auth login` |
| OpenCode | `opencode auth login` |
| Grok | `opencode auth login --provider xai` (OpenCode login, not the Grok or Z.ai CLI) |
| GLM (Zai) | `opencode auth login --provider zai` (OpenCode login, not the Grok or Z.ai CLI) |
| DeepSeek | Free model needs no login; other providers use `opencode auth login` |
| Pi | `pi auth login <provider>`; Pi manages its own provider login |

Readiness uses existing CLI status or local login presence checks, without an authenticated canary.
Pi explicitly reports provider login unverified; a stored OpenCode login does not prove its token still works.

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

### Completion

Clients advertising the [MCP Tasks extension](https://modelcontextprotocol.io/extensions/tasks/overview)
receive a durable task immediately from `run`. The host polls without model inference and
can wake the model with the terminal answer, diagnostics and receipt. Task IDs are full session IDs.
Stdio tool calls run concurrently; status polling stays responsive during launch probes.
`tasks/get` survives reconnects and MCP restarts, and `tasks/cancel` uses the same identity-validated stop path.
Terminal results stay outstanding until a terminal `tasks/get` or single-session `list` read
records `delivered` in `state.json`. Lists mark outstanding results, including older runs, without acknowledging them.
Reads remain replayable after acknowledgement and restart, including when a terminal response is lost.
Acknowledgement records a server-side read, not confirmation that the host received the response.
Poll status text follows the [Headline format](docs/dev/integrations.md#headline-status-format).
Other clients receive the launch result and live link; call `list` for status.
Single-session descriptions expose `full answer: <path>` for done answers longer than 4000 characters.
Updates take effect when the host reconnects the MCP process.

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
calling it). Anything beyond one local user belongs in a reverse proxy. The MCP app panel was dropped: Claude Desktop gives panels no way to
call tools.
The CLI runs the same three verbs without an MCP host (from this checkout, prefix with `PYTHONPATH=src uv run --locked`):

```sh
python -m delegate run --role scout --brief-file brief.txt --cwd /path/to/repo
python -m delegate list --all --json
python -m delegate list SESSION
python -m delegate list --models
python -m delegate run --session SESSION --brief "Continue with the findings"
python -m delegate stop SESSION
```

`run` also accepts `--brief TEXT`, `--model`, `--title` and `--owner`; it prints the session ID and live link.
`run --session SESSION` accepts either brief form or reuses the saved brief. `list --json` emits records (one object for inspection,
an array for a list; `--models --json` emits a catalog string). Exit codes: 0 success, 1 operation or conditional validation
failed (including stop uncertainty), 2 CLI parse errors.

Workers must not run git mutations. `run(session=ID)` resumes an inactive vendor session as a new run, retaining its
last selected harness, model, sandbox, role, cwd and vendor reference. A new `brief` is optional; supplied `role`,
`cwd`, `owner` and `title` are ignored in favor of saved values. `model` is refused with `session`.
Resumption rechecks identity and project consent.
Finished `list` rows and inspection show `resumable` when a vendor session reference exists; live sessions omit it.
Workers in owner-selected linked worktrees receive temporary mise trust for config files at the exact requested cwd;
see the [trust boundary](docs/dev/integrations.md#worker-policy) before selecting an untrusted worktree.

Evidence: command cards show output tails and typed reasons; failures open expanded. See
[Registry and evidence](docs/dev/integrations.md#registry-and-evidence) for failure classification and token accounting.
The page displays and copies the full final answer; completed answers with problems appear amber.
Session detail lists each attempt's harness, model, state, reason and tokens. The Spend page (`#/spend`) shows 7/30 local
calendar days by model, role or owner, with daily token bars, cached share and a table alongside observed Codex quota.
The quota meter says “observed limit use, not cost”. Command minutes coverage is available in a collapsed section.
`list` lists the newest 10 runs within seven days, one line per run: short id, state, model, title, compact tokens and
the first problem (at most 60 characters), or only the outcome reason for a failure. It counts older runs omitted;
`scope=all` lists all owners and history, newest first. List rows omit transcript paths, full-answer paths and recovery guidance;
single-session results and task completion retain detailed diagnostics. The page keeps its own history.

Console API: `GET /api/spend?days=30` aggregates attempt tokens by day, role, model, harness and owner.
`GET /api/ping` identifies the data root and plugin version; `GET /api/overview` returns limits, live sessions plus
the newest 10 published sessions plus unfinished and undelivered sessions, speed medians and issues. Active sessions are always listed
and do not consume the history cap; combined rows are newest first. `GET /api/session?id=<32 hex>&after=<line offset>` returns
one row, the full answer, brief (up to 32,000 characters), incremental activity and Codex per-turn tokens.
`POST /api/stop` accepts `{"session":"<id>"}` with the same-origin header; continuation stays with the calling AI.
All worker text is JSON data, separate from static HTML. See the [API contract](docs/dev/console-api.md).

Runtime: `src/delegate/`; tests: `tests/rebuild/` plus structural and policy tests.
Development setup: `just tools`, then `uv sync --locked`. Tool pins live in `.config/mise.toml` and `.config/mise.lock`.
Validate: `just check`; `just release-check` is the release gate.
The regular gate checks Python, the launcher and the console, including coverage and a temporary build comparison.
See [integration details](docs/dev/integrations.md) for readiness, attempt records, custody limitations and source provenance.

### Claude pane

Run `/delegate-pane` in Claude to open the read-only, all-owner session table (automatic in Desktop).
The headline gives one verdict: red problem, amber watch, orange working, green clear or grey blind.
The bold headline is the worst reason; “▸ N more” expands the remaining reasons without repeating it.
Click a session reason to open its details.
Python decides severity: running 30/60 minutes, quiet three minutes or existing stuck, queued 10/30 minutes,
unacknowledged failures or rejected verification, repeated title within the same parent over six hours, limit pace,
and finished results not read yet. Failed starts under 30 seconds with no tokens are watch; owner-stopped runs never count.
Inspection acknowledges failures and unread results across restarts. Clicking a stuck worker does not clear its alert.
Tabs are Live (working first, then done since you left), Needs you (failures, stuck, rejected verification, unread results),
and Earlier (the rest). Python selects Needs you initially only when it has rows and the verdict is problem or watch.
Each tab groups rows by issuing session, with the current session first, then active/attention groups.
Bold owner headers fold both ways and retain their state; tree connectors and labelled rules separate rows and sections.
“✉ result not read yet” means the worker finished but its result has not been read; the Needs you legend explains present kinds.
“Since you left” starts at the previous visit's last render after 30 minutes away; the first visit uses 24 hours.
Rows start with a status emoji and bold title (plain glyphs in the terminal).
Their dim second line shows waiting/thinking/reason, duration, harness, model and a new-token bar scaled to visible rows.
Click for the last six messages, commands, reads, edits, searches, tests, errors or final result with relative timestamps.
Long tail lines are ellipsized at 90 characters, with full text on hover; missing logs show the current command or “no activity recorded”.
The detail footer shows fresh, output and cached tokens; selected running sessions re-poll every three seconds, finished ones once.
The licences line groups capacity by Codex, Claude, GLM, Grok and DeepSeek, worst first; local Qwen is omitted.
Pills contain only a state icon, source name and one number (usage percentage or failed-start count).
Missing readings are hollow for sources used in the last seven days.
Three consecutive failed starts turn a source red (one or two are watch), ignoring owner-stopped runs.
Stale readings are dim, keeping the floor-projection colour; freshness is 1% of the window, clamped to 5–60 minutes.
Click a pill for one detail line with every window, projection, reset and reading age.
After four pills, additional healthy sources collapse to “+N ok”; alerts always remain visible.
Claude's native session usage supplies 5h and weekly windows during the existing refresh, with no configuration or extra timer.
Only “🏠 This session” adds context percentage (amber ≥70%, red ≥85%) and estimated session cost, e.g. “ctx 62% · ~$3.40”.
At ≥85%, one watch reason says “This session context 88%: compact or hand off”, including estimated cost when available.
Absent fields or a failed usage call add nothing; worker data still refreshes.
An empty native rateLimits array adds no reading. Gateway spend limits are ignored.
The pane has four blocks: verdict, licences line, activity strip and tabbed sessions.
Activity uses a fixed since-last-visit window clamped to 6–24 hours, with at most five harness lanes
(Codex, Claude, GLM, Grok, other). Bars are at least three pixels; active states extend and pulse to now.
An empty window says “No runs since …”. Hover a bar for title, duration and new tokens; click its lane label for spend and waste.
The terminal shows one text line per lane. Spend uses rolling 24-hour and seven-day windows, assigned by run creation time.
Fresh input is max(0, input − cached); new is fresh + output. Hit is cached/input, weighted only over runs with input ≥200k;
small runs show n/a. The strip's pair is 24-hour new and hit, coloured by cache waste against the seven-day new-per-run baseline.
Lane details show both windows, model families, median fresh per run and command failure percentage where counts exist.
Command counts are saved at finish from the same folded evidence as problems; policy-blocked commands are excluded.
Old records remain unknown. Missing counts are stated and omitted; percentages use observed commands, never problem strings.
Command-failure tax flags ≥25% per run or ≥15% over 24 hours; both 24-hour and seven-day ratios use recorded counts.
Waste flags name an owner action: batch premium micro-runs, resume warm siblings (a title heuristic), fix failing commands,
name files for heavy reads, or check cache-prefix breaks. Standing cost is a note, not an alert.
Cache waste joins verdict reasons, still capped at three: hit <80%, >2.5× usual new/run, or >400k fresh in one run is red;
hit <90%, >1.5× usual, or ≥15% commands failed is amber. Unknown hit stays neutral unless another waste rule applies.
It refreshes every three seconds. A failed refresh or a snapshot older than 15 seconds shows “No fresh data · as of …”
and freezes local elapsed text. A section rendering failure leaves the other sections usable.
Arrow keys scroll. Close details by clicking again or pressing Esc.
Run native pane/formatter tests with `uv run --locked python dev/check_pane.py` (requires Claude Code).
The installed plugin also provides `/bin/sh /path/to/plugin/launch.sh feed snapshot`: one compact JSON object,
all retained sessions, no answer bodies. Optional `--since EPOCH` sets the visit boundary;
`--usage CONTEXT_PCT:COST_USD` supplies current-session figures (empty fields stay unknown);
`--ack ID,ID` supplies inspected failures; repeated `--limit claude:five_hour:25:RESET_EPOCH` supplies native windows.
`feed tail --session ID [--n 6]` returns normalized `{at, kind, text}` activity, using the console parser and redaction.
It reads at most 64 KiB of the log and returns an empty list on failure. The MCP tool list is unchanged.
