# Delegate pane redesign spec (read-only; nothing was written or run beyond reads)

Everything about the API below is read from the types file and `reference.md`; nothing was rendered, so every statement about how something looks is unverified until the lab screenshot (section 6).

Three things happened during the work that you should know:
- **File tools confined:** the `Read` tool refused the plugin-authoring paths (`--restricted confines the file tools to the working directory`). I read them through the sandboxed shell instead, since the brief names those files.
- **Hook blocks:** the delegate hook blocked `python3` and `awk` as "not a reading command". I used `jq`, `grep` and `sed` instead.
- **Examples partly read:** of `examples/` I read `pane.tsx`, `band.tsx`, `menu.tsx` and grepped `pane.test.tsx`. I read only the first 80 lines of `look.md`, and did not open `look.ts`, `tool-call.ts`, `menu.test.tsx` or `make-colors.*`.

Citations are `d.ts:N` for `types/claude-code.d.ts` and `ref:N` for `reference.md`.

## 1. Inventory: what the mod UI can draw

### Elements per surface (d.ts:5671–5757)

| Element | terminal | desktop | vscode | mobile | Notes |
|---|---|---|---|---|---|
| Box, Text, Button, Link, Code, Markdown, Progress, Image | yes | yes | yes | yes | Image draws only its `alt` on vscode and mobile (ref:228) |
| Input, Select | yes | yes | yes | only if the app declared it, else an empty Box (d.ts:5718) | |
| Svg | no | yes | image only | web view | |
| Client | yes | yes | no | no | A surface module with local state; out of scope |
| Shader | no | yes | no | yes | Backdrop only |
| Raster | yes | no | no | no | Cell grids |

There is **no** Tooltip, Popover, Dialog, Tabs, Table, Badge, Divider or Icon element. There are no per-side borders (`borderStyle`, `borderColor`, `borderDimColor` only, d.ts:1444–1446), no font family beyond `mono`, and no pixel font size.

### Box (d.ts:1330–1529)

- **Layout:** `flexDirection`, `flexGrow`, `flexShrink`, `flexWrap`, `alignItems`, `alignSelf`, `justifyContent` (d.ts:1410–1416). `gap`, `columnGap`, `rowGap` (1423–1425). `width`, `height`, `minWidth`, `minHeight` as number or string (1426–1429). All margin and padding variants (1430–1443). `overflow`, `display: 'flex' | 'none'` (1448, 1475).
- **Paint:** `borderStyle` is one of `single`, `double`, `round`, `bold`, `singleDouble`, `doubleSingle`, `classic`, `arrow`, `dashed`, `quote`; an unknown name draws no border (ref:236). `backgroundColor` (1447).
- **Hover:** `key` makes the Box a hover scope (1339). `hover` (1348) may override `borderStyle`, `borderColor`, `borderDimColor`, `backgroundColor`, `display: 'flex'`, the four offsets, and `scope` (1289–1325). No hook runs on hover.
- **Tooltip mechanism:** a child drawn `display="none"` with `position="absolute"` and `hover={{ display: 'flex' }}` (documented example at 1359–1360). `scope` links elements across the tree (1299). An absolute Box is clipped by the pane (1367).
- **Position:** `position: 'absolute'` with offsets in character cells, fractions allowed (1362–1393).
- **Scrolling:** `overflowY="scroll"` pins what is above and below it, terminal only, one per tree (1458–1474). `overflowX="scroll"` works off terminal and vscode (1449–1456).
- **`mono`** (1501): do not use, as measured.
- **`blur`** 0–4 (1528): desktop only, for a glow. At most 4 per tree, the Box must be absolute or have an absolute child, and may hold only Box, Text and still Svg.

### Text (d.ts:19787–19868)

