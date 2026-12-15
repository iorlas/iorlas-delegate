# Delegate console

React, TypeScript, Tailwind v4 and Vite. The Python server serves `dist/` at `/`; generated assets are under `/assets/`. Navigation uses
hashes (`#/`, `#/session/<id>`, `#/history`, `#/spend`; `#/ledger` redirects), including existing `#<id>` links.

Dependencies are already installed in this worktree. No new packages are required.

```sh
cd console
VITE_FIXTURES=1 pnpm dev
```

The opt-in fetch shim serves `fixtures/overview.json` and `fixtures/session.json` and `fixtures/spend.json` through the exact API shape,
rebasing sample times together. It supports incremental cursors, unknown IDs, and Stop locally. Without `VITE_FIXTURES=1`, all API calls
use the same origin: serve the built console from the Python server for real data. Vite alone has no backend proxy.

```sh
pnpm exec tsc --noEmit
pnpm exec vitest run
pnpm exec vite build
```

**dist is committed; never edit it by hand.** Rebuild after changing sources. Node and pnpm are development tools only; the installed
plugin needs no Node runtime. The coordinator handles staging and commits.

The production build has external scripts/styles/icons, no external fonts, no eval and no inline scripts. The server currently sends
`default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; font-src 'self';
frame-ancestors 'none'; base-uri 'none'; form-action 'none'`. Inline styles support the console's computed geometry. The development
server's HMR requires Vite's development CSP allowances; those are not needed by dist.

Quota uses the existing `quota.snapshot` shape (`codex.windows[].used`). Session responses do not include `now`: the immediately preceding
overview's `now` is the detail freshness watermark. Overview polls every 2 seconds in the foreground and 10 seconds hidden; the visual clock
pauses hidden.
Detail cursors catch up on return. Worker Markdown allows GFM but no raw HTML execution or images. HTML source appears as inert text.

Overview timelines show spans and hatched unobserved time. Failure counts have no event timestamps in overview: their pins are explicitly
located at last activity, never presented as exact failure times. Opening a session adds its command intervals and message ticks. Unknown
terminal end times stop at the last activity rather than claiming ongoing work.

The collapsed command minutes coverage view fetches details only while open, in batches of three, and reuses cursors. Overlapping command
intervals count once per session. Capped/missing recordings leave time unobserved; coverage is a lower bound. Model totals sum session
minutes, including concurrent work. Turn speed uses output tokens divided by the interval since the previous token event; the first event
has no measured speed.

Spend polls `/api/spend?days=7|30` and uses overview's observed Codex quota. Daily bars use the server’s calendar keys; the sortable
accessible table and chart group by
model/harness, role or conversation (full launcher ID, never display name). Solid tokens are output + uncached input; cached input is
lighter. Table share uses known
input + output and is labelled as of known usage. Missing observations leave numeric sums as lower bounds (≥). A session can belong to
multiple fallback model groups; regrouped session counts sum those memberships.

Overview and History group workers by launching conversation. Explicit names can change; full launcher IDs define identity.
A pinned attention lane shows live runs stuck or quiet for at least 60 seconds, plus unopened, undelivered results finished more than ten minutes ago. Launcher identity provides no reliable parent-liveness signal; the ten-minute grace period lets the parent AI collect its result. Delivered outcomes are history, including failures and questions.
It shows five rows; +N more expands in place, and Clear acknowledges all current rows (live evidence remains).
Each launcher has one group: running workers first, then results from the last 24 hours, unread first.
Groups with running work come first by newest running start; result-only groups follow by newest result.
Older results remain in History. A fresh browser records its unread baseline; earlier results start opened.
Info shows copyable launcher identity without a worker link.

Settings reads the installed plugin version from `/api/ping`; the console package has a fixed private version.

Command links use `#/session/<id>?cmd=<n>`, where `n` is the command’s first recorded activity line.
Opening a link expands, highlights and focuses that command; unavailable recordings show a notice.
In a session, `j`/`k` move between commands, `f` moves to the next failed command (wrapping), and `End` follows the latest activity.
The `?` disclosure lists these shortcuts. Typing, modifier keys and selected text suspend shortcuts.
Output previews show a bounded tail; “Show full tail” reveals up to 1,500 recorded characters, not omitted output.
Recognizable unified diffs retain their `+`/`-` signs and offer a plain-text view.

Theme is persisted locally; spacing uses one density.
Spend bars use one accent and a lighter cache texture across all groupings. The top-three-session token share uses server-computed known
session sums over the whole period,
including partial observations. Unknown counts are reported separately and do not erase measured usage.
Table speed uses overview’s model median over seven days; owner/role speeds have no measurement and remain unknown.

Watch one worker with its session’s Watch action (`#/watch/<id>`); Exit watch or Esc returns to the session.
The ? hint documents the shortcut. Motion marks newly received activity only and respects reduced motion.
Browser notifications default off; Settings provides a remembered opt-in.
Only transitions into attention notify across all views (Run stuck / Unclaimed result), deduplicated across tabs
(using Web Locks when available). The existing macOS notifier is independent.

Session command summaries keep the command, outcome and duration together. Expanded evidence contains offsets, exit codes,
recorded size and distinct command/output/link copy actions. The brief and secondary metrics stay collapsed while reading.
The 30-day Spend chart combines consecutive days with confirmed zero usage; its date range retains every server calendar key.

Blueprint uses Biome for linting across sources, tests, fixtures and tool configuration.
The formatter and import organizer are disabled to retain the compact source layout;
the structural Blueprint formatter checkpoint checks the config and gate command,
not whether formatting is enabled. The source line limit is enforced by the Python gate.

Overview shows running, attention and unread result counts. Opening a finished worker clears its accent dot and bold title.
The shared attention classifier excludes ordinary command failures on completed workers.
Lists have glyph states and independent evidence links; no notes, diagnostics or expanding worker rows.
Desktop uses State, Worker, Evidence, Model, Elapsed, Activity and Tokens; phones omit model/tokens.
Working glyphs rotate only with activity under 60 seconds; disconnect and reduced motion stop rotation.
Silent work keeps a still amber LoaderCircle and a Clock duration chip. Failed/interrupted/unknown share CircleX.
`?cmd=denied|failed|latest|error|policy` resolves recorded evidence; numeric links use the first recorded line.
Denials show `≥1`; command failures use X with failed/total counts. Finished links open the answer.
Two top-bar quota meters always show 5h and weekly observations, with distinct stale and unavailable states.
Each window shows its own reset inline only below 20% remaining. Speed stays in the Spend usage table.
Stop requires a separate inline confirmation and is never fixed in the phone thumb bar.
Use `?fixture=fleet` with fixtures enabled for 40 workers in five conversations; add `&disconnected=1` to freeze after one snapshot.
Info omits absent fields, duplicate names, unknown usage blocks and live end times; host session IDs are copyable.
Command cards omit recorded-character counts and repeated outcome paragraphs; metadata and recorded output remain available.
