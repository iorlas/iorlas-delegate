import { mountPane } from './pane-ui'
import fixture from './fixtures/pane-regression'
import { expect, mock, test } from 'claude-code/testing'
import type { Row, Reader } from '../types'
import { paneRows } from '../hooks/format'

test('one list never caps running or attention rows and caps only newest finished', async ($, on) => {
  mock.store(on)
  on('session.id', () => ({ value: 'fixture-owner' }))
  mock.clock(on)
  const base = fixture.rows[0] as Row
  const running = Array.from({ length: 25 }, (_, i) => ({ ...base, session_id: `running-${i}`, parent_id: `other-${i}`,
    state: 'running', section: 'Working', started_at: fixture.now - i, ended_at: null })) as Row[]
  const attention = Array.from({ length: 12 }, (_, i) => ({ ...base, session_id: `attention-${i}`,
    state: 'failed', failed: true, section: 'Needs you' })) as Row[]
  const ended = Array.from({ length: 17 }, (_, i) => ({ ...base, session_id: `ended-${i}`,
    state: 'done', section: 'Earlier', ended_at: fixture.now - i })) as Row[]
  const rows = [...ended].reverse().concat(attention, running)
  const ordered = paneRows(rows, 10)
  expect(ordered.running.length).toBe(25)
  expect(ordered.attention.length).toBe(12)
  expect(ordered.ended.map((r) => r.session_id)).toEqual(ended.slice(0, 10).map((r) => r.session_id))
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
    value: { snapshot: { ...fixture, rows }, error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 30 }, view: {} } })
    const rendered = (await ui.findAll({ type: 'Box' })).filter((b) => String(b.key).startsWith('row:'))
    expect(rendered.map((r) => r.key)).toEqual([...ordered.running, ...ordered.attention, ...ordered.ended].map((r) => `row:${r.session_id}`))
    expect(rendered.length).toBe(47)
    expect((await ui.find({ key: 'show-finished' }))?.text).toBe('Show 7 more')
    expect(await ui.find({ key: 'tabs' })).toBeUndefined()
    expect((await ui.findAll({ type: 'Button' })).some((b) => /^group:|^tab:/.test(String(b.key)))).toBe(false)
    if (surface === 'terminal') {
    await ui.press({ key: 'show-finished' })
    expect((await ui.findAll({ type: 'Box' })).filter((b) => String(b.key).startsWith('row:')).length).toBe(54)
    expect(await ui.find({ key: 'show-finished' })).toBeUndefined()
    }
    await ui.unmount()
  }
})

