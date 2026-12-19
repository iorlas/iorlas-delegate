import { expect, mock, test } from 'claude-code/testing'

test('snapshot table on desktop and terminal; refresh, error, session end', async ($, on) => {
  const clock = mock.clock(on)
  let calls = 0
  let fail = false
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.close', () => ({ value: undefined }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'test-session' }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', (_, e) => {
    calls++
    expect(e.argv.slice(-2)).toEqual(['feed', 'snapshot'])
    return { value: { exitCode: fail ? 1 : 0, stdout: JSON.stringify({ type: 'snapshot', now: 1800000000, corrupt: [{}], rows: ['running', 'done', 'failed'].map((state, n) => ({ session_id: `s${n}`, parent_id: 'parent', host: 'Claude', owner_label: 'Console review', section: state === 'running' ? 'ACTIVE' : state === 'failed' ? 'NEEDS ATTENTION' : 'RECENT', failed: state === 'failed', issues: false, tokens: { in: 84000, cached: 3100000, out: 6600, reasoning: null }, cost_usd: null, state, title: `Task ${state}`, harness: 'codex', model: 'sol', created_at: 1799999900, problems: [], verification_text: '' })) }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface, props: { title: 'Delegate', isFocused: false, bodyColumns: 80, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    for (const state of ['running', 'done', 'failed']) expect((await ui.find({ type: 'Text', text: `Task ${state}` }))?.text).toBe(`Task ${state}`)
    expect((await ui.find({ type: 'Text', text: /session records could not be read/ }))?.props.dimColor).toBe(true)
    fail = true
    await clock.advance(3000)
    expect((await ui.find({ type: 'Text', text: /Updates unavailable/ }))?.text).toContain('retrying')
    await ui.unmount()
  }
  await $.session.end({ reason: 'clear', sessionId: 'test-session', resume: { id: 'test-session' } })
  const stopped = calls
  await clock.advance(6000)
  expect(calls).toBe(stopped)
})

test('parent groups, calm history, pinned failures, accordion and narrow columns', async ($, on) => {
  const clock = mock.clock(on)
  const now = 1800000000
  const row = (session_id: string, parent_id: string, state = 'done', extra = {}) => ({
    session_id, parent_id, host: 'Claude', owner_label: parent_id === 'review' ? 'Console review' : 'Archive',
    title: `Task ${session_id}`, state, section: state === 'running' ? 'ACTIVE' : state === 'failed' ? 'NEEDS ATTENTION' : 'RECENT',
    failed: state === 'failed', issues: false, harness: 'codex', model: 'sol', actual_model: 'observed', requested: 'alias',
    created_at: now - 200, started_at: now - 100, last_activity_at: now - 100, ended_at: now - 10, updated_at: now - 10,
    tokens: { in: 84000, cached: 3100000, out: 6600, reasoning: 1000 }, cost_usd: 0.04, cost_source: 'harness',
    problems: [], verification_text: 'recorded acceptance', ...extra,
  })
  const rows = [row('run-full-id', 'review', 'running'), row('fail-full-id', 'review', 'failed'),
    row('old-fail', 'review', 'failed', { section: 'RECENT', ended_at: now - 90000 }),
    row('old-issues', 'archive', 'done', { issues: true, problems: ['recorded issue'], ended_at: now - 90000 }),
    row('queued', 'waiting', 'queued', { section: 'ACTIVE', owner_label: 'Waiting' }),
    ...Array.from({ length: 8 }, (_, i) => row(`done${i}`, 'review', 'done', { ended_at: now - i }))]
  let calls = 0
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.close', () => ({ value: undefined }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => {
    calls++
    return { value: { exitCode: 0, stdout: JSON.stringify({ type: 'snapshot', now, rows, corrupt: [] }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface, props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    const review = 'group:["Claude","review"]'
    const archive = 'group:["Claude","archive"]'
    expect((await ui.find({ key: review }))?.text).toContain('▾ Console review · 1 need you · 1 working · 9 done')
    expect((await ui.find({ key: archive }))?.text).toContain('▸ Archive')
    expect(await ui.find(surface === 'desktop' ? { type: 'Svg' } : { type: 'Text', text: /1 need you · 2 working · 10 done/ })).toBeDefined()
    expect((await ui.find({ key: 'group:["Claude","waiting"]' }))?.text).toContain('▸ Waiting')
    expect(await ui.find({ key: 'queued' })).toBeUndefined()
    expect(await ui.find({ key: 'old-issues' })).toBeUndefined()
    expect(await ui.find({ key: 'done4' })).toBeDefined()
    expect(!!(await ui.find({ key: 'done5' }))).toBe(surface === 'terminal')
    expect(await ui.find({ key: 'old-fail' })).toBeDefined()
    if (surface === 'desktop') expect((await ui.find({ key: 'older:["Claude","review"]' }))?.text).toBe('+3 older')
    await ui.press({ key: review })
    expect(await ui.find({ key: 'run-full-id' })).toBeUndefined()
    expect(await ui.find({ key: 'fail-full-id' })).toBeDefined()
    expect(await ui.find({ key: 'old-fail' })).toBeDefined()
    await ui.press({ key: review })
    if (surface === 'desktop') await ui.press({ key: 'older:["Claude","review"]' })
    expect(await ui.find({ key: 'done7' })).toBeDefined()
    expect(await ui.find({ key: 'older:["Claude","review"]' })).toBeUndefined()
    await ui.press({ key: 'run-full-id' })
    expect((await ui.find({ type: 'Text', text: /Requested alias/ }))?.text).toContain('alias')
    expect((await ui.find({ type: 'Text', text: /Cost \$0.04/ }))?.text).toContain('harness')
    expect((await ui.find({ type: 'Text', text: /reasoning/ }))?.text).toContain('1k reasoning')
    expect((await ui.find({ type: 'Text', text: /Started / }))?.text).toContain('ended')
    expect((await ui.find({ type: 'Text', text: /Verification:/ }))?.text).toContain('recorded acceptance')
    await clock.advance(3000)
    expect(await ui.find({ key: 'close:run-full-id' })).toBeDefined()
    await ui.press({ key: 'fail-full-id' })
    expect(await ui.find({ key: 'close:run-full-id' })).toBeUndefined()
    expect(await ui.find({ key: 'close:fail-full-id' })).toBeDefined()
    await ui.press({ key: 'fail-full-id' })
    expect(await ui.find({ type: 'Text', text: /Requested alias/ })).toBeUndefined()
    await ui.press({ key: archive })
    expect(await ui.find({ key: 'old-issues' })).toBeDefined()
    expect((await ui.findAll({ type: 'Text', text: /NEEDS YOU/ }))).toHaveLength(1)
    await ui.press({ key: 'old-issues' })
    expect((await ui.find({ type: 'Text', text: 'recorded issue' }))?.text).toBe('recorded issue')
    await ui.press({ key: 'close:old-issues' })
    await ui.press({ key: archive })
    // Restore history for the next attached surface; atoms are session scoped.
    await ui.unmount()
  }
  for (const width of [100, 60, 30]) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop', props: { title: 'Delegate', isFocused: false, bodyColumns: width, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    expect(await ui.find({ type: 'Text', text: /codex \/ observed/ })).toBeDefined()
    expect(!!(await ui.find({ type: 'Text', text: '1m' }))).toBe(true)
    expect(await ui.find({ type: 'Text', text: 'Task run-full-id' })).toBeDefined()
    await ui.unmount()
  }
  // Inspecting never launches detail commands or acknowledges results.
  expect(calls).toBe(3)
})


test('local command clock, wait colours and session cancellation', async ($, on) => {
  const clock = mock.clock(on)
  const now = 1800000000
  let calls = 0
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'test-session' }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.close', () => ({ value: undefined }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => {
    calls++
    return { value: { exitCode: 0, stdout: JSON.stringify({ type: 'snapshot', now, corrupt: [], rows:
      ['model', 'command', 'tool', 'stuck'].map((kind, i) => ({ session_id: kind, parent_id: 'p', host: 'Claude',
        owner_label: 'Live', title: kind, state: 'running', section: i === 3 ? 'NEEDS ATTENTION' : 'ACTIVE',
        stuck: i === 3, waiting_on: kind === 'stuck' ? null : kind, last_activity_at: now - [10, 60, 61, 720][i],
        current_since: now - [10, 60, 61, 720][i], current: `current ${kind}`, tokens: {}, problems: [] })) }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'terminal',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} } })
  expect((await ui.find({ type: 'Text', text: /1 need you · 3 working · 0 done/ }))?.text).toBeDefined()
  for (const label of ['NEEDS YOU · 1', 'WORKING · 3']) expect(await ui.find({ type: 'Text', text: label })).toBeDefined()
  expect((await ui.find({ type: 'Text', text: /running current model · 10s/ }))?.props.color).toBe('claude')
  expect((await ui.find({ type: 'Text', text: /running current tool · 1m/ }))?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: '!' }))?.props.color).toBe('error')
  expect((await ui.find({ type: 'Text', text: /stuck · no activity 12m/ }))?.props.color).toBe('error')
  await clock.advance(1000)
  expect(calls).toBe(1)
  expect((await ui.find({ type: 'Text', text: /running current model · 11s/ }))?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: /running current command · 1m/ }))?.props.color).toBe('warning')
  expect(await ui.find({ type: 'Text', text: /running current model · 11s/ })).toBeDefined()
  await $.session.end({ reason: 'clear', sessionId: 'test-session', resume: { id: 'test-session' } })
  await clock.advance(6000)
  expect(calls).toBe(1)
  expect(await ui.find({ type: 'Text', text: /running current model · 11s/ })).toBeDefined()
  await ui.unmount()
})

