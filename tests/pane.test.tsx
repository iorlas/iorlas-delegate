import fixture from './fixtures/pane'
import { expect, mock, test } from 'claude-code/testing'
import { attentionKey } from '../hooks/format'

test('snapshot table on desktop and terminal; refresh, error, session end', async ($, on) => {
  mock.store(on)
  on('session.id', () => ({ value: 'test-session' }))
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
    return {
      value: {
        exitCode: fail ? 1 : 0,
        stdout: JSON.stringify({
          type: 'snapshot',
          now: 1800000000,
          corrupt: [{}],
          limits: [{ name: 'secondary', source: 'codex', used_pct: 62, window_minutes: 10080,
            resets_at: 1800003600, at: 1800000000, pace: 'watch', projected_pct: 91, fresh: true, age: 0 }],
          rows: ['running', 'done', 'failed'].map((state, n) => ({
            session_id: `s${n}`,
            parent_id: 'parent',
            host: 'Claude',
            owner_label: 'Console review',
            section: state === 'running' ? 'ACTIVE' : state === 'failed' ? 'NEEDS ATTENTION' : 'RECENT',
            failed: state === 'failed',
            issues: false,
            tokens: { in: 84000, cached: 3100000, out: 6600, reasoning: null, fresh: 0, new: 6600 },
            cost_usd: null,
            state,
            title: `Task ${state}`,
            harness: 'codex',
            model: 'sol',
            created_at: 1799999900,
            problems: [],
            verification_text: ''
          }))
        }),
        stderr: '',
        isStdoutTruncated: false,
        isStderrTruncated: false
      }
    }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({
      plugin: 'iorlas-delegate',
      component: 'Pane',
      requestId: 'delegate',
      surface,
      props: { title: 'Delegate', isFocused: false, bodyColumns: 80, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} }
    })
    for (const state of ['running', 'done', 'failed'])
      expect((await ui.find({ type: 'Text', text: `Task ${state}` }))?.text).toBe(`Task ${state}`)
    expect((await ui.find({ type: 'Text', text: /session records could not be read/ }))?.props.dimColor).toBe(true)
    if (surface === 'desktop') {
      const widget = (await ui.find({ type: 'Svg' }))!
      expect(widget.props.width).toBe(680)
      expect(widget.props.height).toBe(130)
      expect(String(widget.props.source)).toContain('>62%</text>')
      expect(String(widget.props.source)).toContain('codex · weekly')
      expect(String(widget.props.source).match(/height="64"/g)?.length).toBe(4)
    } else {
      expect(await ui.find({ type: 'Text', text: 'Limit codex weekly 62% · projected 91%' })).toBeDefined()
      expect(await ui.find({ type: 'Svg' })).toBeUndefined()
    }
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

test('parent groups, calm history, inspected failures, accordion and narrow columns', async ($, on) => {
  mock.store(on)
  on('session.id', () => ({ value: 'test-session' }))
  const clock = mock.clock(on)
  const now = 1800000000
  const row = (session_id: string, parent_id: string, state = 'done', extra = {}) => ({
    session_id,
    parent_id,
    host: 'Claude',
    owner_label: parent_id === 'review' ? 'Console review' : 'Archive',
    title: `Task ${session_id}`,
    state,
    section: state === 'running' ? 'ACTIVE' : state === 'failed' ? 'NEEDS ATTENTION' : 'RECENT',
    failed: state === 'failed',
    issues: false,
    harness: 'codex',
    model: 'sol',
    actual_model: 'observed',
    requested: 'alias',
    created_at: now - 200,
    started_at: now - 100,
    last_activity_at: now - 100,
    ended_at: now - 10,
    updated_at: now - 10,
    tokens: { in: 84000, cached: 3100000, out: 6600, reasoning: 1000, fresh: 0, new: 6600 },
    cost_usd: 0.04,
    cost_source: 'harness',
    problems: [],
    verification_text: 'recorded acceptance',
    ...extra
  })
  const rows = [
    row('run-full-id', 'review', 'running'),
    row('fail-full-id', 'review', 'failed'),
    row('old-fail', 'review', 'failed', { section: 'RECENT', ended_at: now - 90000 }),
    row('old-issues', 'archive', 'done', { issues: true, problems: ['6 of 48 commands failed', 'recorded issue'], ended_at: now - 90000 }),
    row('queued', 'waiting', 'queued', { section: 'ACTIVE', owner_label: 'Waiting' }),
    ...Array.from({ length: 8 }, (_, i) => row(`done${i}`, 'review', 'done', { ended_at: now - i }))
  ]
  let calls = 0
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.close', () => ({ value: undefined }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => {
    calls++
    return {
      value: {
        exitCode: 0,
        stdout: JSON.stringify({ type: 'snapshot', limits: [], now, rows, corrupt: [] }),
        stderr: '',
        isStdoutTruncated: false,
        isStderrTruncated: false
      }
    }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({
      plugin: 'iorlas-delegate',
      component: 'Pane',
      requestId: 'delegate',
      surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} }
    })
    expect(await ui.find({ type: 'Text', text: /^Limit / })).toBeUndefined()
    const review = 'group:["Claude","review"]'
    const archive = 'group:["Claude","archive"]'
    expect((await ui.find({ key: review }))?.text).toContain(
      surface === 'desktop' ? '▾ Console review · 1 need you · 1 working · 9 earlier'
        : '▾ Console review · 0 need you · 1 working · 10 earlier'
    )
    expect((await ui.find({ key: archive }))?.text).toContain('▸ Archive')
    expect(
      await ui.find(surface === 'desktop' ? { type: 'Svg' } : { type: 'Text', text: /0 need you · 2 working · 11 earlier/ })
    ).toBeDefined()
    expect((await ui.find({ key: 'group:["Claude","waiting"]' }))?.text).toContain('▸ Waiting')
    expect(await ui.find({ key: 'queued' })).toBeUndefined()
    expect(await ui.find({ key: 'old-issues' })).toBeUndefined()
    expect(await ui.find({ key: 'done4' })).toBeDefined()
    expect(!!(await ui.find({ key: 'done5' }))).toBe(surface === 'terminal')
    expect(!!(await ui.find({ key: 'old-fail' }))).toBe(surface === 'terminal')
    if (surface === 'desktop') expect((await ui.find({ key: 'older:["Claude","review"]' }))?.text).toBe('+4 older')
    await ui.press({ key: review })
    expect(await ui.find({ key: 'run-full-id' })).toBeUndefined()
    expect(!!(await ui.find({ key: 'fail-full-id' }))).toBe(surface === 'desktop')
    expect(await ui.find({ key: 'old-fail' })).toBeUndefined()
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
    expect(await ui.findAll({ type: 'Text', text: /NEEDS YOU/ })).toHaveLength(0)
    expect(await ui.find({ type: 'Text', text: /6 failed cmds/ })).toBeUndefined()
    expect((await ui.find({ key: 'old-issues' }))?.text).toContain(surface === 'desktop' ? '✅' : '✓')
    await ui.press({ key: 'old-issues' })
    expect((await ui.find({ type: 'Text', text: 'recorded issue' }))?.text).toBe('recorded issue')
    await ui.press({ key: 'close:old-issues' })
    await ui.press({ key: archive })
    // Restore history for the next attached surface; atoms are session scoped.
    await ui.unmount()
  }
  for (const width of [100, 60, 30]) {
    const ui = await $.ui.mount({
      plugin: 'iorlas-delegate',
      component: 'Pane',
      requestId: 'delegate',
      surface: 'desktop',
      props: { title: 'Delegate', isFocused: false, bodyColumns: width, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} }
    })
    expect(await ui.find({ type: 'Text', text: /codex · observed/ })).toBeDefined()
    expect(!!(await ui.find({ type: 'Text', text: /^1m \d+s$/ }))).toBe(true)
    expect(await ui.find({ type: 'Text', text: 'Task run-full-id' })).toBeDefined()
    await ui.unmount()
  }
  // Inspecting acknowledges only pane attention; it never launches detail commands.
  expect(calls).toBe(3)
})