test('frozen reader preserves two edges, prompt/final order, figures and upward fixed-colour shared reader tooltips', async ($, on) => {
  mock.store(on)
  on('session.id', () => ({ value: 'fixture-owner' }))
  mock.clock(on)
  on('process.hookEnv', () => ({ value: {} }))
  const message = '**Recorded message** ' + 'complete text '.repeat(20)
  const reader: Reader = { prompt: { text: 'Line one\nLine two\nLine three\nLine four', next: 123 },
    answer: { text: 'Final one\nFinal two\nFinal three\nFinal four', next: 456 },
    items: [{ id: 'latest', kind: 'message', text: message, at: fixture.now - 12, cut: false },
      { id: 'glob', kind: 'command', text: 'cp *.py *.txt', at: fixture.now - 20, cut: false }], earlier: 789 }
  on('process.run', (_, e) => {
    const part = e.argv.includes('--part') ? e.argv[e.argv.indexOf('--part') + 1] : null
    const earlier = e.argv.includes('--before')
    if (part) expect(e.argv).toContain(part === 'prompt' ? '123' : '456')
    if (earlier) expect(e.argv).toContain('789')
    const result = part ? { ...reader, [part]: { text: '\nRest of text', next: null } } : earlier ?
      { ...reader, items: [{ id: 'old', kind: 'message', text: 'Earlier message', at: fixture.now - 60, cut: false }], earlier: null } : reader
    return { value: { exitCode: 0, stdout: JSON.stringify(result), stderr: '', isStdoutTruncated: false } }
  })
  let stale = false
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
    value: { snapshot: fixture, error: stale, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 30 }, view: {} } })
    expect((await ui.find({ key: 'pane-layout' }))?.props.paddingX).toBe(1)
    expect(await ui.find({ key: 'verdict' })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /Activity|Esc closes|not read yet/ })).toBeUndefined()
    const lanes = (await ui.findAll({ type: 'Box' })).filter((b) => String(b.key).startsWith('limit-slot:'))
    expect(lanes.map((b) => b.key)).toEqual(['limit-slot:claude', 'limit-slot:codex', 'limit-slot:deepseek', 'limit-slot:glm', 'limit-slot:grok'])
    expect(lanes.every((b) => b.props.width === 0 && b.props.flexGrow === 1 && b.props.minHeight === lanes[0].props.minHeight)).toBe(true)
    expect((await ui.find({ key: 'limit-slot:deepseek' }))?.text).toContain('no data')
    expect(await ui.find({ type: 'Text', text: /by reset|→/ })).toBeUndefined()
    await ui.press({ key: 'licence:deepseek' })
    expect(await ui.find({ type: 'Text', text: /DeepSeek no reading/ })).toBeUndefined()
    const rendered = (await ui.findAll({ type: 'Box' })).filter((b) => String(b.key).startsWith('row:'))
    const width = 13
    for (const row of rendered) {
      const [status, title, model, tokens, age] = row.children
      expect(status.props.width).toBe(width)
      expect(status.props.flexDirection).toBe('column')
      expect(status.props.alignItems).toBe('flex-start')
      expect(status.props.justifyContent).toBe('center')
      expect(age.props.flexDirection).toBe('column')
      expect(age.props.alignItems).toBe('flex-end')
      expect(tokens.props.width).toBe(6)
      expect(title.props.width).toBe(0)
      expect(row.props.height).toBe(surface === 'terminal' ? 1 : 2)
    }
    expect((await ui.find({ key: 'regression-0' }))?.text).not.toContain('done')
    expect((await ui.find({ key: 'token-count:regression-0' }))?.text).toBe('500')
    expect((await ui.find({ key: 'regression-stopped' }))?.text).toContain('● stopped')
    expect((await ui.find({ key: 'token-count:regression-stopped' }))?.props.alignItems).toBe('flex-end')
    if (surface === 'desktop') expect((await ui.find({ key: 'token-count:regression-stopped' }))?.text).toBe('')
    await ui.press({ key: 'regression-0' })
    const detail = await ui.find({ key: 'detail:regression-0' })
    expect(detail?.props.paddingLeft).toBeUndefined()
    expect(detail?.children[0].props.paddingLeft).toBe(width + 2)
    expect(detail?.text.indexOf('Initial prompt')).toBeLessThan(detail?.text.indexOf('Final answer'))
    expect(detail?.text.indexOf('Final answer')).toBeLessThan(detail?.text.indexOf('new input'))
    expect(await ui.find({ key: 'reader:figures' })).toBeDefined()
    const prompt = await ui.find({ key: 'reader:prompt' })
    expect((await ui.find({ type: 'Text', text: /^Line one/ }))?.props.maxLines).toBe(3)
    await ui.press({ key: 'reader:prompt' })
    expect((await ui.find({ type: 'Text', text: /^Line one/ }))?.props.maxLines).toBeUndefined()
    await ui.press({ key: 'reader:more-prompt' })
    expect((await ui.find({ key: 'reader:prompt' }))?.text).toContain('Line four\nRest of text')
    await ui.press({ key: 'reader:answer' })
    await ui.press({ key: 'reader:more-answer' })
    expect((await ui.find({ key: 'reader:answer' }))?.text).toContain('Final four\nRest of text')
    const timeline = await ui.find({ key: 'timeline:latest' })
    expect((await ui.find({ type: 'Text', text: /^\d\d:/ }))?.props.maxLines).toBe(1)
    expect(timeline?.text).not.toContain('**')
    expect((await ui.find({ key: 'timeline:glob' }))?.text).toContain('cp *.py *.txt')
    if (surface === 'desktop') {
      const tip = (await ui.findAll({ type: 'Box' })).find((b) => b.props.backgroundColor === '#171c27')
      expect(tip?.props.position).toBe('absolute')
      expect(tip?.props.bottom).toBe(0)
      expect(tip?.props.top).toBeUndefined()
      const panels = (await ui.findAll({ type: 'Box' })).filter((b) => b.props.backgroundColor === '#171c27')
      expect(panels.length).toBe(4)
      expect(panels.every((b) => b.props.bottom === 0 && b.props.position === 'absolute')).toBe(true)
      const anchors = (await ui.findAll({ type: 'Box' })).filter((b) => b.props.position === 'absolute' && b.props.height === 0)
      expect(anchors.length).toBe(4)
      expect(anchors.every((b) => b.props.top === 0)).toBe(true)
      const lights = (await ui.findAll({ type: 'Text' })).filter((t) => t.props.color === '#eef1f7')
      expect(lights.some((t) => t.text.includes('Line four\nRest of text'))).toBe(true)
      expect(lights.some((t) => t.text.includes('Final four\nRest of text'))).toBe(true)
      expect(lights.every((t) => t.props.maxLines === 8)).toBe(true)
      expect(tip?.props.backgroundColor).toBe('#171c27')
      expect(JSON.stringify(await ui.drawn())).toContain('\"hover\":{\"display\":\"flex\"}')
      const light = (await ui.findAll({ type: 'Text' })).find((t) => t.props.color === '#eef1f7')
      expect(light?.props.maxLines).toBe(8)
      expect((await ui.findAll({ type: 'Text' })).some((t) => t.props.color === '#eef1f7' && t.text.includes('complete text '.repeat(20).trim()))).toBe(true)
    }
    expect((JSON.stringify(await ui.drawn()).match(/\"hover\"/g) ?? []).length).toBe(surface === 'desktop' ? 4 : 0)
    await ui.press({ key: 'reader:earlier' })
    expect(await ui.find({ key: 'timeline:old' })).toBeDefined()
    expect(await ui.find({ key: 'timeline:latest' })).toBeDefined()
    expect(await ui.find({ key: 'reader:earlier' })).toBeUndefined()
    expect((await ui.findAll({ type: 'Svg' })).some((n) => n.props.alt === 'Token split: fresh, cached, output, reasoning')).toBe(false)
    await ui.press({ key: 'regression-0' })
    expect(await ui.find({ key: 'detail:regression-0' })).toBeUndefined()
    await ui.unmount()
  }
})

