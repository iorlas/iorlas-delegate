# Changelog

## 0.191.1 - 2026-12-30

- test: port preference test uses its own config folder
- fix: workers no longer inherit the plugin's PYTHONPATH

## 0.191.0 - 2026-12-29

- One view of Delegate sessions across several machines

## 0.190.0 - 2026-12-26

- Tests four times faster; command guard waits 60s before blocking

## 0.189.0 - 2026-12-23

- Delegate pane: one list, session reader with tooltips, balanced layout

## 0.188.0 - 2026-12-23

- Pane: layout 4 on live data — verdict, limit rings, aligned rows, hover detail

## 0.187.0 - 2026-12-23

- Lab R5: aligned layout 4 with fixed columns, one token bar per row, previews that fit a narrow pane

## 0.186.0 - 2026-12-22

- Lab round 4: shared light/dark theme layer, distinct status pills, limit cards, layouts 1/3/4

## 0.185.0 - 2026-12-22

- Lab round 3: readable tooltips, per-cell heat hits, solid hover panel, refined token mix, banners, rows, limit cards, whole-pane assemblies; drop rejected samples

## 0.184.0 - 2026-12-22

- Do not track the generated plugin tsconfig
- Lab round 2: tooltip overlays, token mix, muted vs neon, motion, combined rows; drop dead SVG title tooltips

## 0.183.0 - 2026-12-22

- Lab: SVG variant gallery (gauges, bars, sparklines, motion, timelines, badges, banners, mixes)

## 0.182.0 - 2026-12-22

- Feed: resumed rounds no longer flagged as retries, verdict reasons deduped, first tab counts working only

## 0.181.0 - 2026-12-22

- Delegate lab pane: static samples of every UI candidate (/delegate-lab)

## 0.180.0 - 2026-12-22

- Pane: no ASCII decoration, short ages, wrapper-free commands, no repeated summary

## 0.179.0 - 2026-12-22

- Pane v3: tab chips, aligned rows, stale attention ages out at 72h, wrapper-free commands, less noise

## 0.178.0 - 2026-12-20

- Per-launch context cap for Claude workers: models.json context, env after scrub, unset inherits

## 0.177.0 - 2026-12-20

- Pane: current-session context and cost from the mod API; persisted command counts feed failure ratios

## 0.176.0 - 2026-12-20

- release.py: marketplace bump on a detached origin/main worktree, verified on origin

## 0.175.0 - 2026-12-20

- Delegate pane v2: tabs, session tree, compact pills, token bars, live tail

## 0.174.0 - 2026-12-20

- Delegate pane slice 4 (Fable review): activity strip, spend metrics and waste flags, tabs removed

## 0.173.0 - 2026-12-20

- Delegate pane slice 3 (Fable review): licences line, Claude limits from the mod API, start-failure streaks

## 0.172.0 - 2026-12-20

- Delegate pane slice 2 (Fable review): verdict line, flat urgency list, script-side alerts

## 0.171.0 - 2026-12-20

- Delegate pane slice 1 (Fable review): new tokens, failures persist, agreeing counts, red stale limit

## 0.170.0 - 2026-12-19

- Delegate pane 4b: thinking wording, no bare dash segments on running rows

## 0.169.0 - 2026-12-19

- Delegate pane 4: limits in the feed, pace-coloured limit ring from existing Codex quota

## 0.168.0 - 2026-12-19

- Delegate pane 3d: readable running line, colour only on the activity segment

## 0.167.0 - 2026-12-19

- Delegate pane slice 3c: current session open by default, quiet line, stale atom shapes dropped

## 0.166.0 - 2026-12-19

- Delegate pane slice 3b: sans text, calmer needs-you, readable labels, relative timeline

## 0.165.0 - 2026-12-19

- Delegate pane slice 3: widget strip, rich ledger rows, timeline tab, current_since

## 0.164.0 - 2026-12-19

- Delegate pane slice 2b: live timers, waiting-on, stuck, Claude Code group names

## 0.163.0 - 2026-12-19

- Delegate pane slice 2: grouped sessions, humanized numbers and times, inline details

## 0.162.0 - 2026-12-19

- Delegate pane slice 1: feed snapshot command and Claude desktop mod table

## 0.161.0 - 2026-12-19

- Three MCP tools: run absorbs resume, sessions becomes list (tools/list 1356 -> 1062 chars)

## 0.160.0 - 2026-12-18

- Sign-in hints for Grok and GLM name the OpenCode login, not the vendor CLI

## 0.159.0 - 2026-12-18

- Login failures tell the caller how to sign in, per harness

## 0.158.0 - 2026-12-17

- Tests: isolate DELEGATE_DATA_DIR, CLAUDE_CONFIG_DIR and DELEGATE_POLICY_BLOCKS per test

## 0.157.0 - 2026-12-17

- Training consent: per-lane and per-harness training facts, per-project allow_training, refusal before launch