test('local command clock, wait colours and session cancellation', async ($, on) => {
  mock.store(on)
  on('session.id', () => ({ value: 'test-session' }))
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
    return {
      value: {
        exitCode: 0,
        stdout: JSON.stringify({
          type: 'snapshot', limits: [],
          now,
          corrupt: [],
          rows: ['model', 'command', 'tool', 'stuck', 'waiting'].map((kind, i) => ({
            session_id: kind,
            parent_id: 'p',
            host: 'Claude',
            owner_label: 'Live',
            title: kind,
            state: 'running',
            section: i === 3 ? 'NEEDS ATTENTION' : 'ACTIVE',
            stuck: i === 3,
            waiting_on: kind === 'stuck' ? null : kind === 'waiting' ? 'command' : kind,
            last_activity_at: now - [10, 60, 61, 720, 60][i],
            current_since: now - [10, 60, 61, 720, 60][i],
            started_at: now - 30 - i,
            current: kind === 'waiting' ? null : `current ${kind}`,
            harness: 'codex',
            model: 'sol',
            tokens: { in: 1000, out: 200, fresh: 1000, new: 1200 },
            problems: []
          }))
        }),
        stderr: '',
        isStdoutTruncated: false,
        isStderrTruncated: false
      }
    }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({
    plugin: 'iorlas-delegate',
    component: 'Pane',
    requestId: 'delegate',
    surface: 'terminal',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} }
  })
  expect((await ui.find({ type: 'Text', text: /1 need you · 4 working · 0 earlier/ }))?.text).toBeDefined()
  for (const label of ['NEEDS YOU · 1', 'WORKING · 4']) expect(await ui.find({ type: 'Text', text: label })).toBeDefined()
  for (const activity of ['running current model · 10s', 'running current command · 1m', 'waiting on command · 1m']) {
    const segment = await ui.find({ type: 'Text', text: activity })
    expect(segment?.props.color).toBe('claude')
    expect(segment?.props.dimColor).toBe(false)
    expect(segment?.text).toBe(activity)
  }
  const metadata = await ui.find({ type: 'Text', text: ' · codex · sol · 1.2k new' })
  expect(metadata?.props.dimColor).toBe(true)
  expect(metadata?.props.color).toBeUndefined()
  expect((await ui.find({ type: 'Text', text: '30s' }))?.props.color).toBe('claude')
  expect((await ui.find({ type: 'Text', text: /running current model · 10s/ }))?.props.color).toBe('claude')
  expect((await ui.find({ type: 'Text', text: /running current tool · 1m/ }))?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: '!' }))?.props.color).toBe('error')
  expect((await ui.find({ type: 'Text', text: /stuck · no activity 12m/ }))?.props.color).toBe('error')
  await clock.advance(1000)
  expect(calls).toBe(1)
  expect((await ui.find({ type: 'Text', text: /running current model · 11s/ }))?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: /running current command · 1m/ }))?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: 'waiting on command · 1m 1s' }))?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: 'waiting on command · 1m 1s' }))?.props.dimColor).toBe(false)
  expect((await ui.find({ type: 'Text', text: '32s' }))?.props.color).toBe('warning')
  expect(await ui.find({ type: 'Text', text: /running current model · 11s/ })).toBeDefined()
  await $.session.end({ reason: 'clear', sessionId: 'test-session', resume: { id: 'test-session' } })
  await clock.advance(6000)
  expect(calls).toBe(1)
  expect(await ui.find({ type: 'Text', text: /running current model · 11s/ })).toBeDefined()
  await ui.unmount()
})