test('every feed state retains the bounded row grid and no token graphics on both surfaces', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'fixture-owner' }))
  const states = ['launching', 'queued', 'running', 'verifying', 'done', 'failed', 'interrupted', 'stopped',
    'owner-stopped', 'needs-attention', 'unknown']
  const rows = states.map((state, i) => ({ ...fixture.rows[0], session_id: `shape-${i}`, parent_id: 'fixture-owner',
    state, section: 'Working', title: 'Long title '.repeat(20), actual_model: 'very-long-model-name'.repeat(6),
    stop_requested: state === 'owner-stopped',
    tokens: i % 2 ? { in: null, out: null, fresh: null, cached: null, reasoning: null, new: null } : fixture.rows[0].tokens })) as Row[]
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
    value: { snapshot: { ...fixture, rows }, error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    const rendered = (await ui.findAll({ type: 'Box' })).filter((b) => String(b.key).startsWith('row:'))
    expect(rendered.length).toBe(states.length)
    for (const row of rendered) {
      expect(row.children.map((c) => c.props.width)).toEqual([13, 0, 6, 6, 4])
      expect(row.children[1].props.flexShrink).toBe(1)
      expect(row.children.filter((_, i) => i !== 1).every((c) => c.props.flexShrink === 0)).toBe(true)
      expect(row.children[1].children[0].props.maxLines).toBe(1)
      expect(row.children[2].children[0].props.maxLines).toBe(1)
    }
    const graphics = await ui.findAll({ type: 'Svg' })
    expect(graphics.length).toBe(surface === 'desktop' ? fixture.licences.length : 0)
    const marks = graphics.filter((s) => Number(s.props.width) === 48)
    expect(marks.length).toBe(0)
    expect(marks.every((s) => s.props.isInteractive === false)).toBe(true)
    expect(await ui.find({ type: 'Text', text: /^Activity$/ })).toBeUndefined()
    expect((await ui.findAll({ type: 'Button' })).some((b) => String(b.key).startsWith('lane:'))).toBe(false)
    await ui.unmount()
  }
})

