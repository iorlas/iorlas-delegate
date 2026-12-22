import { expect, test } from 'claude-code/testing'
import { r3Groups, r3UtilitySamples } from '../hooks/lab-r3'
import { mixR3Samples } from '../hooks/svg-r3-mix'
import { limitR3Samples } from '../hooks/svg-r3-limits'
import { r2Groups } from '../hooks/lab-r2'
import { overlaySamples, segmentHits } from '../hooks/svg-r2-overlays'
import { rowDrawings, sessionRows } from '../hooks/svg-r2-rows'
import { svgGroups } from '../hooks/lab-svg'
import { esc, num, text, title, palette } from '../hooks/svg-kit'

test('the static lab validates and renders every group on every surface', async ($) => {
  for (const surface of ['desktop', 'terminal', 'vscode', 'mobile'] as const) {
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
    for (const group of [...r2Groups, ...r3Groups]) {
      expect(await ui.find({ type: 'Text', text: `${group.id} · ${group.label}` })).toBeDefined()
    }
    const boxes = await ui.findAll({ type: 'Box' })
    const hits = boxes.filter((box) => /:hit:/.test(String(box.key)))
    expect(hits.length).toBe(surface === 'terminal' ? 0 :
      [...overlaySamples, ...mixR3Samples].reduce((n, item) => n + item.hits.length, 0) + segmentHits.length + 1)
    for (const hit of hits) expect(hit.props.position).toBe('relative')
    expect(hits.filter((hit) => String(hit.key).startsWith('T5:hit:')).length).toBe(surface === 'terminal' ? 0 : 168)
    const tips = boxes.filter((box) => box.props.display === 'none' && box.props.backgroundColor === palette.ink)
    expect(tips.length).toBe(surface === 'terminal' ? 0 : hits.length + 6)
    for (const tip of tips) {
      expect(tip.props.position).toBe('absolute')
      expect(tip.props.borderColor).toBe('inactive')
      expect(Number(tip.props.width)).toBeLessThanOrEqual(52)
    }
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
  }
})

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