test('thinking rows keep activity colour and omit unknown segments on both surfaces', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'test-session' }))
  const now = 1800000000
  const rows = ['recent', 'missing', 'long', 'stuck', 'command', 'tool', 'done'].map((kind) => ({
    session_id: kind, parent_id: 'test-session', host: 'Claude', title: kind,
    state: kind === 'done' ? 'done' : 'running', section: kind === 'done' ? 'RECENT' : 'ACTIVE',
    started_at: now - 800, ended_at: kind === 'done' ? now : null, stuck: kind === 'stuck',
    last_activity_at: kind === 'missing' ? null : now - (kind === 'stuck' ? 720 : kind === 'long' ? 599 : 12),
    current: kind === 'command' ? 'pytest' : null, waiting_on: kind === 'tool' ? 'tool' : null,
    current_since: null, harness: 'codex', model: 'sol', tokens: { in: null, out: null }, problems: []
  }))
  on('state.get', { key: 'feed' }, () => ({ value: { version: 1, value: {
    shape: 'feed-7', value: { snapshot: { type: 'snapshot', now, rows, limits: [], corrupt: [] }, error: false, tick: 0 }
  } } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({
      plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} }
    })
    for (const activity of ['thinking · last activity 12s ago', 'thinking', 'thinking · last activity 9m 59s ago',
      'running pytest', 'waiting on tool']) {
      const segment = await ui.find({ type: 'Text', text: activity })
      expect(segment?.props.color).toBe('claude')
      expect(segment?.props.dimColor).toBe(false)
    }
    expect((await ui.find({ type: 'Text', text: 'stuck · no activity 12m · thinking · last activity 12m ago' }))
      ?.props.color).toBe('error')
    for (const kind of ['recent', 'missing', 'long', 'stuck', 'command', 'tool']) {
      const row = await ui.find({ key: kind })
      expect(row?.text).toContain('codex · sol')
      expect(row?.text).not.toContain('—')
      expect(row?.text).not.toContain('tok')
      expect(row?.text).not.toContain('Activity unavailable')
    }
    const metadata = await ui.find({ type: 'Text', text: ' · codex · sol' })
    expect(metadata?.props.dimColor).toBe(true)
    expect(metadata?.props.color).toBeUndefined()
    expect((await ui.find({ key: 'done' }))?.text).toContain('— new')
    await ui.unmount()
  }
})