test('reader restores kind icons and content emoji, and omits unknowns without shifting token columns', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'fixture-owner' }))
  const unknown = { in: null, out: null, cached: null, fresh: null, reasoning: null, new: null }
  const base = { ...fixture.rows[0], attempts: 0, started_at: null, commands: undefined, tokens: unknown,
    model: null, actual_model: null, requested: null }
  const rows = [
    { ...base, session_id: 'unknown-running', state: 'running', section: 'Working' },
    { ...base, session_id: 'unknown-done', state: 'done', section: 'Earlier' },
    { ...base, session_id: 'known-output', state: 'done', section: 'Earlier', attempts: 2,
      tokens: { ...unknown, out: 25, cached: 0, reasoning: 0 }, commands: { total: 0, failed: 0 } },
    { ...base, session_id: 'known-input', state: 'done', section: 'Earlier',
      tokens: { ...unknown, in: 1000, fresh: 1000 } }
  ] as Row[]
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
    value: { snapshot: { ...fixture, rows }, error: false, tick: 0 } }, version: 1 } }))
  const kinds = ['message', 'command', 'read', 'edit', 'search', 'test', 'error', 'final']
  const icons = ['💬', '⚡', '📖', '✏️', '🔍', '🧪', '❌', '🏁']
  const fallback = ['"', '$', 'r', '+', '/', '?', '✕', '✓']
  let answer = ''
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: JSON.stringify({
    prompt: { text: '🚀 Prompt **verbatim** 🇹🇷', next: null }, answer: { text: answer, next: null },
    items: kinds.map((kind, i) => ({ id: kind, kind, at: fixture.now - i,
      text: kind === 'message' ? '**Ready** ✅ 🇹🇷' : 'cp *.py *.txt 🚀', cut: false })), earlier: null
  }), stderr: '', isStdoutTruncated: false } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    answer = ''
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
        scroll: { offset: 0, bodyRows: 30 }, view: {} } })
    expect(await ui.find({ key: 'session-header' })).toBeUndefined()
    const marks = (await ui.findAll({ type: 'Svg' })).filter((s) => Number(s.props.width) === 48)
    expect(marks.length).toBe(0)
    for (const id of ['unknown-running', 'unknown-done']) {
      const row = await ui.find({ key: `row:${id}` })
      expect(row?.children[3].props.width).toBe(6)
      expect((await ui.find({ key: `token-count:${id}` }))?.text).toBe('')
      expect(row?.text).not.toContain('?')
      await ui.press({ key: id })
      const detail = await ui.find({ key: `detail:${id}` })
      expect(detail?.text).not.toMatch(/—|0 attempts|New input|Cached|Output|Reasoning|Time taken|Commands|Final answer/)
      expect(await ui.find({ key: 'reader:answer-block' })).toBeUndefined()
      expect((await ui.find({ key: 'reader:figures' }))?.text).toBe('')
      expect((await ui.find({ key: 'reader:prompt' }))?.text).toBe('🚀 Prompt **verbatim** 🇹🇷')
      const panels = (await ui.findAll({ type: 'Box' })).filter((b) => b.props.backgroundColor === '#171c27')
      expect(panels.length).toBe(surface === 'desktop' ? 9 : 0)
      const lights = (await ui.findAll({ type: 'Text' })).filter((t) => t.props.color === '#eef1f7')
      for (const [i, kind] of kinds.entries()) {
        const icon = (surface === 'desktop' ? icons : fallback)[i]
        expect((await ui.find({ key: `timeline:${kind}` }))?.text).toContain(`${icon} `)
        if (surface === 'desktop') expect(lights.some((t) => t.text.startsWith(`${icon} `))).toBe(true)
      }
      expect((await ui.find({ key: 'timeline:message' }))?.text).toContain('Ready ✅ 🇹🇷')
      expect((await ui.find({ key: 'timeline:message' }))?.text).not.toContain('**')
      expect((await ui.find({ key: 'timeline:command' }))?.text).toContain('cp *.py *.txt 🚀')
      if (surface === 'desktop') {
        expect(lights.some((t) => t.text === '🚀 Prompt **verbatim** 🇹🇷')).toBe(true)
        expect(lights.some((t) => t.text.includes('Ready ✅ 🇹🇷'))).toBe(true)
      }
      await ui.press({ key: id })
    }
    answer = '**Finished** 🎉 🇹🇷'
    await ui.press({ key: 'known-output' })
    expect((await ui.find({ key: 'reader:answer' }))?.text).toBe('Finished 🎉 🇹🇷')
    const figures = await ui.find({ key: 'reader:figures' })
    expect(figures?.text).toContain('25output')
    expect(figures?.text).toContain('0cached')
    expect(figures?.text).toContain('0 reasoning')
    expect(figures?.text).toContain('0commands · 0 failed')
    expect(figures?.text).not.toMatch(/New input|Time taken|—/)
    expect((await ui.find({ key: 'detail:known-output' }))?.text).toContain('2 attempts')
    expect((await ui.find({ key: 'token-count:known-output' }))?.text).toBe('')
    expect((await ui.find({ key: 'token-count:known-input' }))?.text).toBe('')
    if (surface === 'desktop') expect((await ui.findAll({ type: 'Text' })).some((t) =>
      t.props.color === '#eef1f7' && t.text === 'Finished 🎉 🇹🇷')).toBe(true)
    await ui.press({ key: 'known-output' })
    await ui.unmount()
  }
})

