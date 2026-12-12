# Blueprint run survey

Phase 2, 2026-12-12. Answers reflect observed evidence, including incomplete remediation.

## experience

Did the run meet the owner's expectations of blueprint?

| id | question | answer | evidence |
|---|---|---|---|
| E1 | The report says, per stack, which tools the repo will use for each role (formatter, linter, types, tests, coverage) and what gets installed | yes | Concern reports name the adopted tools; .config/mise.toml, uv.lock and console/package.json pin their installations. |
| E2 | Every finding sits under its concern (gate, backlog, stack, ...), one table per concern, not one mixed list | yes | Final audit writes one concern table per report under .config/blueprint/reports/. |
| E3 | Each failing row names its remediation and who applies it (auto, agent, owner) | yes | Engine rows include evidence, remediation and fixed-by fields; blocked rows retained. |
| E4 | The chat carried only the summary table, at most three owner decisions and any mistakes (SKILL.md section 4); no prose recap of the report | no | User required files, timing and issue details; progress also reported the harness denial and audit risk. |
| E5 | Nothing was asked of the owner that the agent could have found itself | yes | Owner decisions were supplied; no repeated approval questions were asked. |
| E6 | The audit changed nothing outside docs/blueprint/ before the owner's yes | n/a | This phase began with explicit owner approval; initial status was only untracked docs/blueprint/. |
| E7 | The report and the chat kept the layers apart: generic, stack-specific, framework-specific, agent harness | yes | Final engine table separates generic, stack, framework and agent layers. |
| E8 | A stack or role with no standard was said plainly as 'no standard for this stack yet', not as a repo failure | yes | Vite roles, plugin lifecycle and custom MCP/JSON contracts are shelf gaps, tracked separately. |
| E9 | The run felt managed: the owner saw the summary and their decisions only, no narration of the process | partly | Remediation and follow-ups completed where possible; owner received progress and constraint reports. |

## completeness

Did blueprint cover what this repo needs?

| id | question | answer | evidence |
|---|---|---|---|
| C1 | The engine detected every stack the repo uses (name any it missed in the evidence) | yes | Python-uv at root, Node/Vite in console/, shell launcher detected. |
| C2 | Every stack had a profile, and every role in it had a tool (name roles left untested) | partly | Six Vite roles remain blueprint gaps: version, assets, embedded lint, tests, architecture, hooks. |
| C3 | The concerns checked cover what matters here; name the concerns this repo needs that blueprint lacks | partly | shelf-an4o and shelf-vv01 cover plugin lifecycle and custom stdlib MCP/JSON contracts. |
| C4 | Every framework in use (game engine, web framework) was detected and judged from its own profile, or named as a blueprint gap | yes | Vite judged; custom MCP implementation identified as a framework-neutral standard gap. |
| C5 | Each 'not checked' row says why, and the reason is outside the repo's control | yes | All six final not-checked rows are Vite blueprint gaps; no other final locked rows. |

## correctness

Were the verdicts and remediations right?

| id | question | answer | evidence |
|---|---|---|---|
| R1 | Every verdict matches what you see in the repo (name rows you disagree with) | partly | Import-linter 2.15 is exact but rejected; structurally green types still has one real error and Biome has warnings. |
| R2 | Every remediation is safe and complete as written (name ones that were wrong or partial) | no | Audit snapshot commits and hook/shared-config mutation recipes conflict with coordinator restrictions. |
| R3 | Remediated rows turned passing on re-check (name any that did not) | partly | Node, shell and many Python rows turned green; remaining failures and owner rows are recorded without waivers. |

## cost

What did the run cost, and what should be a script?

| id | question | answer | evidence |
|---|---|---|---|
| K1 | The engine ran in under a minute (give the wall time) | yes | Final full audit wall time 20.35 seconds; just check fails after 0.89 seconds. |
| K2 | The agent did no repeated manual inspection a script could do (name it if it did) | partly | Engine snapshot safety, mise pin normalization and identical shelf-tag contents required source inspection. |
| K3 | Bulk work went to a cheaper model where the harness allowed it (name the harness and model in the evidence) | n/a | Concern workers used the inherited model; this harness allowed no unrequested model override. |