test('tabs, bounded widgets, sparkline spacing, timeline intervals and surface icons', async ($, on) => {
  mock.store(on)
  on('session.id', () => ({ value: 'test-session' }))
  const clock = mock.clock(on)
  const now = 1800000000
  const states = ['running', 'done', 'failed', 'running', 'stopped', 'queued', 'unknown', 'done', 'done', 'done']
  const rows = states.map((state, i) => ({
    session_id: `lane${i}`,
    parent_id: 'p',
    host: 'Claude',
    owner_label: 'Fleet',
    title: `Lane ${i} <&`,
    state,
    section: state === 'running' ? 'ACTIVE' : state === 'done' ? 'RECENT' : 'NEEDS ATTENTION',
    failed: state === 'failed',
    stuck: i === 3,
    attempts: i === 0 ? 2 : 1,
    started_at: now - (i + 1) * 100,
    ended_at: state === 'running' ? null : now - 10,
    current: 'pytest tests/',
    current_since: now - 1200,
    waiting_on: 'command',
    tokens: { in: 100, cached: 10, out: 20, fresh: 90, new: 110 },
    problems: []
  }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({
    value: {
      exitCode: 0,
      stdout: JSON.stringify({ type: 'snapshot', limits: [], now, rows, corrupt: [] }),
      stderr: '',
      isStdoutTruncated: false,
      isStderrTruncated: false
    }
  }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({
      plugin: 'iorlas-delegate',
      component: 'Pane',
      requestId: 'delegate',
      surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} }
    })
    expect((await ui.find({ key: 'tab:Sessions' }))?.props.plain).not.toBe(true)
    expect((await ui.findAll({ type: 'Box' })).some((box) => box.props.mono === true)).toBe(false)
    expect(await ui.find({ type: 'Text', text: 'Click a session to inspect' })).toBeDefined()
    expect((await ui.find({ type: 'Text', text: /^Sessions$/ }))?.props.weight).toBe('semibold')
    expect((await ui.find({ type: 'Text', text: /^Sessions$/ }))?.props.color).toBe('claude')
    const glyphs = surface === 'desktop' ? ['⏳', '✅', '❌', '⚠️', '⏸', '🕓', '❓'] : ['…', '✓', '×', '!', 'Ⅱ', '◷', '?']
    const texts = (await ui.findAll({ type: 'Text' })).map((element) => element.text)
    for (const text of glyphs) expect(texts).toContain(text)
    expect((await ui.find({ type: 'Text', text: /running pytest tests\/ · 20m/ }))?.props.dimColor).toBe(false)
    if (surface === 'desktop') {
      const widget = (await ui.find({ type: 'Svg' }))!
      expect(widget.props.height).toBe(130)
      const source = String(widget.props.source)
      expect(source).toContain('New tokens · shown')
      expect(source).not.toContain('sample')
      const labelY = Number(/y="(\d+)" font-size="12">Session starts/.exec(source)![1])
      const barsY = [...source.matchAll(/<rect x="[\d.]+" y="([\d.]+)" width="18"/g)].map((m) => Number(m[1]))
      expect(barsY.length).toBe(24)
      expect(source).toContain('stroke="#88888844"')
      expect(source).toContain('fill="#7a5cff44"')
      expect(Math.min(...barsY)).toBeGreaterThan(labelY + 10)
    } else expect(await ui.find({ type: 'Svg' })).toBeUndefined()
    await ui.press({ key: 'tab:Timeline' })
    expect(await ui.find({ key: 'lane0' })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: 'Click a session to inspect' })).toBeUndefined()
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
  mock.store(on)
  on('session.id', () => ({ value: 'test-session' }))
  const clock = mock.clock(on)
  let brokenTimeline = false
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({
    value: {
      exitCode: 0,
      stdout: JSON.stringify({
        type: 'snapshot', limits: [],
        now: 1000,
        corrupt: [],
        rows: [
          {
            session_id: 'broken',
            parent_id: 'p',
            state: 'running',
            section: 'ACTIVE',
            title: brokenTimeline ? {} : 'Task',
            tokens: null,
            started_at: 100
          }
        ]
      }),
      stderr: '',
      isStdoutTruncated: false,
      isStderrTruncated: false
    }
  }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({
    plugin: 'iorlas-delegate',
    component: 'Pane',
    requestId: 'delegate',
    surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} }
  })
  for (const text of ['Widgets unavailable', 'Sessions unavailable'])
    expect((await ui.find({ type: 'Text', text }))?.props.color).toBe('error')
  await ui.press({ key: 'tab:Timeline' })
  expect(await ui.find({ type: 'Text', text: 'Timeline unavailable' })).toBeDefined()
  brokenTimeline = true
  await clock.advance(3000)
  expect((await ui.find({ type: 'Text', text: 'Timeline unavailable' }))?.props.color).toBe('error')
  expect(await ui.find({ key: 'tab:Sessions' })).toBeDefined()
  await ui.unmount()
})