test('narrow pane uses full-width rings, equal previews and figures, aligned timeline, identity last and chronological pages', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'fixture-owner' }))
  let attempts = 1, answer = ''
  const model = 'full-model-name-without-spaces-'.repeat(15)
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12', value: {
    snapshot: { ...fixture, rows: [{ ...fixture.rows[0], session_id: 'wide-reader', attempts,
      state: 'running', section: 'Working', ended_at: null, actual_model: model }] }, error: false, tick: 0 } }, version: 1 } }))
  on('process.hookEnv', () => ({ value: {} }))
  const offsets = [0, 0, 0, 0, -360, -60, -120]
  on('process.run', (_, e) => ({ value: { exitCode: 0, stdout: JSON.stringify({
    prompt: { text: 'Actual request '.repeat(80), next: null }, answer: { text: answer, next: null },
    items: e.argv.includes('--before') ? [
      { id: 'inserted', kind: 'message', text: 'Later timestamp in an earlier file page', at: fixture.now + 1, cut: false },
      { id: 'old', kind: 'command', text: 'old command', at: fixture.now - 7200, cut: false }
    ] : offsets.map((offset, i) => ({ id: `time-${i}`, kind: 'message', text: `Message ${i}`, at: fixture.now + offset, cut: false })),
    earlier: e.argv.includes('--before') ? null : 99
  }), stderr: '', isStdoutTruncated: false } }))
  for (const surface of ['desktop', 'terminal'] as const) for (const columns of [62, 100]) {
    answer = ''
    attempts = 1
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: false, bodyColumns: columns, placement: 'dock',
        scroll: { offset: 0, bodyRows: 30 }, view: {} } })
    expect(await ui.find({ key: 'pane-header' })).toBeUndefined()
    const limits = await ui.find({ key: 'limits' })
    expect(limits?.props.width).toBe('100%')
    const slots = (await ui.findAll({ type: 'Box' })).filter((b) => b.key?.startsWith('limit-slot:'))
    expect(slots.length).toBe(5)
    expect(slots.every((slot) => slot.props.width === 0 && slot.props.flexGrow === 1 && slot.props.minWidth === 0)).toBe(true)
    await ui.press({ key: 'wide-reader' })
    expect((await ui.find({ key: 'reader:passages' }))?.props.flexDirection).toBe('column')
    expect((await ui.find({ key: 'reader:prompt-block' }))?.props.width).toBe('100%')
    expect(await ui.find({ key: 'reader:answer-block' })).toBeUndefined()
    await ui.press({ key: 'wide-reader' })
    answer = 'Final answer '.repeat(80)
    await ui.press({ key: 'wide-reader' })
    expect((await ui.find({ key: 'reader:passages' }))?.props.flexDirection).toBe('row')
    for (const key of ['reader:prompt-block', 'reader:answer-block']) {
      const block = await ui.find({ key })
      expect(block?.props.width).toBe(0)
      expect(block?.props.flexGrow).toBe(1)
      expect(block?.props.flexShrink).toBe(1)
      expect(block?.props.minWidth).toBe(0)
    }
    const timeline = async () => (await ui.findAll({ type: 'Box' }))
      .filter((b) => b.key?.startsWith('timeline:')).map((b) => b.key)
    expect(await timeline()).toEqual([0, 1, 2, 3, 5, 6, 4].map((i) => `timeline:time-${i}`))
    await ui.press({ key: 'reader:earlier' })
    expect(await timeline()).toEqual(['timeline:inserted', ...[0, 1, 2, 3, 5, 6, 4].map((i) => `timeline:time-${i}`), 'timeline:old'])
    const figures = await ui.find({ key: 'reader:figures' })
    expect(figures?.props.flexDirection).toBe('row')
    const figureColumns = await Promise.all(['time', 'fresh', 'cached', 'output', 'commands'].map((name) => ui.find({ key: `figure:${name}` })))
    expect(figureColumns.every(Boolean)).toBe(true)
    expect(figures?.children.every((child) => child.props.width === 0 && child.props.flexGrow === 1 && child.props.minWidth === 0)).toBe(true)
    expect((await ui.find({ key: 'figure:output' }))?.text).toContain('output · 40 reasoning')
    expect(JSON.stringify((await ui.find({ key: 'figure:commands' }))?.children)).toContain('\"color\":\"error\"')
    expect((await ui.findAll({ type: 'Text' })).filter((text) => text.props.size === 'heading').length).toBe(0)
    const line = await ui.find({ key: 'timeline:time-0' })
    expect(line?.props.flexDirection).toBe('row')
    expect(line?.props.gap).toBe(2)
    expect(line?.children[0].props.width).toBe(13)
    expect(line?.children[0].children[0].props.tabular).toBe(true)
    expect(line?.children[1].props.width).toBe(0)
    expect(line?.children[1].props.flexGrow).toBe(1)
    const identity = await ui.find({ key: 'reader:identity' })
    expect(identity?.props.paddingLeft).toBe(15)
    expect(identity?.text).toContain(model)
    expect(identity?.text).not.toContain('attempts')
    expect(identity?.children[0].props.maxLines).toBeUndefined()
    const detail = await ui.find({ key: 'detail:wide-reader' })
    expect(detail?.text.endsWith(identity?.text ?? 'missing')).toBe(true)
    expect(JSON.stringify(await ui.drawn())).not.toContain('"width":680')
    await ui.press({ key: 'reader:prompt' })
    expect((await ui.find({ key: 'reader:passages' }))?.props.flexDirection).toBe('column')
    expect((await ui.find({ key: 'reader:prompt-block' }))?.props.width).toBe('100%')
    attempts = 3
    await ui.redraw()
    expect((await ui.find({ key: 'reader:identity' }))?.text).toContain('3 attempts')
    await ui.press({ key: 'wide-reader' })
    await ui.unmount()
  }
})
