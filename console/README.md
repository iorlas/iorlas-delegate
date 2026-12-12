# Delegate console · 0.66.0

React, TypeScript, Tailwind v4 and Vite. The Python server serves `dist/` at `/`; generated assets are under `/assets/`. Navigation uses hashes (`#/`, `#/session/<id>`, `#/ledger`), including existing `#<id>` links.

Dependencies are already installed in this worktree. No new packages are required.

```sh
cd console
VITE_FIXTURES=1 pnpm dev
```

The opt-in fetch shim serves `fixtures/overview.json` and `fixtures/session.json` through the exact API shape, rebasing sample times together. It supports incremental cursors, unknown IDs, and Stop locally. Without `VITE_FIXTURES=1`, all API calls use the same origin: serve the built console from the Python server for real data. Vite alone has no backend proxy.

```sh
pnpm exec tsc --noEmit
pnpm exec vitest run
pnpm exec vite build
```

**dist is committed; never edit it by hand.** Rebuild after changing sources. Node and pnpm are development tools only; the installed plugin needs no Node runtime. The coordinator handles staging and commits.

The production build has external scripts/styles/icons, no external fonts, no eval and no inline scripts. It works with `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'`. The development server's HMR requires Vite's development CSP allowances; those are not needed by dist.

Quota uses the existing `quota.snapshot` shape (`codex.windows[].used`). Session responses do not include `now`: the immediately preceding overview's `now` is the detail freshness watermark. Detail polling is suspended while hidden; the cursor catches up immediately on return. Worker Markdown allows GFM but no raw HTML execution or images. HTML source appears as inert text.

Overview timelines show spans and hatched unobserved time. Failure counts have no event timestamps in overview: their pins are explicitly located at last activity, never presented as exact failure times. Opening a session adds its command intervals and message ticks. Unknown terminal end times stop at the last activity rather than claiming ongoing work.

The ledger fetches details only while open, in batches of three, and reuses cursors. Overlapping command intervals count once per session. Capped/missing recordings leave time unobserved; coverage is a lower bound. Model totals sum session minutes, including concurrent work. Turn speed uses output tokens divided by the interval since the previous token event; the first event has no measured speed.