test('stored inspections hydrate; clicked stuck stays in needs you and seen failures appear under Earlier', async ($, on) => {
  const now = 1800000000
  const rows = ['failed', 'stuck', 'rejected'].map((kind, i) => ({
    session_id: kind,
    parent_id: 'test-session',
    owner_label: 'test-session',
    host: 'Claude',
    title: kind,
    state: kind === 'stuck' ? 'running' : kind === 'rejected' ? 'done' : 'failed',
    section: 'NEEDS ATTENTION',
    failed: kind === 'failed',
    stuck: kind === 'stuck',
    started_at: now - 800,
    ended_at: kind === 'stuck' ? null : now - i,
    updated_at: now,
    tokens: { in: 100, out: 20, fresh: 100, new: 120 },
    harness: 'codex',
    model: 'sol',
    problems: [],
    verification_text: kind === 'rejected' ? 'rejected' : ''
  }))
  mock.store(on, { 'pane-seen': { [attentionKey(rows[0] as import('../types').Row)]: true } })
  mock.clock(on)
  on('session.id', () => ({ value: 'test-session' }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({
    value: {
      exitCode: 0,
      stdout: JSON.stringify({ type: 'snapshot', limits: [], now, rows, corrupt: [] }),
      stderr: '',
      isStdoutTruncated: false,
      isStderrTruncated: false
    }
  }))
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({
      plugin: 'iorlas-delegate',
      component: 'Pane',
      requestId: 'delegate',
      surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 30, placement: 'dock', scroll: { offset: 0, bodyRows: 4 }, view: {} }
    })
    expect((await ui.find({ key: 'group:["Claude","test-session"]' }))?.text).toContain(
      surface === 'desktop' ? 'This session · 2 need you' : 'This session · 1 need you'
    )
    if (surface === 'desktop') {
      await ui.press({ key: 'stuck' })
      await ui.press({ key: 'rejected' })
      await ui.press({ key: 'close:rejected' })
    }
    expect(await ui.find({ type: 'Text', text: 'NEEDS YOU · 1' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'EARLIER · 2' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /COMPLETED/ })).toBeUndefined()
    const final = (await ui.find({ key: 'rejected' }))!
    expect(final.text).toContain('took 13m 18s')
    expect(final.text).toContain('codex · sol · 120 new')
    expect((await ui.findAll({ type: 'Box' })).some((box) => box.props.paddingY === 'xs')).toBe(true)
    // Native card rows grow around both lines; no fixed-height list clips the last row.
    expect((await ui.findAll({ type: 'Box' })).some((box) => box.props.height != null)).toBe(false)
    await ui.unmount()
  }
})

