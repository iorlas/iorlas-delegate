import { r5Rows, r5Grid, r5Verdict, r5TokenBar, r5Ring } from '../hooks/lab-r5'
import { palette, palettes } from '../hooks/theme'
import { compactLimit } from '../hooks/lab-r4'
import { statusPill, rowVariants } from '../hooks/svg-r3-rows'
import { expect, test } from 'claude-code/testing'
import { r3Groups, r3UtilitySamples } from '../hooks/lab-r3'
import { mixR3Samples } from '../hooks/svg-r3-mix'
import { limitR3Samples } from '../hooks/svg-r3-limits'
import { r2Groups } from '../hooks/lab-r2'
import { overlaySamples, segmentHits } from '../hooks/svg-r2-overlays'
import { rowDrawings, sessionRows } from '../hooks/svg-r2-rows'
import { svgGroups } from '../hooks/lab-svg'
import { esc, num, text, title } from '../hooks/svg-kit'

for (const surface of ['desktop', 'terminal', 'vscode', 'mobile'] as const) {
  test(`the static lab validates and renders every group on ${surface}`, { timeoutMs: 30000 }, async ($) => {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate-lab', surface,
      props: { title: 'Delegate lab', isFocused: true, bodyColumns: 100, placement: 'full',
        scroll: { offset: 0, bodyRows: 40 }, view: {} } })
    for (const group of 'ABCDEFGHIJKLM') {
      expect(await ui.find({ type: 'Text', text: new RegExp(`^${group} · `) })).toBeDefined()
    }
    expect(await ui.find({ type: 'Text', text: `bodyColumns=100 surface=${surface}` })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /^Sample failed:/ })).toBeUndefined()
    expect(await ui.find({ type: 'Markdown' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'SVG' })).toBeDefined()
    for (const group of svgGroups) {
      expect(await ui.find({ type: 'Text', text: `${group.id} · ${group.label}` })).toBeDefined()
    }
    expect(await ui.find({ type: 'Text', text: 'R2' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'R3' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'R4' })).toBeDefined()
    if (surface === 'terminal') expect(await ui.find({ type: 'Text',
      text: 'Paired theme previews (SVG unavailable on terminal)' })).toBeDefined()
    for (const group of [...r2Groups, ...r3Groups]) {
      expect(await ui.find({ type: 'Text', text: `${group.id} · ${group.label}` })).toBeDefined()
    }
    const boxes = await ui.findAll({ type: 'Box' })
    const hits = boxes.filter((box) => /:hit:/.test(String(box.key)))
    expect(hits.length).toBe(surface === 'terminal' ? 0 :
      [...overlaySamples, ...mixR3Samples].reduce((n, item) => n + item.hits.length, 0) + segmentHits.length + 1 +
      (rowVariants.length * 5 + 10) * 4 + 160 + 336)
    expect(hits.every((hit) => hit.props.position === 'relative')).toBe(true)
    expect(hits.filter((hit) => String(hit.key).startsWith('T5:hit:')).length).toBe(surface === 'terminal' ? 0 : 168)
    const tips = boxes.filter((box) => box.props.display === 'none' && box.props.backgroundColor === palette.ink)
    expect(tips.length).toBe(surface === 'terminal' ? 0 : hits.length + 7 + r5Rows.length * 2)
    expect(tips.every((tip) => tip.props.position === 'absolute' && tip.props.borderColor === 'inactive' &&
      Number(tip.props.width) <= 52)).toBe(true)
    expect(await ui.find({ type: 'Text', text: 'I2' })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: 'I3' })).toBeUndefined()
    const drawings = await ui.findAll({ type: 'Svg' })
    if (surface === 'terminal') expect(drawings.length).toBe(0)
    else expect(drawings.length).toBeGreaterThan(200)
    const captions = await ui.findAll({ type: 'Text', text: /^S[126]a · / })
    expect(captions.length).toBe(surface === 'terminal' ? 12 : 6)
    expect(boxes.filter((box) => String(box.key).startsWith('sample:C ')).length).toBe(10)
    expect(boxes.filter((box) => String(box.key).startsWith('sample:D ')).length).toBe(6)
    if (surface === 'desktop') {
      await ui.press({ key: 'speed:2' })
      expect(await ui.find({ type: 'Text', text: 'W3 state speed: .9s' })).toBeDefined()
    }
    await ui.unmount()
  })
}