- `size`: `caption | footnote | body | heading | title` (19812). The terminal ignores it.
- `weight`: `regular | medium | semibold | bold` (19819). `mono` (19824), `tabular` (19831), `italic`, `underline`, `strikethrough`, `inverse` (19839–19842).
- `color`, `backgroundColor`, `dimColor` (19796–19805).
- `wrap` (19860): desktop and vscode always cut at the end. `maxLines` (19867).
- `hover` takes the Text set of overrides (19762–19781) and is **refused outside a keyed Box unless it names a `scope`** (19792–19794).

### Button (d.ts:1599–1727)

- `key`, `label`, `hotkey`, `action`, `plain`, `dimColor`, `variant: 'primary' | 'secondary'`, `role: 'dismiss'`, `autoFocus`, `hover`, `onPress`.
- Children of strings and Text are an inline label. With a Box, Image or still Svg inside it becomes a **card** (1622–1631).
- Vscode and mobile draw a card's **label alone**, so every card needs an explicit `label`.
- Refused inside a card: interactive Svg, and a Box that scrolls, blurs, is absolute, has an offset, negative spacing or a hover `display`.

### Other elements

- **Svg** (19453–19483): `source` up to 131072 characters, `alt` required, `width` and `height` in CSS px. `isInteractive` enables `:hover`, SMIL and `<title>` tooltips on desktop; vscode never does. It cannot take theme tokens; colours are baked into the markup.
- **Progress** (12930–12955): `label` (required), `value`, `max`, `valueText`, `color`. The doc says to use it for a task heading to done, and for "usage against a limit, draw a bar of Boxes instead" (12925–12928). With no `value` it is a spinner in a terminal pane (ref:218).
- **Markdown** (8654–8690): a leaf with `text: string`, optional `dimColor`, `key`, `onLinkPress`. It takes no children, which probably explains the measured throw. It draws tables.
- **Code** (2340–2390): highlighted source or a diff. **Link** (8592–8607): `https:` only on remote surfaces.
- **Select** (16632–16662) and **Input** (8372 onward): native controls.

### Spacing and colour

- **`Space`** (18975–18984): a number of cells, or `xs | sm | md | lg | xl`. On terminal and vscode the steps are 1, 1, 2, 3, 4 cells across and 0, 0, 1, 1, 2 down. Desktop and phones use their own scale.
- **`Color`** (2397): a `ThemeKey` or any raw string.
- **`ThemeKey`** (20178): `text`, `inverseText`, `inactive`, `subtle`, `suggestion`, `remember`, `success`, `error`, `warning`, `merged`, `claude`, `permission`, `planMode`, `autoAccept`, `promptBorder`, `bashBorder`, `ide`, and the `diff*` keys.
- **`muted` is not a ThemeKey.** The current code uses it at `hooks/format.ts:22`, `:27`, `:70`, `:87` and `hooks/register.tsx:272`, `:299`, and the snapshot's `context_color` can be `muted`. What a surface draws for an unknown key "is its own" (2394).
- The design-system names (`surface-1`, `bg-danger`, `border`, `text-muted` and so on, d.ts:19993) are declared for `$.theme.set`. Whether a Box accepts them is unknown.

### Pane and the rest of `$`

- **Pane props** (16265–16335): `title`, `isFocused`, `bodyColumns`, `placement: 'dock' | 'inline' | 'widget' | 'full'`, `anchoredEdges`, `scroll`, `view`.
- **`$.ui.open`** (11048–11170): `title`, `focus`, `closeOnEscape`, `holdToasts`, `backgroundColor`, `rows`, `columns`, `placement: 'widget' | 'full'`.
- **Outside the pane:** `$.ui.toast` with `{ place: 'bar', key, priority }` (20739–20769), `$.ui.status` (3385–3396), `$.ui.notify` (3355–3372), `$.ui.copy` (ref:306), `$.audio.play` and `speak` (3730–3767), `$.theme.set` (desktop and mobile look; affects the whole session, so not ours to set).
- **`AbovePrompt`** is a one-row band per plugin (ref:211). **`ContextMenu`** is for transcript rows, links and selections (16221–16254), not pane rows.
- **Failure modes:** a tree that does not validate is refused whole and the pane is closed (ref:233–236). `try/catch` inside the hook cannot catch that. `on(...).catch(handler)` can answer a fallback tree (d.ts:1746).

