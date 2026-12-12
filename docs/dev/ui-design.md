> Historical / superseded: the Needs review group and browser resume composer were superseded by 30-day History
> and continuation through the calling AI. See [design.md](design.md) and [console-api.md](console-api.md) for the current console.
>


# Delegate: quiet evidence

Hybrid: Claude Desktop warmth, serif titles, one live pulse. Reject dashboard tiles: they fragment the conversation. Reject theatrical loaders: silence is evidence. Reject a decorative composer: continuation must work.

## Structure

Desktop grid: 304px sidebar / flexible session; reading column ≤760px. At 721–1040px sidebar becomes 264px. At ≤720px it collapses behind a native “Sessions” disclosure above the conversation; opening it takes document space, never overlays content. Quota sits below navigation, with report age, percent used and reset time; absent without evidence.

Sidebar: Running, Needs review, collapsed History with search by title/owner/id. Each contains collapsible owner groups using `owner_label`, newest first. Rows: title; owner; harness/actual model with “asked X” when requested; state and activity/end age. Use anchors, `#id`, Back and `aria-current`.

Running includes launching. Newly observed terminal sessions enter Needs review until explicitly opened visibly; no expiry (owner instruction supersedes reassessment’s tentative hour). Existing reviewed completions stay hidden in History. Preserve `delegate.review` and cross-tab storage events; default selection never acknowledges. First-load `since` remains now−3600s for done/stopped; failures/interrupted/unknown stay until opened regardless of age. Subsequently observed completions never expire. Keep the selected result open after acknowledgment.

Session: compact header (serif title, owner, harness/model, asked model, Info; Stop only while active); live-only status strip; terminal result card first; right-aligned brief; chronological activity; plain footer. Full answer and Copy belong together. Commands disclose output, elapsed/offset and explicit exit status; missing exit means “exit unknown”. Info retains fields and transcript path. Composer appears only after shared resume/endpoint works; textarea + “Resume”, successful submission selects successor.

## States

Eye order below is first → second → third. Unmentioned existing brief/activity remains readable; terminal states have no live strip.

### Launching
Strip “Starting worker · 8 s” → brief → empty story “No activity recorded yet”. After 60s: “Still starting after 1 min”.

### Running
Newest activity → strip “Working · 1m 48s”, “last activity 12 s ago”, “running: python3 -m unittest” → brief. No events: “No activity recorded yet”; age starts at worker start.

### Silent 2+ min
Strip “No activity for 2 min” → last recorded command → brief. Footer “No new activity recorded; the worker may still be running.” Never infer stuck.

### Done
Result “Result”, full answer, “Copy answer” → “Done in 3m 12s” → story.

### Failed
“Failed after 42s” → reason “quota: Provider limit reached.” → last activity. Missing reason: “No failure detail was recorded.”

### Stopped
“Stopped after 1m 08s” → stop evidence → partial story. Verified: “Stopped. No processes left.” Uncertain: “Stop sent, but the processes could not be verified.” Survivors: “Stopped, but 2 processes survived: 123, 456.” Pending: “Stop sent. Waiting for the worker to end.”

### Interrupted
“Interrupted” → “The worker disappeared without a result (for example after a reboot).” → story.

### Unknown
“Completion is unknown. Inspect before resuming.” → recorded activity → Info.

### Empty
“No sessions yet.” → “Ask an agent to delegate something.” → navigation. With history: “Nothing running. Pick a session on the left.”

### Loading
Sidebar “Loading…” → blank main → static chrome; retain previous detail during subsequent loads.

### Disconnected
“Disconnected: the delegate server ended.” → “Last connected 12 s ago. Retrying every 2 s.” → retained view labelled “Last known state: Running”; disable mutations, freeze evidence age.

## Components

Plain JS returning DOM: `sidebarRow(session, selected)` navigation; `statusStrip(session, now)` evidence; `message(item)` inert prose; `commandCard(item, {pulse})` disclosure; `resultCard(session)` outcome/Copy; `notice(text, tone)` feedback; `composer(session, {canResume, onResume})` gated form.

## Tokens, behavior, access

CSS `--bg/side/card/fg/dim/line/accent/ok/warn/bad`: light `#faf9f5/#f0eee6/#fff/#242420/#68675f/#c9c5b8/#a94c31/#276b46/#815916/#ae352b`; dark `#262624/#201f1d/#30302d/#faf9f5/#b6b3a9/#77756b/#e39b7f/#8bc69b/#e1bb77/#f59b8d`. `--s1…s6`=4/8/12/16/24/32px; `--radius`=12px; `--small/body/title`=12/15/24px; system sans/Georgia/mono; `--fade/pulse`=150ms/1600ms. Pulse only current command (strip fallback), static during silence; new lines fade opacity once, never initial history. Reduced motion disables both.

Contrast ≥4.5:1 text, ≥3:1 focus/controls; states use words. Focus: skip link, preview controls, Sessions, sidebar, header, story, footer. Polite live region announces transitions/actions only, never every tick; retain focus/selection/scroll/disclosures with keyed updates. End/jump respects text editing; sticky bottom only when already near bottom.

Keep reassessment stages/contracts: compact JSON list/detail/ping, stdlib server, 2s visible polling (10s hidden/list-only), monotonic responses, caps with notices, inert DOM-built markdown, Host/Origin/CSP. Delete whole-page poll replacement, rotating verbs, shimmer/glow/spinner/top bar, fake composer, title flashing, count-based freshness and false success ticks. Resume remains stage 6 gated.
