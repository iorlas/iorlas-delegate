# Delegate: agreed design

Decisions are Denis's unless marked `(proposed)`. Inputs: `reassess-ui.md`, `ui-design.md`,
`ui-mockup.html` and analysis of real sessions. Current behavior is documented in the
[README](../../README.md); execution and custody details live in [Delegate integration](integrations.md).

## Purpose

- Primary user: the calling AI. It starts workers, then continues from their results.
- Denis opens the page to see what is running, what went wrong and how much limit remains.
- Completion belongs to the calling owner. The page can stop work; continuation stays with the AI.
- One machine, with cwd chosen by the caller. Orchestrator and worker harnesses are independent.
- Cost and transparency guide the console; command filters are accident filters with harness-specific limits.

## Decisions

- Keep the tool surface small. Roles set permissions and effort; prose never reclassifies a role.
  Model selection, fallback and local configuration follow the [README](../../README.md).
- Read-only output is final text. Requested file contents do not authorize a file write.
  The implementation contract lives in `policy.instructions`.
- Before execution, Claude PreToolUse, Codex PreToolUse and OpenCode's sandbox/permissions can block.
  Command-text findings after execution record problems; they do not stop read-only runs.
  Enforcement, Pi's unsandboxed access and observed file/ref changes are owned by
  [Worker policy](integrations.md#worker-policy) and [Pi integration](integrations.md#pi-integration).
- Preserve completed answers with visible problems. Observed concurrent file changes do not establish attribution.
- Show tokens and observed quota; API lanes also show harness-reported dollars from the admission ledger.
  Missing usage stays visibly unknown or incomplete.
- Worker text is untrusted data. The console renders Markdown without raw HTML or images.
- Ship the built console; runtime installs need no Node. `just release-check` verifies the committed build.
- Completion delivery is script-owned; its acknowledgement race is documented under
  [Completion delivery](integrations.md#completion-delivery).

## Console direction

The [console API contract](console-api.md) owns issue thresholds and response fields;
[Delegate integration](integrations.md) owns retention, speed sampling and usage accounting.
The README describes the implemented session and spend views.

Planned lag views label silence “unobserved”: current records cannot separate model generation, network wait and idle.
Candidates are a per-session command strip, shared-clock worker lanes and an elapsed-minutes ledger.
Use real work for speed observations, with sample counts; elapsed command minutes are not subscription usage.
Pruning and MCP strategy remain future work. Per-harness sandbox settings and the Codex pre-execution hook are implemented.
