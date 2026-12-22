import { expect, test } from 'claude-code/testing'
import { svgGroups } from '../hooks/lab-svg'
import { esc, num, text, title } from '../hooks/svg-kit'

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
    const drawings = await ui.findAll({ type: 'Svg' })
    expect(drawings.length).toBe(surface === 'terminal' ? 0 : 62)
    const captions = await ui.findAll({ type: 'Text', text: /^S[126]a · / })
    expect(captions.length).toBe(surface === 'terminal' ? 12 : 6)
    expect((await ui.findAll({ type: 'Box' })).filter((box) => String(box.key).startsWith('sample:')).length)
      .toBeGreaterThan(250)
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

test('all 45 SVG variants are XML with bounded dimensions and interactive details', () => {
  expect(svgGroups.length).toBe(9)
  for (const group of svgGroups) {
    expect(group.samples.length).toBe(5)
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
      if (item.interactive) expect(source).toContain('<title>')
      if (group.id === 'S3') expect([...source.matchAll(/<title>/g)].length).toBe(24)
      if (group.id === 'S5') expect([...source.matchAll(/<title>/g)].length).toBe(30)
      if (group.id === 'S4') expect(source).toContain('<animate')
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