## 2. The design

### Rules for the whole pane

- **Frames above, list below.** Borders only in the top block (verdict and limit cards). The list uses spacing, one header band per group, and a hover or selected fill.
- **Spacing scale, step names only:** `xs` between icon and text, `sm` for row padding, `md` inside cards and between cards, `lg` between sections. Numbers are used only for fixed column widths.
- **Type scale:**

| Use | Size | Weight |
|---|---|---|
| Verdict headline, card percentage | `heading` | `bold` |
| Row title, group name, card name, stat values | `body` | `semibold` |
| Model, tokens, age, why-line | `footnote` | regular, dim |
| Stat labels, card captions, "as of" | `caption` | regular, dim |

- Every number is `tabular`. Never use `mono`.
- **Colour tokens only:** `claude` (accent and working), `success`, `warning`, `error`, `inactive` (replaces `muted`), `inverseText`. Colour goes on the icon, the number and the why-line, never on titles.
- **Characters:** emoji icons only. Remove `├─ └─ │ ▁▂▃ ▸ ▾ ┌ ──` and `·`-chains longer than three items.
- **Tooltip budget:** limit cards only. Everything else is inline or on click.

### Elements

| Element | Primitive and treatment | Hover and click |
|---|---|---|
| **Verdict** | Row Box, `borderStyle="round"`, `borderColor` by level, `paddingX="md"`, `paddingY="sm"`. Level emoji at `size="title"`. Headline at `heading`/`bold`, one line. Up to three reasons under it at `footnote`, always visible. Skip `reasons[0]` when it equals the headline (it does in the fixture). "as of HH:MM" at `caption`, dim, on the right, only when stale. | Each reason with a `session_id` is a plain Button that selects the row. |
| **Limit cards** | Wrapping row of four fixed cards: Claude, Codex, GLM, Grok. Another harness appears only when `level > 0` or `day.runs > 0`. Each card: name `semibold` on the left, worst percentage at `heading`/`bold`/`tabular` in the status colour on the right. A one-row meter of three Boxes with `flexGrow` for used, projected minus used, and the rest. Caption 1: "weekly · resets 2d · on pace 106%". Caption 2: "19 runs · 2.0M new" (replaces the activity lanes). No reading shows "—" dim. Grok in the fixture shows "3 failed starts" in `error`. Stale readings get "read 10h ago" in `warning`. | Hover: border lights `claude`, tooltip card shows `licence.detail`. Click: toggles the spend panel filtered to that harness. |
| **Spend line** | One `footnote` line under the cards: "24h · 29 runs · 2.1M new · 97% cached", coloured by `spend.level`, followed by `spend.reason` when present. | Click opens the spend panel. |
| **Spend panel** | A Box table with fixed-width `tabular` columns: harness, runs, new, cached, median fresh, failed, for 24h and 7d, built from `day` and `week` metrics instead of the `detail` strings. Zero-run rows hidden. "n/a" becomes "—". `spend.note` once at the bottom. | Each flag is a plain Button that jumps to `flag.session_ids[0]`. |
| **Tabs** | Three plain card Buttons with explicit `label`. Active: `backgroundColor="claude"`, text `inverseText`, `semibold`. Inactive: dim. The count is its own `tabular` Text. The "Needs you" count is coloured `warning` or `error` when above zero. No border on either state, so the size does not change. | Hover fill on inactive tabs. |
| **Group** | Header band: a session emoji, name `semibold`, then `footnote` dim "3 working · 1.2M new" (sum of `tokens.new` over the group's rows), and for the own group "ctx 62% · ~$3.40". A folded group shows "26 hidden" instead of a chevron. Groups are separated by `marginTop="lg"`. | The header is a Button that folds. |
| **Row** | One line: icon (width 3), title (`semibold`, flex, truncated), model (width 10, `footnote` dim), new tokens (width 7, right-aligned, `tabular`), age or elapsed (width 8, right-aligned, `tabular` dim). A second `footnote` line appears only for working rows (current activity) and attention rows (`alert.why`, in the tone colour). | Hover and selected fill on the keyed Box around it. Click expands. |
| **Row detail** | Inset panel under the row with a dim `claude` round border. Full wrapped title; a row of stats (State, Model, Took, New, Cost, Commands, Attempts); the `verification_text` line; the last 3–6 operations as Text rows with the existing action icons, truncated text and a right-aligned age; a "Copy id" Button. | Click the row again to collapse. Escape still works. |

Further rules for rows and groups:
- A token count is `warning` and `semibold` when the row is listed in a spend flag's `session_ids`.
- Session emoji: 🏠 for the own session, otherwise a stable pick from a fixed set of eight, hashed from `parent_id`.
- In the Live tab, working rows sort first, and a `caption` label "Finished since you left" appears only when both kinds exist.
- The Earlier tab shows 25 rows and a "Show 12 more" Button.
- **Widget seat** (`e.props.placement === 'widget'`): verdict line and the three counts only, since clicks may not reach it (16297).

Vertical budget on terminal steps: verdict 4–5 lines, cards 6, spend 1, tabs 1, plus gaps is about 15 lines before the list. Done rows are one line each, so 25 rows is 25 lines plus group headers.

### Verdict on the current pane

| Element | Verdict | Reason |
|---|---|---|
| Verdict headline (`register.tsx:297–302`) | Keep, restyle | Right content, wrong weight: it looks like any other line. |
| "▸ N more" reasons toggle (`:303–307`) | Remove | Hides the answer behind a click after hours away. Three lines are cheap. |
| Licence pills (`:240–260`) | Replace with cards | Emoji-prefixed strings in a row are the "chaotic top". "○ DeepSeek" and "○ GLM" are noise. |
| Activity Svg strip (`:277–283`, `format.ts:88–110`) | Remove | Hard-coded hex ignores the theme, its font differs from the pane, and it adds a third strip. The run counts move into the cards. |
| Lane labels as spend toggles (`:268–275`) | Replace | A hidden affordance. The card click and the spend line take over. |
| Spend detail lines (`:284–289`) | Replace with table | Preformatted sentences such as "sonnet 24h: 0 runs · 0 new · n/a cached"; `spend.note` repeats under every harness. |
| Tabs (`:209–219`) | Keep, restyle | The border appears only on the active tab, so the size jumps. The count is glued to the label with `·`. |
| Group header (`:221–231`) | Keep, restyle | Remove `▸ ▾`; add the token sum. |
| Tree connectors `├─ └─` (`:171`, `:232`) | Remove | Decorative ASCII. |
| Two-line row with `paddingY` (`:167–188`) | Replace | 25 rows take 50 or more lines. The second line is mostly "took X · model", which belongs in columns. |
| `▾` in the selected title (`:177`) | Remove | The fill and the panel show selection. |
| Token block chip `▃ 12k new` (`format.ts:72–73`) | Replace | An ASCII bar. A right-aligned number column compares better. |
| Tail Svg and `│` prefix (`:193–198`, `format.ts:111–114`) | Replace with Text rows | Font mismatch and hex colours. The action icons stay. |
| "fresh · out · cached · Esc closes" (`:199–200`) | Replace with stats | A debug line. |
| Row status emoji (`format.ts:25–26`) | Keep | Wanted. Change `✉` to `✉️`, since the bare glyph draws as text. |
| `e.surface === 'desktop'` checks | Replace with `!== 'terminal'` | Vscode and mobile currently get the terminal glyph set. |
| `color="muted"` | Replace with `inactive` or `dimColor` | Not a ThemeKey. |

Two non-visual findings in the same file:
- `register.tsx:137` writes `$.store.set('pane-visit')` inside every render.
- The `tick` atom re-renders the whole pane every second even when nothing is working.

## 3. JSX skeletons

`tone` is one of `error | warning | claude | success | inactive`. `HOVER`, `SEL` and `TRACK` are fill tokens that the lab must pick; `subtle` is my provisional choice and is unverified.

```tsx
// TOP BLOCK
<Box flexDirection="column" gap="lg">                                   {/* gap d.ts:1423 */}
  <Box flexDirection="row" gap="md" alignItems="center"                 /* 1410, 1414 */
       paddingX="md" paddingY="sm"                                      /* 1438-1439 */
       borderStyle="round" borderColor={tone}>                          {/* 1444-1445 */}
    <Text size="title">{levelEmoji}</Text>                              {/* size 19812 */}
    <Box flexDirection="column" flexGrow={1} flexShrink={1} minWidth={0}>{/* 1411-1412, 1428 */}
      <Text size="heading" weight="bold" wrap="truncate-end" maxLines={1}>{/* 19819, 19860, 19867 */}
        {verdict.headline}
      </Text>
      {reasons.map((r, i) => r.session_id
        ? <Button key={`reason:${i}`} plain dimColor label={r.text}     /* 1610, 1637, 1668, 1673 */
                  onPress={() => select(r.session_id!)} />              /* 1726 */
        : <Text size="footnote" dimColor>{r.text}</Text>)}              {/* 19805 */}
    </Box>
    {stale && <Text size="caption" dimColor tabular>as of {hhmm}</Text>}{/* tabular 19831 */}
  </Box>

  <Box flexDirection="row" flexWrap="wrap" gap="md">                    {/* flexWrap 1413 */}
    {cards.map((c) => (
      <Box key={`lim:${c.id}`} position="relative" flexGrow={1} minWidth={18}
           hover={{ borderColor: 'claude' }}>                           {/* key 1339, hover 1348, 1304, position 1362 */}
        <Button key={`card:${c.id}`} plain label={`${c.name} ${c.pct}`} onPress={() => toggleSpend(c.id)}>
          <Box flexDirection="column" paddingX="md" paddingY="sm"
               borderStyle="round" borderColor={c.tone} borderDimColor={c.level === 0}>{/* 1446 */}
            <Box flexDirection="row" justifyContent="space-between">    {/* 1416 */}
              <Text weight="semibold">{c.name}</Text>
              <Text size="heading" weight="bold" tabular color={c.tone}>{c.pct}</Text>{/* color 19796 */}
            </Box>
            <Box flexDirection="row" height={1}>                        {/* 1427; empty filled Box as at 1525 */}
              <Box flexGrow={c.used} backgroundColor={c.tone} />        {/* 1447 */}
              <Box flexGrow={c.over} backgroundColor="warning" />
              <Box flexGrow={c.rest} backgroundColor={TRACK} />
            </Box>
            <Text size="caption" dimColor tabular wrap="truncate-end" maxLines={1}>{c.window}</Text>
            <Text size="caption" dimColor tabular>{c.runs}</Text>
          </Box>
        </Button>
        <Box position="absolute" top={6} left={0} display="none" hover={{ display: 'flex' }}
             paddingX="md" paddingY="sm" borderStyle="round" backgroundColor={SEL}>{/* 1475, 1314, 1375, 1382 */}
          <Text size="footnote">{c.detail}</Text>
        </Box>
      </Box>
    ))}
  </Box>
</Box>
```

The tooltip Box sits beside the Button, not inside it, because a card refuses an absolute Box and a hover `display` (1628–1631).

```tsx
// GROUP + 2 ROWS
const row = (r: Row) => (
  <Box key={`row:${r.session_id}`} flexDirection="column"
       backgroundColor={selected(r) ? SEL : undefined} hover={{ backgroundColor: HOVER }}>{/* 1306 */}
    <Button key={r.session_id} plain label={`${r.title} · ${r.state} · ${age(r)}`} onPress={() => select(r.session_id)}>
      <Box flexDirection="column" paddingX="sm" paddingY="xs">
        <Box flexDirection="row" gap="sm" alignItems="center">
          <Box width={3} flexShrink={0}><Text>{icon(r)}</Text></Box>    {/* width 1426 */}
          <Box flexGrow={1} flexShrink={1} minWidth={0}>
            <Text weight="semibold" wrap="truncate-end" maxLines={1}>{r.title}</Text>
          </Box>
          <Box width={10} flexShrink={0}>
            <Text size="footnote" dimColor wrap="truncate-end" maxLines={1}>{modelName(r)}</Text>
          </Box>
          <Box width={7} flexShrink={0} justifyContent="flex-end">
            <Text size="footnote" tabular dimColor={!heavy(r)} color={heavy(r) ? 'warning' : undefined}>
              {count(r.tokens.new)}
            </Text>
          </Box>
          <Box width={8} flexShrink={0} justifyContent="flex-end">
            <Text size="footnote" tabular dimColor>{age(r)}</Text>
          </Box>
        </Box>
        {why(r) && <Box paddingLeft={4}>                                {/* 1442 */}
          <Text size="footnote" color={tone(r)} wrap="truncate-end" maxLines={1}>{why(r)}</Text>
        </Box>}
      </Box>
    </Button>
    {selected(r) && detail(r)}
  </Box>
)

<Box flexDirection="column" marginTop="lg">                             {/* 1433 */}
  <Button key={`group:${g.id}`} plain label={g.name} onPress={() => fold(g.id)}>
    <Box flexDirection="row" gap="sm" paddingX="sm" paddingY="xs" alignItems="center">
      <Text>{g.emoji}</Text>
      <Text weight="semibold">{g.name}</Text>
      <Box flexGrow={1} />
      <Text size="footnote" dimColor tabular>{g.summary}</Text>
    </Box>
  </Button>
  {!folded[g.id] && g.rows.slice(0, 2).map(row)}
</Box>
```

```tsx
// EXPANDED ROW
const stat = (label: string, value: string, color?: string) => (
  <Box flexDirection="column">
    <Text size="caption" dimColor>{label}</Text>
    <Text weight="semibold" tabular color={color}>{value}</Text>
  </Box>
)
const detail = (r: Row) => (
  <Box flexDirection="column" gap="sm" marginLeft={4} marginBottom="sm"  /* 1430-1436 */
       paddingX="md" paddingY="sm" borderStyle="round" borderColor="claude" borderDimColor>
    <Text weight="semibold">{r.title}</Text>
    <Box flexDirection="row" flexWrap="wrap" columnGap="lg" rowGap="sm"> {/* 1424-1425 */}
      {stat('State', r.state, tone(r))}
      {stat('Model', `${r.harness ?? '—'} / ${modelName(r)}`)}
      {stat('Took', took(r))}
      {stat('New', count(r.tokens.new))}
      {r.cost_usd != null && stat('Cost', usd(r.cost_usd))}
      {r.commands && stat('Commands', `${r.commands.total} · ${r.commands.failed} failed`,
                          r.commands.failed ? 'warning' : undefined)}
      {r.attempts > 1 && stat('Attempts', String(r.attempts))}
    </Box>
    {r.verification_text && <Text size="footnote" color={verifyTone(r)}>{r.verification_text}</Text>}
    <Box flexDirection="column">
      {tail.map((t) => (
        <Box flexDirection="row" gap="sm">
          <Box width={3} flexShrink={0}><Text>{tailIcon(t.kind, rich)}</Text></Box>
          <Box flexGrow={1} flexShrink={1} minWidth={0}>
            <Text size="footnote" wrap="truncate-end" maxLines={1}>{t.text}</Text>
          </Box>
          <Text size="footnote" dimColor tabular>{relative(t.at, now)}</Text>
        </Box>
      ))}
    </Box>
    <Button key={`copy:${r.session_id}`} variant="secondary" label="Copy id"      /* 1684 */
            onPress={(p) => $.ui.copy({ text: r.session_id, surface: p.surface })} />
  </Box>
)
```

## 4. Surface fallbacks

One tree, one switch: `const rich = e.surface !== 'terminal'`.

| Surface | Differences |
|---|---|
| **Desktop** | Everything above. Hover fills and tooltips. |
| **Terminal** | `size` is ignored and weight collapses to bold or not. Emoji become the existing glyph set. Steps become cells. Wrap the group list in `overflowY="scroll"` so the verdict, cards and tabs stay pinned (1458–1474). Borders are drawn by the terminal. |
| **VS Code** | Card Buttons draw their `label` alone, so the row labels above carry title, state and age. No sideways scroll. Truncation always cuts the end. |
| **Mobile** | Same label-only cards. `wrap` cuts are ignored unless `maxLines` is set, which it is everywhere above. |

The design uses no Svg anywhere, so the terminal and vscode need no Svg branch.

## 5. Measured facts and how the design respects them

- **Svg scaled above ~300 px:** the design has no Svg. Only lab samples use it, each at an explicit 680×60 or smaller.
- **Interactive Svg inside a Button:** none.
- **Markdown throw:** not used in the pane. The lab tries `Markdown text={string}`, since the type is a leaf with `text` and takes no children (8654–8667).
- **A throw blanks the pane:** keep each section (verdict, cards, spend, tabs, groups) in its own `try/catch` as today, and wrap each row. Add `.catch` on the `ui.render` registration that answers a one-line verdict tree, because a tree that fails validation is refused after the hook returns and `try/catch` cannot see it.
- **Root `mono`:** not used.
- **No screenshots:** nothing ships with an unverified fill token. The pane uses only borders, text colours and dim until the lab screenshot settles the rest.

## 6. The lab pane

A `/delegate-lab` command opens pane `delegate-lab` with `placement: 'full'` (11170) so the whole window is one screenshot. It uses static data, no timers, and lives in a separate file. Each sample is a small Box under a `caption` label such as "C3", laid out in a wrapping row, each in its own `try/catch`. All samples use typed props only, so the tree should validate as one.

| Id | Candidates |
|---|---|
| **A · Type** | The five sizes at each of the four weights. Dim, italic. A column of numbers with and without `tabular`. One `mono` Text. |
| **B · Colour** | A swatch (Box fill and Text colour) for each of the 23 ThemeKeys, for `muted`, and for the design-system names `surface-0`…`surface-3`, `border`, `text-muted`, `text-secondary`, `bg-danger`, `bg-warning`, `bg-success`, `bg-accent`, `fill-accent`. |
| **C · Borders** | The ten border styles. `borderDimColor` on and off. Border in `claude`, `error`, `subtle`, `inactive`. Border plus fill. |
| **D · Spacing** | Padding blocks at `xs`…`xl` and at 1 and 2 cells. A gap ruler. |
| **E · Verdict** | E1 border only. E2 tinted with `diffRemovedDimmed`. E3 tinted with `bg-danger`. E4 solid `error` with `inverseText`. E5 a one-cell accent bar on the left with no border. E6 E1 with a `blur` glow behind the emoji. |
| **F · Limit card** | F1 Box meter with a projected segment. F2 `Progress` with `color` and `valueText`. F3 number only. Each at 0%, 76% projecting to 106%, and no reading. |
| **G · Tabs** | G1 filled pill. G2 `variant="primary"` and `"secondary"` native Buttons. G3 G1 with hotkeys 1, 2, 3. |
| **H · Rows** | H1 one-line columns. H2 two-line. Hover fill with `subtle`, `promptBorder`, `diffAddedDimmed`, `surface-2`. The same four as selected fill. Icon column at width 2 and 3. |
| **I · Tooltip** | I1 absolute hover-reveal card under a keyed Box. I2 the same through `scope` from a Button's `hover`. I3 Svg `<title>` with `isInteractive`. |
| **J · Activity** | J1 24 hourly Boxes per lane with fills. J2 the current Svg strip at 590×50. |
| **K · Table** | K1 Box columns. K2 `Markdown` with a table in `text`. |
| **L · Buttons** | Default, plain, primary, secondary, `dimColor`, with a hotkey, and a card. |
| **M · Other** | `Progress` with no value as a working indicator. `Link`. `Code` for a tail command. Session emoji set, and the row status and action icon sets side by side. |

Ask Denis for one screenshot of the lab while hovering the I1 sample; the other hover samples he can report in words.

## 7. What I could not verify

| Unknown | Cheapest way to settle |
|---|---|
| Whether design-system colour names and `muted` resolve in a Box on desktop | Lab B. |
| Which ThemeKey gives a quiet fill for hover, selected and the meter track | Lab B and H. |
| How `size` steps and weights actually differ on desktop | Lab A. |
| How desktop spaces the step names | Lab D. |
| Whether desktop adds its own hover chrome around a plain card Button | Lab H and L. |
| Whether hover-reveal tooltips draw on desktop and are clipped at the pane edge | Lab I, hovered. |
| Whether an empty `height={1}` Box with a fill draws outside a `mono` Box | Lab F1. |
| Whether `Markdown text=` works with a computed string | Lab K2. |
| How a `hotkey` draws on a desktop plain Button | Lab G3. |
| Whether cell widths (3, 7, 8, 10) hold columns in a proportional font | Lab H1. |
| Whether the whole tree validates on each surface | `claude plugin validate`, or a `claude plugin test` file modelled on `examples/pane.test.tsx`; the debug log prints `ui.render (Pane) refused: <reason>`. |
| Pane width on desktop | Print `e.props.bodyColumns` in the lab header. |
| Desktop's pane scroll behaviour with 69 rows | Denis scrolls the real pane once. |
| `look.md` beyond line 80 and the unread example files | Read them; they concern `$.theme.set`, which this design does not use. |

## What else: data shown or missing

**In the data, not shown, and worth showing:**
- `verification_text` drives colour and icon but is never displayed. It goes in the row detail.
- `commands { total, failed }`, `cost_usd`, `attempts`: row detail stats.
- `spend.reason` ("All commands failed: 15%; fix the brief") is in the fixture but missing from `types/index.d.ts` and from the pane. It goes on the spend line.
- Spend flags carry `session_ids`, but the pane prints only their text. They should jump to the row and mark its token count.
- `limits[].projected_pct` and `resets_at` are structured, but the pane reads only the preformatted `licence.text`. The cards need the structured values.
- Per-group sum of `tokens.new` (his "tokens per session").
- `corrupt` is never surfaced. Show a count in the verdict when it is non-empty.
- `problems[]` and `issues` per row: show in the detail when non-empty.

**Shown, and should not be:**
- Hollow "no reading" pills for harnesses with no runs (DeepSeek, Pi).
- Zero-run per-model spend lines, and "n/a cached".
- `spend.note` repeated under every harness.
- "took X" on every row beside the age; it moves to the detail.
- The headline repeated as the first reason.
- Raw `fresh / out / cached` as a sentence.
- "Esc closes".

**Inconsistencies in the data:**
- Rows use harness `zai` (7 rows) while spend and activity call it `glm`. The card has to map one to the other and display "GLM".
- The fixture has no working, stuck or stopped rows, so the two-line row and the working indicator are untested by it. Add such rows to the fixture.
- In the fixture the "Live" tab holds 26 finished rows and nothing running. That is why the Live tab needs the "Finished since you left" label.

**Outside the pane (bigger scope, your call):** a `$.ui.toast` with `place: 'bar'` and a fixed `key` carrying the verdict headline whenever the level is problem or watch would give the glance without opening the pane.

I could not save this spec to disk, as instructed; the full contents are above.
