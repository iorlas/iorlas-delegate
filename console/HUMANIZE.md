# Console language audit

Every console-owned rendering surface is covered below. Worker prose, commands, paths, and recorded output are evidence:
their exact text remains available, with sentence labels around it. Technical session fields stay in the Info details panel.

| Surface | Today | Humane form | Rule |
| --- | --- | --- | --- |
| App navigation | Running count, theme, density, version | Named controls, separated counts, version fallback sentence | Preserve navigation names and preferences |
| Overview heading | bare active count | N workers in M conversations; updated just now | Unidentified launchers excluded from conversation count |
| Collection empty/loading | Nothing running., Loading… | No active workers; Loading your sessions… | Sentence states |
| Route errors | Invalid/unknown session, unavailable | Clear heading and recovery sentence | Keep recovery link |
| Poll notice | stale, raw seconds | Connection lost; last response a readable duration ago; retry sentence | Quiet status region |
| Session titles, links, lanes, ledger | title or full ID, sometimes empty | Title or Untitled session | Worker IDs in Info; launcher short IDs distinguish conversations |
| Conversation groups | launcher ID, explicit name, host | Name, host mark, unique short ID, live and exception counts | Full launcher identity; no inferred ancestry |
| Session states and timeline spans | running, done, done with problems, launching | Working, Finished, Finished with notes, Starting | Shared state word and icon |
| Models, attempts, speed, Spend, ledger | harness / machine model, asked alias | Display model · harness; asked Alias | Raw names in title |
| Roles and effort | scout/build/think, low/medium/high | Research/Build/Review; named effort | Original values in title |
| Elapsed, command duration, offsets, axes | 35m 54s, 0s, raw footer seconds | 36 min, 1h 12m, just started, under a second | Shared rounding; exact seconds in title/details |
| Activity and quota observation age | 1m 0s ago | 1 min ago, yesterday time, weekday, month/day | Locale time, exact timestamp title |
| Quota reset | d/h/m compact formatter | Readable duration until reset | Exact reset title |
| Quota amounts | rounded used/remaining, progress | Whole percent or <1%; named meter | Exact reading title and accessible value |
| Issues | quiet/denied/expensive and backend jargon | One sentence explaining the observation | Raw evidence in expanded detail/title |
| Failure evidence | command output, cut | Recorded output and explanatory truncation sentence | Never rewrite evidence |
| Tokens everywhere | mixed compact/full/raw, in/out | Compact with exact title; input/output labels | Unknown differs from zero; retain lower bounds |
| Percentages | 60.0%, 0% for tiny shares | 60%, <1% | Exact ratio title |
| Speed tiles, chart, table | 48.2 tokens/s, bare number | 48 tokens/s | Exact speed title |
| Spend daily calendar | ISO date | Localized month/day | Preserve server calendar key in title and chart label |
| Spend summaries and chart | raw totals, memberships, cached share | Compact tokens, grouped counts, readable shares | Retain incomplete/unknown and membership explanations |
| Coverage bars | 0.1 minutes and .toFixed percentages | Readable durations and whole shares | Exact minute values in chart label/title |
| History | bare count, no matching sessions | No history in the last 30 days.; no search matches | Distinguish empty history and filter |
| Sandbox | Effective mode in Info; per-attempt receipts in Raw fields | Sandbox; Unknown when absent | Preserve recorded technical mode |
| Info and attempts | raw field names and values | Human field labels; precise technical values in details | Copy worker and launcher IDs |
| Brief, messages, result | fallback fragments, raw worker prose | Sentence fallbacks and full copied evidence | No information loss |
| Copy, stop, disclosure, shortcuts | repeated local controls | Shared controls with live feedback and stable focus | Preserve names, roles, keyboard behavior |

## Duplicates removed

- Duration, age, reset, compact-number, model and state formatters from model.ts; plural formatter from polish.ts.
- Spend count/share formatters and coverage duration/percentage presentation.
- Local Copy and StateBadge components, replaced by CopyButton and StatusPill.
- Repeated quota progress markup, speed statistic markup, empty paragraphs, and disclosure wrappers use ui components.
- Shared TimeAgo and Num own exact-value titles; native icon buttons retain accessible names and titles.