test('quiet current-session history opens newest five, other history folds and users can toggle', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'test-session' }))
  const now = 1800000000
  const rows = Array.from({ length: 7 }, (_, i) => ({
    session_id: `quiet${i}`,
    parent_id: i === 6 ? 'archive' : 'test-session',
    host: 'Claude',
    owner_label: 'Archive',
    title: `Quiet ${i}`,
    state: 'done',
    section: 'RECENT',
    ended_at: now - 60 - i,
    tokens: {},
    problems: []
  }))
  const snapshot = { type: 'snapshot', limits: [], now, rows, corrupt: [] }
  on('state.get', { key: 'feed' }, () => ({
    value: { value: { shape: 'feed-7', value: { snapshot, error: false, tick: 0 } }, version: 1 }
  }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({
      plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} }
    })
    const current = 'group:["Claude","test-session"]'
    const archive = 'group:["Claude","archive"]'
    expect((await ui.find({ key: current }))?.text).toContain('▾ This session')
    expect((await ui.find({ key: archive }))?.text).toContain('▸ Archive')
    for (let i = 0; i < 5; i++) expect(await ui.find({ key: `quiet${i}` })).toBeDefined()
    expect(!!(await ui.find({ key: 'quiet5' }))).toBe(surface === 'terminal')
    expect(await ui.find({ key: 'quiet6' })).toBeUndefined()
    const calm = await ui.find({ type: 'Text', text: 'All quiet · last session finished 1m ago' })
    expect(calm?.props.dimColor).toBe(true)
    await ui.press({ key: current })
    expect(await ui.find({ key: 'quiet0' })).toBeUndefined()
    await ui.press({ key: current })
    if (surface === 'desktop') await ui.press({ key: 'older:["Claude","test-session"]' })
    expect(await ui.find({ key: 'quiet5' })).toBeDefined()
    await ui.press({ key: current })
    expect(await ui.find({ key: 'quiet0' })).toBeUndefined()
    await ui.press({ key: current })
    await ui.press({ key: archive })
    await ui.press({ key: 'quiet6' })
    expect(await ui.find({ key: 'close:quiet6' })).toBeDefined()
    await ui.press({ key: 'close:quiet6' })
    await ui.press({ key: archive })
    await ui.unmount()
  }
})