test('the lab command opens its own full pane without a feed or timer', async ($, on) => {
  const registered: string[] = []
  on('command.register', (_, e) => {
    registered.push(e.name)
    return { value: { command: e.name } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('ui.open', (_, e) => {
    expect(e.id).toBe('delegate-lab')
    expect(e.placement).toBe('full')
    return { value: { isPlaced: true } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: false })
  expect(registered).toContain('delegate-lab')
  expect((await $.command.run({ command: 'delegate-lab', args: '', origin: { kind: 'composer' },
    presentation: { isFullscreen: true, columns: 100 } })).text).toBe('Delegate lab opened.')
})

// Generated SVG uses a small XML subset: balanced elements, quoted attributes and escaped entities.
const checkXml = (source: string) => {
  const stack: string[] = []
  let roots = 0, cursor = 0
  for (const match of source.matchAll(/<([^>]+)>/g)) {
    const between = source.slice(cursor, match.index)
    expect(between.includes('<')).toBe(false)
    expect(/&(?!amp;|lt;|gt;|quot;|apos;)/.test(between)).toBe(false)
    const tag = match[1]!, closing = tag.startsWith('/'), selfClosing = tag.endsWith('/')
    const name = tag.match(/^\/?([A-Za-z][\w:-]*)/)![1]!
    if (closing) expect(stack.pop()).toBe(name)
    else {
      if (!stack.length) { roots++; expect(name).toBe('svg') }
      const attributes = tag.slice(name.length).replace(/\/$/, '')
      expect(attributes.replace(/\s+[\w:-]+="[^"<>]*"/g, '').trim()).toBe('')
      expect(/&(?!amp;|lt;|gt;|quot;|apos;)/.test(attributes)).toBe(false)
      if (!selfClosing) stack.push(name)
    }
    cursor = match.index! + match[0].length
  }
  expect(stack).toEqual([])
  expect(roots).toBe(1)
  expect(source.slice(cursor)).toBe('')
}

test('SVG variants are XML with bounded dimensions and motion', () => {
  expect(svgGroups.length).toBe(9)
  expect(r2Groups.map((group) => group.samples.length)).toEqual([7, 8, 14, 8, 0])
  expect(sessionRows.length).toBe(6)
  for (const group of [...svgGroups, ...r2Groups, ...r3Groups, { id: 'rows', samples: [...rowDrawings, ...r3UtilitySamples] }]) {
    for (const item of group.samples) {
      const source = item.build()
      checkXml(source)
      expect(source).not.toMatch(/NaN|undefined|Infinity/)
      expect(source.length).toBeLessThanOrEqual(131072)
      expect(item.width).toBeGreaterThan(0)
      expect(item.width).toBeLessThanOrEqual(680)
      expect(item.height).toBeGreaterThan(0)
      expect(item.height).toBeLessThanOrEqual(290)
      expect(source).toContain(`width="${item.width}" height="${item.height}"`)
      if (group.id === 'R3a') expect(source).not.toContain('filter=')
      if (['S3', 'S5', 'T'].includes(group.id)) expect(source).not.toContain('<title>')
      if (['S4', 'W'].includes(group.id)) expect(source).toContain('<animate')
      if (group.id === 'S6') {
        for (const state of ['done', 'working', 'failed', 'stopped', 'attention']) expect(source).toContain(state)
      }
    }
  }
})

test('SVG text helpers escape XML and keep nonfinite coordinates out of markup', () => {
  expect(esc('<&"\'>')).toBe('&lt;&amp;&quot;&apos;&gt;')
  const hostile = '<script>&"\''
  checkXml(`<svg>${text(1, 2, hostile)}${title(hostile)}</svg>`)
  expect(num(Number.NaN)).toBe(0)
  expect(num(Number.POSITIVE_INFINITY)).toBe(0)
})

test('overlay geometry has one hit per datum and stays inside the drawing', () => {
  expect(overlaySamples.map((item) => item.hits.length)).toEqual([24, 24, 30, 4, 4, 168, 5])
  expect(segmentHits.length).toBe(4)
  expect(mixR3Samples.map((item) => item.hits.length)).toEqual([4, 0, 0, 7, 5, 0])
  for (const item of [...overlaySamples, ...mixR3Samples, ...limitR3Samples]) {
    for (const hit of item.hits) {
      expect(hit.x).toBeGreaterThanOrEqual(0)
      expect(hit.y).toBeGreaterThanOrEqual(0)
      expect(hit.width).toBeGreaterThan(0)
      expect(hit.height).toBeGreaterThan(0)
      expect(hit.x + hit.width).toBeLessThanOrEqual(item.width)
      expect(hit.y + hit.height).toBeLessThanOrEqual(item.height)
      expect(hit.detail).not.toMatch(/NaN|undefined|Infinity/)
    }
  }
  expect(overlaySamples[0]!.alignment).toBe(false)
  expect(overlaySamples[1]!.alignment).toBe(true)
  expect(overlaySamples[0]!.below).toBe(false)
  expect(overlaySamples[1]!.below).toBe(true)
})

const luminance = (hex: string) => {
  const channels = [1, 3, 5].map((offset) => {
    const value = parseInt(hex.slice(offset, offset + 2), 16) / 255
    return value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4
  })
  return channels[0]! * .2126 + channels[1]! * .7152 + channels[2]! * .0722
}
const contrast = (a: string, b: string) => {
  const x = luminance(a), y = luminance(b)
  return (Math.max(x, y) + .05) / (Math.min(x, y) + .05)
}

test('both theme variants keep SVG marks visible on white and near black', () => {
  expect(Object.keys(palettes)).toEqual(['light', 'dark'])
  for (const p of Object.values(palettes)) {
    for (const fill of [...p.mix, p.success, p.warning, p.error, p.inactive, p.accent, p.label]) {
      for (const surface of ['#ffffff', '#1a1a1a']) expect(contrast(fill, surface)).toBeGreaterThanOrEqual(3)
    }
    expect(contrast(p.text, p.surface)).toBeGreaterThanOrEqual(7)
    expect(contrast(p.muted, p.surface)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(p.failed, p.failure)).toBeGreaterThanOrEqual(4.5)
    for (const state of ['done', 'working', 'failed', 'stopped', 'attention'] as const) {
      expect(contrast(p[state], p.surface)).toBeGreaterThanOrEqual(4.5)
    }
  }
})

test('R4 builders keep percentages single, states distinct, and markup bounded', () => {
  for (const scheme of ['light', 'dark'] as const) {
    const p = palettes[scheme]
    const sources = ['done', 'working', 'failed', 'stopped', 'attention'].map((state) => statusPill(state, 32, scheme))
    expect(new Set([p.done, p.working, p.failed, p.stopped, p.attention]).size).toBe(5)
    expect(sources[1]).toContain('<animate')
    expect(sources[2]).not.toContain('filter=')
    expect(sources[2]).toContain('width="2"')
    for (const source of sources) { checkXml(source); expect(source).not.toMatch(/NaN|undefined|Infinity/) }
  }
  for (let i = 0; i < 4; i++) {
    const card = limitR3Samples[i]!.build(), compact = compactLimit(i)
    checkXml(compact)
    expect((card.match(new RegExp(`>${[3, 7, 41, 88][i]}%<`, 'g')) ?? []).length).toBe(1)
    expect(card).toContain(`projected ${[12, 21, 65, 112][i]}%`)
    expect(compact).toContain('width="36" height="36"')
    expect(compact).not.toMatch(/NaN|undefined|Infinity/)
  }
})

test('R4 renders paired previews and toggles heat hit areas without changing the session theme', { timeoutMs: 30000 }, async ($) => {
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate-lab', surface: 'desktop',
    props: { title: 'Delegate lab', isFocused: true, bodyColumns: 100, placement: 'full',
      scroll: { offset: 0, bodyRows: 40 }, view: {} } })
  expect((await ui.findAll({ type: 'Text', text: /^Light preview$/ })).length).toBe(6)
  expect((await ui.findAll({ type: 'Text', text: /^Dark preview$/ })).length).toBe(6)
  for (const layout of [1, 3, 4]) expect(await ui.find({ type: 'Text', text: `R4 · Layout ${layout}` })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: 'R4 · Layout 2' })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^Sample failed:/ })).toBeUndefined()
  const heatTips = await ui.findAll({ type: 'Text', text: /^Day [1-7] hour / })
  expect(heatTips.length).toBe(168 * 3)
  expect(heatTips.every((tip) => tip.props.color === palette.paper)).toBe(true)
  const hit = await ui.find({ key: 'T5:hit:0' })
  expect(hit).toBeDefined()
  const outlines = async () => (await ui.findAll({ type: 'Box' })).filter((box) => box.props.borderDimColor === true &&
    box.props.display === 'flex').length
  const before = await outlines()
  await ui.press({ key: 'heat:hits' })
  expect(await outlines()).toBe(before + 168 * 3)
  await ui.press({ key: 'heat:hits' })
  expect(await outlines()).toBe(before)
  const drawings = await ui.findAll({ type: 'Svg' })
  for (const item of drawings) {
    expect(Number(item.props.width)).toBeLessThanOrEqual(680)
    expect(Number(item.props.height)).toBeLessThanOrEqual(290)
    checkXml(String(item.props.source))
    expect(String(item.props.source)).not.toMatch(/NaN|undefined|Infinity/)
  }
  await ui.unmount()
})

