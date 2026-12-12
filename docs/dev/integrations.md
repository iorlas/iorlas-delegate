# Delegate integration

Delegate is independent of iorlas-task-loop. It no longer publishes runs or limits for the task-loop dashboard.

The stdio MCP entry point is `/bin/sh launch.sh`. Tools: `run`, `sessions`, `stop`, `resume`.
`run` accepts a brief, required role (`scout`, `build`, `think`) and optional model (alias, cataloged id or `harness:id`).
Roles map to low/mid/high tiers and low/medium/high effort; only `build` permits project writes.
Ordered catalog aliases in `src/delegate/routing.py` define each tier. Only installed, supported, login-ready models qualify.
DeepSeek also requires the exact zero-price model check. No ready model fails before launch, naming each candidate and its reason.
Optional machine-local `app_dirs.config_dir("delegate")/models.json`: `{"tiers":{"high":["astra","sol"]}}`.
Only supplied tiers override defaults; empty lists disable tiers. Unknown aliases or tier names fail, as do duplicate aliases within a tier.
Models absent from every effective tier are unavailable. `sessions scope=models` reports membership and effective lists.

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
The metadata snapshot and capability-protected localhost page read the same registry.
MCP EOF or termination closes its listener, while each detached finite supervisor stays with its worker.
Stop validates native PID/start/boot identity through stream-proc; unknown identity is never permission to signal.
A missing result never means success. Strong custody after supervisor SIGKILL remains a shelf limitation.

Workers receive fixed sandbox choices, scrubbed credentials, repository instructions, and git/secret rules.
Claude uses a private PreToolUse filter; Codex uses read-only/workspace-write with network disabled and approvals never;
OpenCode uses any-agent's sandbox and pinned provider profiles. These text filters are accident filters, not credential isolation.
No host grants or unrestricted execution endpoint exists. Signals go through stream-proc only.

Dependencies are declared in `pyproject.toml` and locked in `uv.lock`; shelf packages come by immutable git tag;
no vendoring; the plugin starts through `launch.sh` and needs uv and git on the machine.
The launcher uses Python 3.12 and keeps its environment in the user cache, keyed by the install path and lock contents.
Workers and the page server inherit that interpreter through `sys.executable`. Notify commands quote it for the shell.
Hot upgrades require identical lock bytes; otherwise tool results request a reconnect.