test('tabs, bounded widgets, sparkline spacing, timeline intervals and surface icons', async ($, on) => {
  const clock = mock.clock(on)
  const now = 1800000000
  const states = ['running', 'done', 'failed', 'running', 'stopped', 'queued', 'unknown', 'done', 'done', 'done']
  const rows = states.map((state, i) => ({
    session_id: `lane${i}`, parent_id: 'p', host: 'Claude', owner_label: 'Fleet', title: `Lane ${i} <&`, state,
    section: state === 'running' ? 'ACTIVE' : state === 'done' ? 'RECENT' : 'NEEDS ATTENTION',
    failed: state === 'failed', stuck: i === 3, attempts: i === 0 ? 2 : 1,
    started_at: now - (i + 1) * 100, ended_at: state === 'running' ? null : now - 10,
    current: 'pytest tests/', current_since: now - 1200, waiting_on: 'command',
    tokens: { in: 100, cached: 10, out: 20 }, problems: [],
  }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: JSON.stringify({ type: 'snapshot', now, rows, corrupt: [] }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} } })
    expect((await ui.find({ type: 'Text', text: /^Sessions$/ }))?.props.weight).toBe('semibold')
    expect((await ui.find({ type: 'Text', text: /^Sessions$/ }))?.props.color).toBe('claude')
    const glyphs = surface === 'desktop' ? ['⏳ 🔁', '✅', '❌', '⚠️', '⏸', '🕓', '❓'] : ['… ↻', '✓', '×', '!', 'Ⅱ', '◷', '?']
    const texts = (await ui.findAll({ type: 'Text' })).map(element => element.text)
    for (const text of glyphs) expect(texts).toContain(text)
    expect((await ui.find({ type: 'Text', text: /running pytest tests\/ · 20m/ }))?.props.dimColor).toBe(true)
    if (surface === 'desktop') {
      const widget = (await ui.find({ type: 'Svg' }))!
      expect(widget.props.height).toBe(130)
      const source = String(widget.props.source)
      expect(source).toContain('Tokens · shown set · in + out')
      expect(source).not.toContain('sample')
      const labelY = Number(/y="(\d+)" font-size="12">Session starts/.exec(source)![1])
      const barsY = [...source.matchAll(/<rect x="[\d.]+" y="([\d.]+)" width="18"/g)].map(m => Number(m[1]))
      expect(barsY.length).toBe(24)
      expect(Math.min(...barsY)).toBeGreaterThan(labelY + 10)
    } else expect(await ui.find({ type: 'Svg' })).toBeUndefined()
    await ui.press({ key: 'tab:Timeline' })
    expect(await ui.find({ key: 'lane0' })).toBeUndefined()
    expect((await ui.find({ type: 'Text', text: /^Timeline$/ }))?.props.weight).toBe('semibold')
    expect(await ui.find({ type: 'Text', text: '+2 more sessions' })).toBeDefined()
    for (const drawing of await ui.findAll({ type: 'Svg' })) {
      expect(Number(drawing.props.height)).toBeLessThanOrEqual(290)
      expect(Number(drawing.props.width)).toBeLessThanOrEqual(680)
      expect(drawing.props.isInteractive).toBe(true)
      expect(drawing.props.source).toContain(`viewBox="0 0 ${drawing.props.width} ${drawing.props.height}"`)
    }
    if (surface === 'desktop') {
      const drawings = await ui.findAll({ type: 'Svg' })
      expect(drawings.length).toBe(2)
      const source = String(drawings[1].props.source)
      expect(source).toContain('&lt;&amp;')
      expect(source.match(/<g>/g)?.length).toBe(8)
      expect(source).toContain('<animate')
      await clock.advance(1000)
      expect(String((await ui.findAll({ type: 'Svg' }))[1].props.source)).not.toBe(source)
    }
    await ui.press({ key: 'tab:Sessions' })
    expect(await ui.find({ key: 'lane0' })).toBeDefined()
    await ui.unmount()
  }
})

test('section failures draw a safe error line and leave tabs usable', async ($, on) => {
  const clock = mock.clock(on)
  let brokenTimeline = false
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: JSON.stringify({ type: 'snapshot', now: 1000, corrupt: [], rows: [{
    session_id: 'broken', parent_id: 'p', state: 'running', section: 'ACTIVE',
    title: brokenTimeline ? {} : 'Task', tokens: null, started_at: 100,
  }] }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} } })
  for (const text of ['Widgets unavailable', 'Sessions unavailable']) expect((await ui.find({ type: 'Text', text }))?.props.color).toBe('error')
  await ui.press({ key: 'tab:Timeline' })
  expect(await ui.find({ type: 'Svg' })).toBeDefined()
  brokenTimeline = true
  await clock.advance(3000)
  expect((await ui.find({ type: 'Text', text: 'Timeline unavailable' }))?.props.color).toBe('error')
  expect(await ui.find({ key: 'tab:Sessions' })).toBeDefined()
  await ui.unmount()
})