test('quiet summary waits for a nonempty loaded snapshot and zero working and attention', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'test-session' }))
  let snapshot = null
  on('state.get', { key: 'feed' }, () => ({
    value: { value: { shape: 'feed-7', value: { snapshot, error: false, tick: 0 } }, version: 1 }
  }))
  const mount = () => $.ui.mount({
    plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'terminal',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} }
  })
  let ui = await mount()
  expect(await ui.find({ type: 'Text', text: /Loading Delegate/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /All quiet/ })).toBeUndefined()
  for (const kind of ['empty', 'running', 'queued', 'launching', 'verifying', 'attention', 'quiet', 'unknown-end']) {
    const rows = kind === 'empty' ? [] : [{
      session_id: 'row', parent_id: 'p', title: 'Row', tokens: {}, problems: [],
      state: ['running', 'queued', 'launching', 'verifying'].includes(kind) ? kind : 'done',
      section: kind === 'attention' ? 'NEEDS ATTENTION' : kind === 'quiet' || kind === 'unknown-end' ? 'RECENT' : 'ACTIVE',
      ended_at: kind === 'unknown-end' ? null : 940
    }]
    snapshot = { type: 'snapshot', limits: [], now: 1000, rows, corrupt: [] }
    await ui.unmount()
    ui = await mount()
    expect(!!(await ui.find({ type: 'Text', text: /All quiet/ }))).toBe(kind === 'quiet' || kind === 'unknown-end')
    if (kind === 'quiet') expect(await ui.find({ type: 'Text', text: 'All quiet · last session finished 1m ago' })).toBeDefined()
    if (kind === 'unknown-end') expect(await ui.find({ type: 'Text', text: 'All quiet' })).toBeDefined()
  }
  await ui.unmount()
})

test('older feed and view shapes never render their stale snapshot or navigation', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'test-session' }))
  on('state.get', { key: 'feed' }, () => ({ value: { version: 1, value: {
    shape: 'feed-5', value: {
      snapshot: { type: 'snapshot', limits: [], now: 1000, corrupt: [], rows: [{ session_id: 'stale', title: 'OLD Needs you 15' }] },
      error: true, tick: 0
    }
  } } }))
  on('state.get', { key: 'view' }, () => ({ value: { version: 1, value: {
    shape: 'view-2', value: { groups: { stale: false }, older: { stale: true }, selected: 'stale', tab: 'Timeline' }
  } } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({
      plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} }
    })
    expect(await ui.find({ type: 'Text', text: /Loading Delegate/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /OLD Needs you 15|Updates unavailable|All quiet/ })).toBeUndefined()
    expect((await ui.find({ type: 'Text', text: /^Sessions$/ }))?.props.weight).toBe('semibold')
    expect(await ui.find({ type: 'Text', text: 'Widgets unavailable' })).toBeUndefined()
    await ui.unmount()
  }
})

test('real snapshot keeps four failed runs visible, shows red old Codex and new tokens on both surfaces', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: fixture.rows[0].parent_id }))
  on('state.get', { key: 'feed' }, () => ({
    value: { value: { shape: 'feed-7', value: { snapshot: fixture, error: false, tick: 0 } }, version: 1 }
  }))
  const failed = fixture.rows.filter((r) => r.state === 'failed')
  expect(failed.length).toBe(4)
  const target = fixture.rows.find((r) => r.session_id.startsWith('fc22958d'))!
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({
      plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock', scroll: { offset: 0, bodyRows: 20 }, view: {} }
    })
    expect(await ui.find({ type: 'Text', text: 'NEEDS YOU · 4' })).toBeDefined()
    for (const row of failed) expect(await ui.find({ key: row.session_id })).toBeDefined()
    if (surface === 'desktop') {
      const source = String((await ui.find({ type: 'Svg' }))!.props.source)
      expect(source).toContain('stroke="#c4453c"')
      expect(source).toContain('10h old')
      expect(source).toContain('>76%</text>')
      expect(source).toContain('fill="#b77b16" opacity="1">4')
      await ui.press({ key: `older:${JSON.stringify([target.host, target.parent_id])}` })
    }
    expect((await ui.find({ key: target.session_id }))?.text).toContain('171.7k new')
    expect(await ui.find({ type: 'Text', text: /COMPLETED/ })).toBeUndefined()
    await ui.unmount()
  }
})