## 0.156.0 - 2026-12-17

- Console Watch: phone outcome footer shows six links so it fits 360px

## 0.155.0 - 2026-12-17

- Console Spend: rounded share in the phone row, visible sliver for tiny positive days

## 0.154.0 - 2026-12-17

- Console: live session follows the tail quietly; one contextual follow bar when displaced

## 0.153.0 - 2026-12-17

- Console: phone app bar grows with its content so Settings no longer overlaps the session header

## 0.152.0 - 2026-12-16

- Tests: fail fast with evidence in the queued-run and idle stdio flows

## 0.151.0 - 2026-12-16

- Lanes stage 4: login folder per subscription lane; pin any-agent 0.40.1

## 0.150.0 - 2026-12-16

- Lanes stage 5: lane spend in the console, lane and route on the session header, quota popover

## 0.149.0 - 2026-12-16

- Rename license to lane and license set to route (lanes.json, routes.py)

## 0.148.0 - 2026-12-16

- Project policy: projects.json with per-role tiers and separate escalation lists

## 0.147.0 - 2026-12-16

- Lanes stage 3: ordered license steps with spend and exhaustion stop conditions; pin any-agent 0.40.0
- Lanes stage 2: spend ledger, locked admission with reserves, per-session cap

## 0.146.0 - 2026-12-16

- Live smoke: real Claude and Codex scouts through the worktree's stdio server must pass before a release

## 0.145.1 - 2026-12-16

- Readiness uses the launch's own env scrub: ambient routing variables no longer fail every Claude launch

## 0.145.0 - 2026-12-16

- Lanes stage 1: licenses.json, project rules, pinned license sets with env-var keys; pin any-agent 0.39.0

## 0.144.0 - 2026-12-16

- Split the Session record into identity, launch, liveness, result and usage parts; field-count ratchet

## 0.143.0 - 2026-12-16

- Status line: activity emoji per verb; pin shelf any-agent 0.38.3

## 0.142.0 - 2026-12-15

- Status line: Headline design (role emoji, verb clause, gate and tokens, first-line answer tail)
- Live page startup: report child exit and stderr, tolerate missing state on cleanup, fall back without spending the startup budget
- Tasks: worker failures complete with isError; get and cancel require the tasks capability

## 0.141.0 - 2026-12-15

- Plugin launch args constant across versions ($CLAUDE_PLUGIN_ROOT read by the shell); delegate-7amd

## 0.140.0 - 2026-12-15

- Status text: any-printable strip_ansi/one_line replace the hand-rolled cleaner; pin any-agent 0.38.1

## 0.139.0 - 2026-12-15

- Remove newline probe; record that no break character survives in /tasks

## 0.138.0 - 2026-12-15

- probe: strict zip
- TEMPORARY newline probe for the /tasks status line

## 0.137.0 - 2026-12-15

- Status line: one visible separator, shorter parts (Claude Code folds newlines in /tasks)

## 0.136.0 - 2026-12-15

- Rich task status: glyph, last command, brief line, redacted output tail

## 0.135.0 - 2026-12-15

- Server: concurrent stdio dispatch keeps tasks/get answerable; exit at once on signals
- Console: attention replaces need-you; legacy sessions without a delivered flag count as delivered
- Console: attention replaces need-you (wip)

## 0.134.0 - 2026-12-15

- Terminal reads durably acknowledge results; outstanding results survive restarts
- Tests wait on events through any-clock; no sleeps, one hang cap

## 0.133.0 - 2026-12-15

- Gate: every test runs once under pytest; drop the second unittest pass
- Tasks: title-first live statusMessage; cancellation keeps prose out; unknown task id is -32602
- Tests: wait_for polls up to 60 s; it is a hang cap, not a speed check
- Console: Codex pace bar and per-window popover with today's spend by model

## 0.132.0 - 2026-12-15

- Console: need-you means a human decision (stuck, quiet, failed without an answer, died unexpectedly)

## 0.131.0 - 2026-12-15

- Adopt any-agent 0.38.0: Codex quota stops after the newest rollouts
- Test: queued run keeps its timeout; wait beyond it without the 0.5 s race
- Poll cost: bounded overview, lock-free finished reads, snapshot stamped after scan

## 0.130.0 - 2026-12-15

- Console overview: host detection reads no title files, launcher titles cached 30 s
- release.py: scope the marketplace commit by its path under the repo

## 0.129.0 - 2026-12-15

- Tests: 300 s hang cap on isolated suites, they are not speed checks
- CLI: one VERBS table projects every MCP tool into verb-cli flags (delegate-yc9b)
- Registry: a corrupt row is skipped and reported, not fatal (delegate-6cwv)
- Tests: 30 s limits for subprocess help/route checks under load
- Test: clear every Claude host marker, not only the session id
- Composition roots: adapters and hosts own every vendor fact