test('R5 comes first and keeps identical row columns with one centered graphic', { timeoutMs: 30000 }, async ($) => {
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate-lab', surface: 'desktop',
    props: { title: 'Delegate lab', isFocused: true, bodyColumns: 100, placement: 'full',
      scroll: { offset: 0, bodyRows: 40 }, view: {} } })
  const previews = await ui.find({ key: 'R5:previews' })
  expect(previews?.props.flexDirection).toBe('column')
  expect(previews?.props.overflowX).toBeUndefined()
  const elements = await ui.findAll({})
  expect(elements.findIndex((item) => item.text === 'R5 · Layout 4')).toBeLessThan(
    elements.findIndex((item) => item.text === 'Delegate lab'))
  const rows = elements.filter((item) => String(item.key).startsWith('R5:row:'))
  expect(rows.length).toBe(r5Rows.length * 2)
  const children = (node: { children: unknown[] }): Array<{ type: string; props: Record<string, unknown>; children: unknown[] }> =>
    node.children.filter((child) => typeof child === 'object' && child !== null) as
      Array<{ type: string; props: Record<string, unknown>; children: unknown[] }>
  const graphics = (node: { children: unknown[] }): number => children(node).reduce((sum, child) =>
    sum + (child.type === 'Svg' ? 1 : graphics(child)), 0)
  const widths = rows.map((row) => children(row).map((cell) => cell.props.width))
  for (const rowWidths of widths) expect(rowWidths).toEqual([r5Grid.status, 0, r5Grid.model, r5Grid.tokens, r5Grid.age])
  for (const row of rows) {
    expect(row.props.height).toBe(r5Grid.height)
    expect(row.props.gap).toBe(r5Grid.gap)
    expect(row.props.alignItems).toBe('center')
    expect(graphics(row)).toBe(1)
    const cells = children(row)
    expect(cells[0]!.props.height).toBe(r5Grid.height)
    expect(cells[1]!.props.minWidth).toBe(0)
    expect(cells[1]!.props.flexGrow).toBe(1)
    expect(children(cells[1]!)[0]!.props.maxLines).toBe(1)
    expect(cells[4]!.props.alignItems).toBe('flex-end')
    expect(cells.filter((_, i) => i !== 1).every((cell) => cell.props.flexShrink === 0)).toBe(true)
  }
  for (const scheme of ['light', 'dark'] as const) {
    const limits = elements.filter((item) => String(item.key).startsWith(`R5:limit:${scheme}:`))
    expect(limits.length).toBe(4)
    expect(limits.every((item) => item.props.width === 0 && item.props.flexGrow === 1)).toBe(true)
    const scopes = elements.filter((item) => String(item.key).startsWith(`R5:scope:${scheme}:`))
    for (const scope of scopes) {
      const detail = children(scope).find((item) => item.props.display === 'none')
      expect(detail?.props.position).toBe('absolute')
      expect(detail && graphics(detail)).toBe(1)
    }
    expect((await ui.find({ key: `R5:preview:${scheme}` }))?.props.width).toBe('100%')
    expect(await ui.find({ key: `R5:legend:${scheme}` })).toBeDefined()
  }
  expect(await ui.find({ type: 'Text', text: r5Verdict })).toBeDefined()
  expect(r5Verdict).toContain('Grok 88% used / projected 112%')
  const bars = elements.filter((item) => item.type === 'Svg' && /^\d+k tokens$/.test(String(item.props.alt)))
  expect(bars.length).toBe(rows.length)
  expect(new Set(bars.map((bar) => bar.props.source)).size).toBe(r5Rows.length)
  for (const bar of bars) {
    expect(bar.props.height).toBe(24)
    checkXml(String(bar.props.source))
  }
  await ui.unmount()
})

