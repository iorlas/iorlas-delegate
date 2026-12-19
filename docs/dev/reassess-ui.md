> Historical / superseded: the Needs review group and browser resume composer were superseded by 30-day History
> and continuation through the calling AI. See [design.md](design.md) and [console-api.md](console-api.md) for the current console.
>


# Reassess: the live page (whole UI)

Run on `src/delegate/panel.html`, `panel.py`, `web.py`, `quota.py` at `01db4b3` (main, 0.63.0). Assess and design only; no repo file other than this one was written.
Run by a fork of the owner's session: it could not start a fresh reviewer subagent, so the stage 6 review is `self`.

Override: none.
Plain:
- The page shows every delegated session, live activity, the final answer, the Codex limit meter and a Stop button. The look is good and stays.
- Every 2 s the whole page is thrown away and rebuilt. Keyboard focus, your scroll position and a collapsed group are lost each time (observed in a real browser).
- Every 2 s each open tab downloads every session with its activity: 198 KB for 24 sessions today, growing with history.
- The final answer is cut to 1,500 characters (7,197 in the stored result). A failed run shows no reason. The "composer" is a fake: Resume is always disabled.
- The animation says "working" in silence. It never shows how long ago the worker last did anything.
- First move: change what the server sends (small JSON list plus detail for the opened session) and make the page update in place. Then calm the motion, show real age, show outcomes, group by lifecycle.
- End: same look, one stable page, running / needs-review / history groups, honest status, a composer that works only when resume works.
Verdicts: restructure 2, adjust 8, extract 1, keep 2, defer 1. First move: stage 2 (F1+F2 together: JSON API and in-place rendering).
Request: none named as a solution. Owner's goals answered per finding: immersion (F2, F3), honest lifecycles (F4, F5, F7), completed sessions hidden by default (F7), real composer only when resume works (F9).
Scope: `src/delegate/panel.html`, `panel.py`, `web.py`, `quota.py`; reads `registry.py` fields and `worker.py` results. Owner goal (Denis's words in this session): "100x more immersion ... simulate UI of claude desktop"; "completed sessions can be hidden by default"; direction chosen: Hybrid (keep the look, one live pulse and fade-in, drop rotating verbs and shimmer, show real activity age, "no activity for 2 min"); "a real composer only when resume works"; tokens matter (page costs none). Users: Denis, watching what his agents delegated (README.md, "Live page").

Surfaces:
| surface | paths | profile | signal |
|---|---|---|---|
| browser page, one static HTML file, vanilla JS, no build | src/delegate/panel.html | web-ui, partly (no framework, no components.json) | panel.html:1-156, no package.json in repo |
| loopback HTTP server (page + 2 JSON routes) | src/delegate/web.py, panel.py | core checks only (backend-api profile not run; generic) | web.py:40-113 |

Profile fit: web-ui assumes React/shadcn kits. Its checks W1-W9 were run where they make sense for a single HTML file; shadcn companions n/a. The server half ran on the core alone.
Companions: Web Interface Guidelines, vercel-labs/web-interface-guidelines@434b7f9 `command.md`, fetched and read in full 2026-12-12 (document, not installed): fed C8, C7, C5, W8, motion and performance checks. shadcn rows and composition-patterns: n/a (no `components.json`, not React). WAI-ARIA APG pages: not read (no custom widget with an APG pattern; only native `<details>`, `<button>`).

Inventory:
| capability | source | version | evidence |
|---|---|---|---|
| `<details>`/`<summary>`, `<button>`, `<a href>`, hashchange, localStorage, `Intl`, `prefers-color-scheme`, `prefers-reduced-motion`, `navigator.clipboard` | platform (browser) | n/a | used: panel.html:26-27, 3-4, 135 |
| Python stdlib `http.server`, `json`, `urllib` | platform | Python 3.12 | web.py:5-12 |
| Dependencies of the page | none | n/a | panel.html has no external script or style |
| Registry fields the page reads | local | n/a | registry.py `status()` returns request + state + `session_dir` + `transcript` (registry.py:152-170); NOT result.json fields |
| Fields present in the row but not sent | local | n/a | `vendor_ref`, `resumed_by`, `stop_requested`, `interrupted_at`, `role` (searched `panel.py:62-85` FIELDS; keys listed from a live row) |
| result.json fields: `outcome` {reason, detail, source}, `error`, `stop`, `timed_out`, `activity_capped`, `summary.text` | local | n/a | worker.py:170-195, classify.py:40-43 |
Unused installed: none (no dependencies; searched panel.html for `src=`/`href=`/imports: 0).

Workflows:
| outcome | steps (cited) | dead ends or extra steps |
|---|---|---|
| see what a delegate is doing | open the Live view link (`#id`), page polls every 2 s (panel.html:155), activity list, spinner (:116) | silence looks identical to progress (verbs rotate, :130); no last-activity age |
| read the answer | open finished session, last message highlighted (:98,108), Copy (:109) | answer cut at 1,500 chars (panel.py:46), Copy copies the cut text |
| find out something finished | tab title flash only if the tab was hidden when it ended (:70), cleared on return (:154) | nothing remains after returning; failures get the same ✅ text; finishing while the tab is closed leaves no sign |
| stop a run | Stop in the composer (:121), result text in `#notice` (:150) | text overwritten by the next poll ≤2 s later (:84, :144) |
| continue a run | Resume button (:121) | always disabled; text says "Ask your agent to resume" |
| find an old session | sidebar lists all sessions by owner, always open (panel.py:114) | no hiding, no search |

Model (one object: the session, plus the owner group):
| object | calls to action offered | transitions present | required by L6 and missing |
|---|---|---|---|
| session | select, Info toggle, Copy, Stop, End key jump | launching → running → done/failed/stopped/interrupted/unknown (registry.py:20, 170-180); stop: stop_requested then stop_report (worker.py:278-299) | page shows no failure reason (F4); `uncertain` ignored (panel.html:150); stop_requested not shown; empty state exists only for zero sessions (:89); loading/error: only "Disconnected" (:145) |
| owner group | collapse (summary) | none persisted | collapse reverts on every poll (panel.py:114 `open`) |
| quota meter | none | reported by Codex files (quota.py:27-51) | none |
Hypotheses (sent to Open): resume chains of two or more hops matter (1 of 24 sessions here has `resumed_by`); a completion sound is wanted.

Units (counts: JS functions 17 in one file plus 1 CSS block; Python units 25 across 3 files):
| unit | level | lines | consumers | checks with findings |
|---|---|---|---|---|
| CSS block | styles | panel.html:2-43 (42) | page | F3, F10 |
| el, inline, markdown | primitive | :51-57 (7) | show | F6 |
| ago, left, favicon, elapsed, steps | primitive | :58-64 (7) | show | F5 |
| show() | container + layout + page in one | :65-128 (64) | poll, click, visibilitychange, boot | F2, F3, F4, F5, F7, F9, F10 |
| tick, interval timers | component | :129-130 (2) | boot | F3 |
| click handler | container | :131-138 (8) | page | F8 |
| status, stop | container | :140, :148-152 (6) | click | F4 |
| poll | container | :141-147 (7) | boot | F1, F2, F13 |
| keydown (End), visibilitychange, boot | container | :153-155 (3) | page | clean (source) |
| panel.EMOJI, ACTIVE | consts | panel.py:13-14 (2) | button; web.serve (ACTIVE) | F1 (duplicate of panel.html:49) |
| esc, script_value | primitive | panel.py:17-24 | button, snapshot | F1 |
| tail | component | panel.py:29-52 (24) | snapshot | F5 |
| brief_text | component | panel.py:55-59 (5) | snapshot | clean (source) |
| FIELDS | const | panel.py:62-85 (24) | snapshot | F4, F9 |
| button | component | panel.py:88-105 (18) | snapshot | F1, F8 |
| snapshot, page | container | panel.py:108-140 (35) | web.Handler, tests | F1 |
| Handler (reply, allowed, do_GET, do_POST) | container | web.py:40-113 (74) | server | F1, F9; allowed/reply keep (F12) |
| Loopback, Hub | component | web.py:27-37, 116-149 (46) | serve, tests | clean (source) |
| state_file, saved, saved_url | primitive | web.py:152-174 | Manage | clean (source) |
| reachable | primitive | web.py:156-162 | Manage.start | F1 |
| Manage | container | web.py:177-212 (36) | server.py | clean (source) |
| serve | page (entry) | web.py:215-233 (19) | `python -m delegate.web` | clean (source) |
| quota: label, windows, codex, snapshot | component | quota.py:15-56 (42) | panel.snapshot | F11 (keep) |
Duplicate clusters: state→emoji map in panel.py:14 and panel.html:49; "running" set in panel.py:13 and panel.html:49 (`LIVE`); session label `title or id[:8]` (panel.py:98) vs `title||session_id` (panel.html:90) differ.

Checks:
| check | status | findings or reason |
|---|---|---|
| C1 process | checked | F5, F7, F9 |
| C2 life cycle | checked | F4, F7, F9 |
| C3 status | checked | F3, F4 |
| C4 control | checked | F2 (focus, selection, scroll lost), F9 |
| C5 errors | checked | F4 (no failure cause) |
| C6 consistency | checked | F1 (two renderers of one row) |
| C7 discoverability | checked | clean (source): primary actions labelled; `.down` has `title` only (F10) |
| C8 native | checked | F8, F10 |
| C9 structure | checked | F1, F2 |
| C10 sourcing | checked | F6; no library needed elsewhere |
| W1 hand-rolled primitive | checked | clean (source): native `<details>`, `<button>`; no hand-made dialog, popover or tabs |
| W2 library-shaped need | checked | F6 (markdown subset): library rejected |
| W3 layout duplication | checked | clean (source): one layout |
| W4 forked variants | checked | clean (source) |
| W5 flag proliferation | checked | clean (source): module globals `info`, `stick`, `selected` only |
| W6 overlay choice | checked | n/a: no overlays |
| W7 chrome | checked | F9 (Stop lives in a fake composer) |
| W8 custom widget a11y | checked | n/a: no custom widget; `aria-selected` misused on buttons (F8) |
| W9 tokens | checked | clean (source): colours are CSS variables; 4 raw literals (#fff panel.html:37,40; #f4c7b5 :32) removed with F3 |
| WIG: motion | checked | F3: no `prefers-reduced-motion` (searched panel.html: 0 hits); infinite animations :7,19,30,32,33 |
| WIG: live regions | checked | F10: `#notice` has no `aria-live` |
| WIG: performance | checked | F1 (payload), F13 (hidden-tab polling) |
| WIG: navigation and state | checked | F8; view state in URL: selected session only; Info toggle not (minor, left) |

Findings:
| id | unit | need (cited) | problem | verdict | confidence |
|---|---|---|---|---|---|
| F1 | panel.py:108-138, web.py:73-91, 156-162 | page stays live and cheap with hundreds of sessions; liveness probe is cheap | every poll of every tab renders HTML and ships all rows with 40 activity lines and the brief: 197,693 bytes, 0.114 s at 24 sessions (measured); the MCP liveness probe `reachable()` fetches the same full snapshot (web.py:159) on every tool call; two renderers of one row | restructure | high |
| F2 | panel.html:141-147, 65-128 | reading surface stays put (owner: immersion; C4, C8) | `root.innerHTML=` (:144) and `view.replaceChildren()` (:88) rebuild everything each poll. Observed in a real browser (ab, 2026-12-12): focused sidebar button replaced (isConnected false, focus moved to BODY), a collapsed owner group re-opened, chat scroll set to 100 returned to 1114 (bottom) within 0.25 s, twice (mechanism of the snap not identified). Three workarounds already exist for it: `opened` Set (:103), `stick` (:87,122), saved `aside.scrollTop` (:144) | restructure | high |
| F3 | panel.html:7,19,30-33,50,116,129-130 | "what is it doing, how recently did we hear" (owner: Hybrid) | rotating verbs, shimmer, spinning glyph, glowing pill, sliding top bar, all infinite; no `prefers-reduced-motion`; no activity age though lines carry `at` (panel.py:46) | adjust | high |
| F4 | panel.html:104,113-117,150; registry.py:163-170; worker.py:297 | know why it failed and whether stop worked (C3, C5) | failure reason in result.json (`outcome`, `error`, `timed_out`) never reaches the page; finished command with no exit code gets ✔️ (`it.x?'❌':'✔️'`, :104); stop text says "clean" ignoring `uncertain`, and is overwritten by the next poll; `stop_requested` not shown | adjust | medium |
| F5 | panel.py:29-52,46; panel.html:98-112,126 | read the whole answer; see "new activity" | `t` cut to 1,500 chars: session 95d25a90 shows 1,500 of a 7,197-character answer (measured); Copy copies the cut; "New activity" compares counts of a window pinned at 40 lines (:112,:126), so it stops working after 40 lines (code reading) | adjust | high |
| F6 | panel.html:52-57 | worker answers use tables, fences, headings | 8 of 24 stored answers contain a table, 3 a code fence, 2 a heading (counted from result.json); the 6-line subset renders them as raw lines | adjust | medium |
| F7 | panel.py:110-122; panel.html:70,84,154 | completed sessions hidden by default; tell me when done (owner) | sidebar lists every session, owner groups forced open (panel.py:114); completion signal is a title flash that is cleared on return and says ✅ for failures | adjust | high |
| F8 | panel.py:88-97; panel.html:131-133 | session choice is navigation (C8): new tab, copy link, back | `<button data-select>`; `history.replaceState` so Back never returns to the previous session; `aria-selected` on a button is not allowed | adjust | high |
| F9 | panel.html:119-121; server.py:103-122; web.py:93-109 | continue a session; Stop (owner: composer only when resume works) | composer is a fake: text plus Resume permanently `disabled` (:121); Stop is hidden inside it; resume logic lives in `Server._resume`, unreachable from the page; `vendor_ref`, `resumed_by` not sent | extract | medium |
| F10 | panel.html:1,123,84,140 | keyboard and screen-reader basics (WIG) | no `lang`; async status text without `aria-live`; jump button is an arrow with `title` only | adjust | high |
| F11 | quota.py:15-56 | show Codex plan limit | measured 0.002 s per snapshot; one consumer; torn-tail and null cases covered by tests/test_quota.py | keep | high |
| F12 | web.py:66-71,58-60; panel.py:17-24; panel.html:51-57 | untrusted worker text must stay inert; no foreign page may read or stop sessions | Host and Origin check, CSP, `textContent` rendering, hostile-input test (mcp_cases `test_hostile_title_activity_and_brief_are_inert`) | keep | high |
| F13 | panel.html:155, 141 | poll cost; completion noticed while tab is in background | poll runs every 2 s even when hidden (no `document.hidden` check) | adjust | medium |
| F14 | registry `resumed_by` | see that a run continues an earlier one | 1 of 24 sessions resumed here; chain story not yet needed | defer | n/a |

Per finding:
F1: platform: `json` + `http.server` already used. Installed: none. Local: `Registry.list_all` and `status` give all fields. New: none. Contract kept: the owner-group naming (`registry.owner_label`), hostile-text inertness, `root` identity for `reachable`. Change: `/api/sessions` returns compact rows only; `/api/session?id=` returns detail for one session; `/api/ping` replaces the probe; the sidebar and every label are rendered by the client; `panel.button/esc/script_value/EMOJI` retire. Ladder: keep fails (measured cost grows linearly: at 500 sessions about 4 MB and 2.4 s CPU per poll per tab, extrapolated, not run); adjust fails (trimming the payload alone leaves two renderers and the HTML-in-JSON layer; F2 needs data, not markup); adopt/extract n/a (no installed or shared unit does this); add-dependency n/a; rebuild fails (CSS, markdown, helpers, security model, quota are sound). Strongest keep: server-rendered sidebar means the first paint has content with no JS fetch; loses: localhost, one 2 s poll, and the client already renders the whole chat from JSON (panel.html:67). Without F1: cost scales with history and the probe pays it on every tool call.
F2: platform: no DOM diff built in; `replaceChildren` is what is used. Installed: none. Local: `el()` (panel.html:51) is a builder, not an updater. New: morphdom/lit-html/Preact: rejected, the constraint is one file with no build, and a keyed updater for two lists (sidebar rows, activity items) is about 40 lines. Contract kept: look, markdown, copy, deep link `#id`, End key, sticky bottom. Ladder: keep fails (observed focus, scroll, collapse loss; three existing workarounds); adjust fails (each symptom patch adds another workaround, the cause is wholesale replacement); adopt fails (no installed option); extract n/a; add-dependency fails above; rebuild fails (defects share one cause, local fixes close them). Strongest keep: stateless re-render is simplest to reason about and has shipped; loses: it is the cause of four user-visible defects and of the three workarounds. Without F2: the page cannot be read or navigated by keyboard for more than 2 s at a time.
F3: platform: CSS `prefers-reduced-motion`. Contract kept: Claude-Desktop look, the one pulse dot on a running command (:30), fade-in of new items (`.new`, :31). Change: delete VERBS, shimmer, turn, glow, `#top` bar; add last-activity age and current command; silence threshold 120 s. Ladder: keep fails (owner chose Hybrid; WIG: animate only transform/opacity, honour reduced motion); adjust is the rung. Strongest keep: the verbs are the character that made it "immersive"; loses: owner decision and evidence-first reading (a spinner that rotates words during 5 silent minutes says "working" when nothing is recorded). Without F3: silence is indistinguishable from progress.
F4: platform: n/a. Local: result.json holds `outcome` (reason, detail, source), `error`, `timed_out`, `stop`, `activity_capped`; `worker.stop` returns `survivors` and `uncertain` (worker.py:297). Change: the detail route reads result.json for the opened session only; exit code absent renders "exit unknown", not ✔️. Ladder: keep fails (a failed run shows only "Failed in Ns"); adjust. Strongest keep: failed runs are rare (0 of 24 here): loses because the first failure is exactly when the page is needed, and the fields are already stored. Without F4: a failure is a red word with no cause. Confidence medium: no failed result.json exists on this machine to inspect; shapes read from worker.py and classify.py.
F5: Change: the detail route sends the closing answer from result.json `summary.text` (cap 20,000, flagged when cut), a larger activity window (64 KB, last 200 lines, flagged when older lines exist), and each line's offset so "new" is by key, not by count. Ladder: keep fails (measured 1,500 of 7,197); adjust. Strongest keep: the 1,500 cap bounds the payload; loses: F1 makes detail per opened session, so the cap's job is done by laziness. Without F5: the deliverable of every delegate is truncated.
F6: platform: none renders markdown. Installed: none. New: marked/markdown-it: rejected, 40+ KB inlined into one file and output is HTML that needs a sanitizer (the page's safety rests on `textContent`, F12). Change: extend the subset to headings (`#`-`######`), fenced code blocks, and pipe tables, all built with `el()`; no links, no raw HTML. Ladder: keep fails (8 of 24 answers carry tables); adopt/add-dependency fail above. Strongest keep: 6 lines is tiny; loses: tables render as pipe soup in the answers the owner reads most. Confidence medium: rendering of tables was not seen in a browser, counted from stored text.
F7: Change: client-side groups Running, Needs review, History (collapsed by default, text filter inside), reviewed-state in `localStorage`, title and favicon from the counts. Ladder: keep fails (owner's rule); adjust. Strongest keep: one flat list needs no state; loses: owner asked to hide completed by default and 24 sessions already fill the sidebar. Without F7: history buries what is running.
F8: Change: sidebar rows are `<a href="#id">`; selection is driven by `hashchange`; `aria-current="true"` on the open row. Ladder: keep fails (C8: middle click, copy link, Back); adjust. Strongest keep: buttons work; loses: they do not behave like navigation.
F9: Change: remove the fake input; Stop moves to the header; when a session is terminal and resumable the page shows a real composer (textarea plus Resume) backed by `POST /api/resume`; the resume rules live in one function used by both MCP `run(session=ID)` and the page (extract: two consumers, one contract, L7). Ladder: keep fails (a control that is always disabled and a sentence telling the user to ask someone else); adjust alone fails (the page cannot resume without the function moving); rebuild n/a. Strongest keep: the fake composer sells the Claude Desktop feel; loses: owner's own words, "a real composer only when resume works". Starts work from a web page: a policy change, sent to Open Q1; stage blocked on it.
F10: Change: `<html lang="en">`, `aria-live="polite"` on the notice, `aria-label="Jump to latest"` on the jump button. Ladder: keep fails (WIG); adjust.
F11: keep. Strongest case for change: it runs on every poll; loses on measurement (2 ms). Mention: if F1 makes polls rarer for hidden tabs this only improves.
F12: keep. Strongest case for change: JSON API makes `script_value` and `esc` dead code; they are deleted by F1 (the rule they served, that no worker text reaches `innerHTML`, stays and is asserted in stage 2). Without the keep: a malicious worker line becomes script in the page.
F13: Change: when `document.hidden`, poll the list every 10 s and skip detail; poll at once on becoming visible. Ladder: keep fails (idle tabs poll full snapshots forever); adjust. Strongest keep: 2 s everywhere is simplest; loses: with F1 it is cheap but a forgotten tab still costs one request per 2 s for hours. Medium: browsers already throttle background timers (cadence in a hidden tab was not measured).
F14: defer. Evidence that would settle it: how often one session is resumed twice (`Server._resume` overwrites `resumed_by`, server.py:121, so a second resume of the same session loses the first link) and whether Denis reads chains; holder: Denis. Cheapest later step: expose `resumed_by` and invert it in the client (no new field; the Codex idea of a stored predecessor is not needed until branching shows up).

Laws: L1 holds (each finding has a cited need; F6, F13 medium). L2: holds (platform first; F2 and F6 show the library rejected with reason). L3: holds (contract kept lines under each change). L4 breach present: `show()` (panel.html:65-128) does sidebar update, title, quota, header, info, chat, composer, scroll in 64 lines; repaired by F2. L5 breach present: F8 (navigation as buttons) and F2 (focus lost). L6 breach present: F4 (failed has no cause path), F9 (resume offered but never works). L7: holds; one breach present: the state→emoji map is copied twice (F1 removes it).
In a year: F1+F2 change the page's data contract: the client is the only renderer, so every new field is JSON plus one client function; that is cheaper than today's two renderers. History lives behind a collapsed group and a detail fetch, so months of sessions cost no more per poll. F9 adds the first capability that starts work from the page: its guard is the existing Host/Origin check.
Review: self (a fork may not start subagents). Restructure F1, F2 and the extract/remove part of F9:
  1. What users rely on that is lost? Deep link `#id` (kept, F8), End key and sticky scroll (kept), Info view (kept as a detail dump), quota meter (kept), Copy (kept, now copies the full answer), `opened` cards state (kept by keys). Lost on purpose: the first paint having content before JS runs (the page needs one fetch; localhost).
  2. A platform/installed/local option missed? A templating engine in `panel.py` for the sidebar is the same duplication; `<template>` elements could hold row markup (platform) but still need keyed updates; considered and folded into F2's design as an implementation choice.
  3. New dependency: none.
  4. Smaller verdict: adjust (trim payload, keep HTML) closes F1 cost but not F2 (the DOM is replaced because the server sends markup); adopt n/a. So restructure.
  5. Remove consumers a text search misses: `panel.snapshot`, `panel.page`, `reachable` read `/api/sessions`; tests: mcp_cases (`panel.snapshot` at :140,:155,:170, `test_live_page_js_syntax` :313-325 asserting the literal `setInterval(poll,2000)`), network_cases (handler tests reading `["html"]`). Searched `panel\.|api/sessions` in src and tests.
  6. First stage reversible: stage 1 changes nothing; stage 2 is one commit and `git revert` restores it.
  Result: accept.
Delegated: none (the earlier Codex UX critique was read as leads; each lead was re-checked against the code or run: verified F2 symptoms, F4, F5, F7, F8; not verified as claimed: "quota meter polls expensively" refuted (0.002 s); "persist explicit predecessor" not adopted (F14)).
Not checked: behaviour of the page in Safari/Firefox (only the `ab` Chrome lane); real failed-run result.json shape (none exists here); whether the favicon data URI is allowed under the CSP `default-src 'none'` (not exercised); mobile layout; the cause of the immediate scroll snap-back seen in F2 (could be the visibilitychange handler :154 or another listener, unverified); `docs/dev/integrations.md` (outside area) still says "explicit harness, model and effort" and "capability-protected" for a page that has no token: stale since 0.59/0.63.
Open:
- Q1. May the page start work (`POST /api/resume`, new capability: until now it can only stop)? Recommended: yes, behind the same Host/Origin check as Stop, no token (the owner removed tokens in 0.59.0). Needs `server.py` and `worker.py` in scope (resume function moves out of `Server`). Stage 6 is blocked on this.
- Q2. After a successful resume from the page, switch to the new session? Recommended: yes.
- Q3. Keep a text filter inside History? Recommended: yes, a single input shown when History is open.
- Q4. "Needs review" lifetime: done and stopped leave after 1 hour (owner: "about an hour"); failed, interrupted, unknown stay until opened. Confirm 1 hour exactly. Recommended: yes.
- Q5. Do hypotheses H1 (resume chains) and H2 (sound) matter now? Recommended: no; revisit with evidence.
Demands: none.
Pressure: none.

## Design

```
technical-design 1
repo: iorlas-delegate; area: src/delegate/panel.html, panel.py, web.py, quota.py (stage 6: outside area, see Open Q1); read at: 01db4b3 (clean tree); area checksum b1598f54d13b
profiles: web-ui (partly), core only for the server half
assumptions: result.json of a failed run holds `outcome` {reason, detail, source} and/or `error` as worker.py:170-195 writes it, none seen live (Open: verify in stage 4 against a forced failure); browsers: Chrome verified by the `ab` lane only
stages:
  - n: 1
    goal: pin current behaviour
    findings: n/a
    touches: n/a
    design: n/a
    contract: n/a
    keeps: n/a
    retires: n/a
    custom code that remains: n/a
    acceptance:
      keep: deep link `#<id>` selects that session on load.
      keep: hostile title, brief and activity text appear as text, never as elements (mcp_cases `test_hostile_title_activity_and_brief_are_inert`).
      keep: Stop on a running session asks the server to stop it; POST /api/stop with a foreign Origin is refused (network_cases :119 and the handler tests).
      keep: a foreign Host header is refused on every route.
      keep: the End key and the jump button scroll the chat to the bottom; a chat already at the bottom stays at the bottom when new lines arrive.
      keep: command cards open and stay open across updates; Info toggles a field list; Copy copies a message.
      keep: the Codex limit meter shows windows with percent used and "resets in"; absent when Codex reported nothing.
      keep: the page server idles out after 3600 s with no active worker (web.py:226-233) and one server serves every session.
      keep: `reachable()` still rejects a stranger server on the port (its `root` differs).
  - n: 2
    goal: the page reads small JSON and updates in place; nothing the user touches is replaced
    findings: F1, F2, F8, F10, F13 (and the F9 parts that live in the page: fake composer removed, Stop in the header)
    touches: web.py (Handler.do_GET, `reachable`), panel.py (snapshot, page, FIELDS, tail; retires button, esc, script_value, EMOJI), panel.html (CSS kept; JS: poll, show split into sidebar, header, chat, footer; click handler), tests mcp_cases (:140, :155, :170, `test_hostile...`, `test_live_page_js_syntax` :313-325), network_cases (handler tests)
    design:
      - routes: GET `/` returns the static page with no embedded data; GET `/api/sessions` returns the compact list; GET `/api/session?id=<session_id>` returns the detail of one session; GET `/api/ping` returns the data directory; POST `/api/stop` unchanged. `reachable()` calls `/api/ping`.
      - the client is the only renderer. State names, emoji, the "live" set, and the session label come from one table in the page.
      - rows and activity items are updated by key, never recreated while their key exists; nothing under focus, selection or an open `<details>` is replaced.
      - the fake composer is removed; the Stop button sits in the header bar while the session is launching or running.
      - sidebar rows are links (`<a href="#<session_id>">`); selection follows `hashchange`; the open row has `aria-current="true"` (this replaces `aria-selected`).
      - `<html lang="en">`; `#notice` and the stop/resume messages are inside an `aria-live="polite"` region; the jump button has `aria-label="Jump to latest"`.
      - polling: visible tab every 2 s (list, plus detail of the open session); hidden tab every 10 s (list only); an immediate poll when the tab becomes visible.
    contract:
      - GET /api/ping: 200 `{"root": "<data directory>"}`.
      - GET /api/sessions: 200 `{"at": <server epoch seconds>, "quota": {...as today...}, "rows": [ {session_id, parent_id, title, owner, owner_label, host, state, harness, model, actual_model, requested, effort, created_at, started_at, ended_at, stop_requested} ]}`; `owner_label` is `registry.owner_label(row)` so the naming rule has one home; rows are not sorted (the client sorts).
      - GET /api/session?id=: 200 the same fields plus `brief` (first 2000 characters), `activity` (list), `transcript` {path, unavailable}, `session_dir`, `activity_path`; unknown id: 404 `{"error": "unknown session"}`; missing or malformed id (not a 32-character lowercase hex string): 400 `{"error": "invalid session id"}`. Detail is requested only for the open session.
      - the page keeps `selected` in `location.hash`; hash naming no known session: main pane shows "Session not found. It may have been removed." and nothing is selected; no hash: the first running session, else the empty state "Nothing running. Pick a session on the left." (no terminal session is auto-opened, so nothing is silently marked reviewed in stage 5).
      - failure of a poll: the notice reads "🔌 Disconnected: the delegate server ended." and polling continues every 2 s; on the next success the notice returns to its normal text.
      - while waiting for the first response: sidebar reads "Loading…"; main pane empty. A second click on a row or on Stop while a request is in flight does nothing new (Stop is disabled until its reply).
      - Stop: reply shown in the notice area for 8 s, then replaced by the normal notice text, and not overwritten by polls in between; text rules in stage 4.
      - stale data: every list or detail response replaces the previous one only if it is newer by `at`.
      - detours: leaving and returning to the tab keeps the open session, scroll position and open cards (they live in the DOM, which is no longer rebuilt).
      - text selected in the chat survives polls.
    keeps: sticky bottom, End, jump button (panel.html:123-127,153), deep link (:133), quota meter (:73-81), markdown and Copy (:51-57,109), hostile-input inertness (F12), Host/Origin/CSP (web.py:58-71)
    retires: panel.button, panel.esc, panel.script_value, panel.EMOJI, panel.TEMPLATE substitution (`<!--SNAPSHOT-->`), the `html` key of /api/sessions, the `opened`, `seen`, `flash`, `verb`, `wasLive` workaround state that the keyed render makes unnecessary (those that stage 3 and 5 re-add do so on their own terms)
    custom code that remains: the keyed updater (about 40 lines) and the markdown builder; no library, because the page is one file with no build step
    acceptance:
      change: the 2 s poll transfers kilobytes, not the whole history: with 24 sessions the list response is under 20 KB (today 197,693 bytes).
      change: a focused sidebar link keeps focus across 5 polls (today focus moves to BODY).
      change: a collapsed History or owner group stays collapsed across polls (today it re-opens).
      change: a chat scrolled up stays at its position across polls (today it returns to the bottom).
      change: text selected in the chat is still selected after a poll.
      change: the response of `GET /api/ping` is the only call `reachable()` makes (no snapshot rendering on MCP calls).
      change: middle click on a session opens it in a new tab at its `#id`; Back after selecting two sessions returns to the first.
      change: a hidden tab makes at most one request per 10 s.
      change: the hostile input test passes against the JSON API and a page-level check shows no element created from worker text.
      self-check: invalid input (bad hash, bad id) answered; in-between (first load, Stop in flight) answered; after success (selection, stop) answered; repeats (double click, double Stop) answered; detours (tab switch) answered; failures (poll failure) answered; freshness (`at` ordering) stated.
  - n: 3
    goal: evidence instead of theatre: the user sees what the worker is doing and how long it has been quiet
    findings: F3
    touches: panel.html (CSS animations, spinner block, tick), tests asserting the page script text
    design:
      - delete the rotating verbs, shimmer, spinning glyph, glowing pill and the sliding top bar; keep the single pulsing dot on a running command card and the new-item fade (opacity only, 150 ms); under `prefers-reduced-motion: reduce` the pulse and the fade are off.
      - a status strip under the header while launching or running: a live dot, "Working", elapsed time since `started_at`, "last activity 12 s ago" computed from the newest activity line's `at` and the server `at` skew, and (when a command is running) "running: <first line of the command>".
      - silence: when the newest activity is older than 120 s, the strip reads "No activity for 2 min" (minutes rounded down, "No activity for 5 min", ...) in the warning colour; it does not say the worker is stuck.
      - launching: "Starting worker · 8 s"; past 60 s: "Still starting after 1 min".
    contract:
      - the strip text updates every second from the client clock; it is the only thing that updates every second.
      - no new activity line yet (a worker that started and has written nothing): "No activity recorded yet" with the elapsed time; the 120 s rule counts from `started_at`.
      - the strip disappears when the state is terminal.
      - an activity line without `at` is ignored for the age.
    keeps: the pulsing dot on a running command (panel.html:30), the fade-in of new items (:31), the elapsed and "Done in" footer
    retires: VERBS, `.spin` and its keyframes, `#top`, `.pill.run` glow, hard-coded #fff and #f4c7b5
    custom code that remains: the age computation (a few lines)
    acceptance:
      change: no element animates infinitely except the pulse dot of a running command; with reduced motion nothing animates.
      change: a running session with newest activity 3 min old shows "No activity for 3 min" and the running command; today it shows rotating words.
      change: a running session with newest activity 5 s old shows "last activity 5 s ago".
      keep: elapsed seconds appear and tick while running.
      self-check: no state or flow changed beyond display; failure and invalid input unchanged.
  - n: 4
    goal: the page tells why a run failed, whether a stop worked, and shows the whole answer
    findings: F4, F5, F6
    touches: panel.py (detail builder: reads result.json for the opened session; tail window), panel.html (footer, result block, markdown builder, stop message), tests
    design:
      - detail adds: `answer` (result.json `summary.text`, first 20,000 characters), `answer_cut` (true when longer), `outcome` ({reason, detail, source} or null), `error` (string or null), `timed_out`, `capped` (`activity_capped`), `stop_requested`, `stop_report` ({survivors, uncertain} or null), `activity_older` (true when lines exist before the returned window).
      - activity window: the last 200 complete lines read from at most 64 KB; every activity item carries its line offset as `key`; the client keys items by `key`, so "new" means "key not rendered yet" and no longer counts lines.
      - footer by state: running/launching none; done "✅ Done in <m>m <s>s"; failed "❌ Failed after <m>m <s>s" followed by "<reason>: <detail>" (or `error`); stopped "⏹️ Stopped after <...>"; interrupted "⚠️ The worker disappeared without a result (for example after a reboot)."; unknown "❓ Completion is unknown. Inspect before resuming."
      - result block: for state done, the full `answer` is the highlighted block with Copy copying the full `answer`; when `answer_cut`: a line "Showing the first 20,000 characters. Full record: <transcript path>"; when `activity_older`: "Earlier activity is not shown." above the list.
      - stop: after Stop, the message reads "Stop sent. Waiting for the worker to end." while `stop_requested` is true and the state is not terminal; once terminal: no survivors and `uncertain` false: "Stopped. No processes left."; survivors: "Stopped, but N processes survived: <pids>."; `uncertain` true: "Stop sent, but the processes could not be verified."
      - a finished command without an exit code renders "exit unknown" (no tick); exit code 0 a tick; nonzero a cross with the code.
      - markdown builder gains headings (`#` to `######`, all rendered as the bold block text, one size step per level), fenced code blocks (monospace pre, language ignored), and pipe tables (header row, separator row, body rows); no links, no raw HTML; an unclosed fence renders as code to the end.
    contract:
      - invalid input: a table without a separator row renders as plain paragraphs; a fence without close as above.
      - waiting: while the detail request is in flight the previous detail stays.
      - failure of the detail read (result.json unreadable): answer empty, footer shows the state only, no crash; a `persistence_errors` list is not shown.
      - freshness: detail of the open session is re-read every poll (2 s) while the session is not terminal; once terminal it is fetched once and again only when `ended_at` changes.
    keeps: highlight of the final message, Copy, command cards, `+Ns` offsets
    retires: the 1,500-character slice (panel.py:46), the count-based "New activity" (panel.html:98,112,126), the `it.x?'❌':'✔️'` default
    custom code that remains: the markdown subset (hand-written; no library: a library would need a sanitizer)
    acceptance:
      change: session 95d25a90's answer is shown in full (7,197 characters) and Copy yields all of it (today 1,500).
      change: a failed run shows its reason and detail on the page (today only "Failed in Ns").
      change: a stop with `uncertain` true never says "clean".
      change: the "New activity" button appears when lines arrive while scrolled up, also after more than 40 lines.
      change: a table, a fenced block and a heading in an answer render as a table, a code block and a heading.
      keep: a finished command with exit code 0 shows a tick.
      self-check: invalid input, in-between, failure and freshness answered above; repeats: Stop clicked twice sends one request (disabled until reply).
  - n: 5
    goal: running work and unreviewed results are in front, history is out of the way
    findings: F7 (and F14's cheap link is NOT built)
    touches: panel.html (sidebar renderer, title, favicon, localStorage)
    design:
      - sidebar groups in this order: Running (launching and running), Needs review, History. Running and Needs review are flat lists, newest first, each row shows title, state emoji, `harness/model`, and the owner label; History is collapsed by default, grouped by owner label (each owner a `<details>`, collapsed unless it holds the open session), with a text filter (case-insensitive substring of title, owner label or session id) shown while History is open.
      - Needs review = state terminal AND unreviewed. A session is unreviewed when `ended_at` ≥ `since` and `reviewed[session_id]` differs from `ended_at`. done and stopped sessions leave Needs review 1 hour after `ended_at`; failed, interrupted and unknown stay until opened.
      - reviewed means the user opened the session (click, hashchange or deep link on load) while the tab is visible. Opening a running session marks it reviewed when it ends only if it is still open and the tab is visible. Default selection never marks reviewed.
      - localStorage key `delegate.review`, value JSON `{"since": <epoch seconds>, "reviewed": {"<session_id>": <ended_at>}}`. On first load (key absent) `since` = now minus 3600. Entries for sessions that no longer exist are dropped on write.
      - tab title: `(2 running · 1 to review) Delegate`, omitting a zero part, `Delegate` when both are zero; favicon 🟢 while anything runs, ✻ otherwise. The `flash` prefix is removed.
    contract:
      - invalid input: unreadable or malformed localStorage value: treated as absent (first-load rule); localStorage unavailable (private mode, quota): every terminal session ended within the last hour counts as unreviewed, nothing is persisted, no error is shown.
      - waiting/after success: opening a Needs review row removes it from that group on the next render and puts it in History.
      - repeats and races: two tabs share localStorage; a `storage` event re-renders the groups; a session reviewed in one tab is reviewed in the other.
      - detours: the filter text and the History open state are kept in memory for the page load only; the open session is kept in the hash.
      - the origin includes the port: when the page server falls back to another port, the review state starts fresh (accepted; the first-load rule bounds the noise to one hour).
    keeps: deep link, owner label naming (`owner_label`), sort newest first
    retires: the always-open owner `<details>` markup, `flash`, `wasLive`
    custom code that remains: grouping, filter and the small review store, about 60 lines
    acceptance:
      change: with 24 old sessions loaded for the first time, the sidebar shows Running empty, Needs review empty (all ended over an hour ago) and a collapsed "History (24)".
      change: a session that finishes while the tab is hidden appears under Needs review, the title reads "(1 to review) Delegate", and it stays after returning until opened.
      change: a failed session older than an hour that was never opened by this browser appears under Needs review only if it ended after `since`.
      change: opening a failed session removes it from Needs review; reloading the page does not bring it back.
      keep: the filter finds a session by title, owner or id inside History.
      self-check: invalid input, repeats (two tabs), detours, failure of storage answered above.
  - n: 6
    goal: a session that can be resumed has a working composer
    findings: F9 (extract part)
    touches: outside area: src/delegate/server.py (Server._resume), src/delegate/worker.py (new shared resume function); in area: web.py (POST /api/resume), panel.py (can_resume, resumed_by in detail), panel.html (composer)
    blocked on: Open Q1 (the page may start work; server.py and worker.py in scope)
order: 1 first (pins behaviour). 2 before everything: it changes the data contract the others render. 3, 4 and 5 are independent of each other after 2 but all edit panel.html; do them one after another in that order (3 is the smallest and unblocks reading the other two). 6 after 4 (the composer needs the detail fields) and only after Q1.
dependencies to add: none
left untouched: the resume-chain story and any stored predecessor field (F14, Open Q5); completion sound; return banner (the Needs review group and the title count already carry the signal); Info view redesign; mobile layout; `docs/dev/integrations.md` (outside area, stale)
added in design: thresholds and literals no finding fixed: 120 s silence and 60 s launching (stage 3); 200 lines / 64 KB window, 20,000-character answer cap (stage 4); 10 s hidden-tab poll (stage 2); localStorage key `delegate.review` and `since` = first load minus 3600 s (stage 5); 8 s display time of the stop message (stage 2); Cmd/Ctrl+Enter to submit the composer and Enter inserts a newline (stage 6, once unblocked); History filter (Open Q3); POST /api/resume body cap 40,000 bytes (stage 6)
decisions left to the implementer: none
```