test('R5 uses four muted token hues, bounded relative bars and transparent rings', () => {
  const widths = r5Rows.map((row) => {
    const source = r5TokenBar(row.tokens)
    checkXml(source)
    expect(source).not.toMatch(/NaN|undefined|Infinity/)
    const rects = [...source.matchAll(/<rect[^>]+>/g)].map((match) => match[0])
    expect(rects.length).toBe(4)
    expect(new Set(rects.map((mark) => mark.match(/fill="([^"]+)"/)![1])).size).toBe(4)
    return rects.reduce((sum, mark) => sum + Number(mark.match(/width="([^"]+)"/)![1]), 0)
  })
  expect(widths[0]).toBeLessThanOrEqual(48)
  for (let i = 1; i < widths.length; i++) {
    expect(widths[i]!).toBeLessThan(widths[i - 1]!)
    expect(widths[i]! / widths[0]!).toBeGreaterThan(r5Rows[i]!.tokens / r5Rows[0]!.tokens)
  }
  for (const value of [NaN, Infinity, -1, 0, 1e9]) expect(r5TokenBar(value)).not.toMatch(/NaN|undefined|Infinity/)
  for (let i = 0; i < 4; i++) {
    const source = r5Ring(i)
    checkXml(source)
    expect(source).toContain('width="36" height="36"')
    expect(source).not.toContain('<text')
    expect([...source.matchAll(/<circle[^>]+fill="([^"]+)"/g)].every((match) => match[1] === 'none')).toBe(true)
  }
})

test('R5 stacks full-width previews and needs at most 62 fixed cells per row', { timeoutMs: 30000 }, async ($) => {
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate-lab', surface: 'desktop',
    props: { title: 'Delegate lab', isFocused: true, bodyColumns: 62, placement: 'full',
      scroll: { offset: 0, bodyRows: 40 }, view: {} } })
  type Node = { type: string; props: Record<string, unknown>; children?: unknown[] }
  const space = (value: unknown): number => typeof value === 'number' ? value : value === 'sm' ? 1 : 0
  // SVG widths use CSS px, Boxes use character cells (8px at the standard app type size).
  // Count fixed children, gaps, padding and borders; a zero-width flexible title consumes no fixed budget.
  const required = (node: Node): number => {
    if (node.type === 'Svg') return Number(node.props.width) / 8
    if (node.type !== 'Box') return 0
    const children = (node.children ?? []).filter((child): child is Node => typeof child === 'object' && child !== null)
    const flow = children.filter((child) => child.props?.position !== 'absolute')
    const widths = flow.map(required)
    const horizontal = node.props.flexDirection === 'row'
    const content = horizontal ? widths.reduce((sum, width) => sum + width, 0) +
      Math.max(0, flow.length - 1) * space(node.props.gap) : Math.max(0, ...widths)
    const padding = 2 * space(node.props.paddingX ?? node.props.padding)
    const border = node.props.borderStyle ? 2 : 0
    const declared = typeof node.props.width === 'number' ? node.props.width : 0
    return Math.max(declared, space(node.props.minWidth), content + padding + border)
  }
  const root = await ui.find({ key: 'R5' })
  expect(root).toBeDefined()
  const walk = (node: Node) => {
    expect(required(node), String(node.props.key ?? node.type)).toBeLessThanOrEqual(62)
    expect(node.props.overflowX).not.toBe('scroll')
    for (const child of node.children ?? []) if (typeof child === 'object' && child !== null) walk(child as Node)
  }
  walk(root!)
  const previews = await ui.find({ key: 'R5:previews' })
  expect(previews?.props.flexDirection).toBe('column')
  expect(previews?.children.map((child) => (child as Node).props.key)).toEqual(['R5:preview:light', 'R5:preview:dark'])
  for (const scheme of ['light', 'dark']) {
    expect((await ui.find({ key: `R5:preview:${scheme}` }))?.props.width).toBe('100%')
    const names = await ui.findAll({ type: 'Box' })
    const limits = names.filter((item) => String(item.key).startsWith(`R5:limit:${scheme}:`))
    expect(limits.length).toBe(4)
    for (const limit of limits) {
      const label = (limit.children[1] as Node)
      expect(label.props.minWidth).toBe(6)
      expect(label.props.flexShrink).toBe(0)
    }
  }
  await ui.unmount()
})
