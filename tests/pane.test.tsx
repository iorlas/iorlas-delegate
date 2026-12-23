import { mountPane } from './pane-ui'
import fixture from './fixtures/pane'
import { expect, mock, test } from 'claude-code/testing'
import type { Snapshot } from '../types'

test('poll passes persisted visit and acknowledgement; failure is blind and freezes row elapsed', { timeoutMs: 15000 }, async ($, on) => {
  const visit = { since: -5000, last: 0 }
  mock.store(on, { 'pane-visit': visit, 'pane-ack': { inspected: true } })
  const clock = mock.clock(on)
  on('session.id', () => ({ value: 'fresh' }))
  on('ui.panes', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'fresh' }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.close', () => ({ value: undefined }))
  on('process.hookEnv', () => ({ value: {} }))
  on('session.usage', () => ({ value: { context: { percent: 88 }, cost: { usd: 3.4 }, rateLimits: [
    { kind: 'five_hour', percentUsed: 25, resetsAt: '2026-12-20T12:00:00Z' },
    { kind: 'seven_day', percentUsed: 30, resetsAt: '2026-12-24T12:00:00Z' },
    { kind: 'spend_limit', percentUsed: 0 }
  ] } }))
  let fail = false
  let calls = 0
  const running = { ...fixture.rows[0], session_id: 'running', state: 'running', section: 'Working',
    started_at: fixture.now - 120, ended_at: null, alert: { level: 'good', why: null }, delivered: true }
  on('process.run', (_, e) => {
    calls++
    expect(e.argv).toContain('--usage')
    expect(e.argv).toContain('88:')
    expect(e.argv).toContain('--since')
    expect(e.argv).toContain('--ack')
    expect(e.argv).toContain('inspected')
    expect(e.argv).toContain(`claude:five_hour:25:${Date.parse('2026-12-20T12:00:00Z') / 1000}`)
    expect(e.argv).toContain(`claude:seven_day:30:${Date.parse('2026-12-24T12:00:00Z') / 1000}`)
    expect(e.argv.some((v) => v.includes('spend_limit'))).toBe(false)
    return { value: { exitCode: fail ? 1 : 0, stdout: JSON.stringify({ ...fixture, rows: [running] }),
      stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  await clock.advance(1000)
  fail = true
  await clock.advance(2000)
  if (!(await ui.find({ type: 'Text', text: /⚪ No fresh data · as of/ }))) throw Error('/⚪ No fresh data · as of/ })')
  const frozen = (await ui.find({ key: 'running' }))?.text
  await clock.advance(5000)
  expect((await ui.find({ key: 'running' }))?.text).toBe(frozen)
  await $.session.end({ reason: 'clear', sessionId: 'fresh', resume: { id: 'fresh' } })
  const stopped = calls
  await clock.advance(6000)
  expect(calls).toBe(stopped)
  await ui.unmount()
})

test('a failed native usage call still refreshes workers and omits session figures', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: fixture.rows[0].parent_id! }))
  on('ui.panes', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'owner' }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.usage', () => { throw Error('usage unavailable') })
  on('process.hookEnv', () => ({ value: {} }))
  let calls = 0
  on('process.run', (_, e) => {
    calls++
    expect(e.argv.includes('--usage')).toBe(false)
    return { value: { exitCode: 0, stdout: JSON.stringify({ ...fixture, session_usage: {} }),
      stderr: '', isStdoutTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  expect(calls).toBe(1)
  expect(await ui.find({ key: 'sessions' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: / · ctx / })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /~\$/ })).toBeUndefined()
  await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
  await ui.unmount()
})

test('verdict uses the feed headline verbatim', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'owner' }))
  let headline = ''
  const row = { ...fixture.rows[0], section: 'Needs you', state: 'failed', failed: true, stop_requested: false }
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12', value: {
    snapshot: { ...fixture, rows: [row], verdict: { level: 'problem', headline, reasons: [] },
      activity: { ...fixture.activity, lanes: [] } }, error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    for (const [text, expected] of [
      ['Worker needs attention', 'Worker needs attention'],
      ['1 failed start · inspect result', '1 failed start · inspect result'],
      ['11 failed starts in history', '11 failed starts in history']
    ]) {
      headline = text
      const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
        props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
          scroll: { offset: 0, bodyRows: 20 }, view: {} } })
      expect(await ui.find({ type: 'Text', text: `${surface === 'desktop' ? '🔴' : '✕'} ${expected}` })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /0 needs review/ })).toBeUndefined()
      await ui.unmount()
    }
  }
})

test('reader refreshes running sessions, keeps last good data on truncation, and stops polling after finish', async ($, on) => {
  mock.store(on)
  on('session.id', () => ({ value: 'owner' }))
  const clock = mock.clock(on)
  on('ui.panes', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'owner' }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('session.usage', () => ({ value: { rateLimits: [] } }))
  let finished = false, truncated = false, calls = 0
  const row = { ...fixture.rows[0], session_id: 'reader-row', section: 'Working', state: 'running',
    alert: { level: 'good', why: null }, failed: false, stop_requested: false }
  on('process.run', (_, e) => {
    const tail = e.argv.includes('tail')
    if (tail) calls++
    const payload = tail ? { prompt: { text: 'Recorded prompt', next: null }, answer: { text: finished ? 'Final answer' : '', next: null },
      items: [{ id: 'command', kind: 'command', text: 'pytest -q', at: fixture.now, cut: false }], earlier: null } :
      { ...fixture, rows: [{ ...row, state: finished ? 'done' : 'running' }] }
    return { value: { exitCode: 0, stdout: tail && truncated ? '{torn' : JSON.stringify(payload), stderr: '',
      isStdoutTruncated: tail && truncated } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  await ui.press({ key: 'reader-row' })
  expect(calls).toBe(1)
  expect((await ui.find({ key: 'reader:prompt' }))?.text).toBe('Recorded prompt')
  truncated = true
  await clock.advance(3000)
  expect(calls).toBe(2)
  expect((await ui.find({ key: 'reader:prompt' }))?.text).toBe('Recorded prompt')
  expect(await ui.find({ key: 'timeline:command' })).toBeDefined()
  truncated = false
  finished = true
  await clock.advance(3000)
  expect(calls).toBe(3)
  expect((await ui.find({ key: 'reader:answer' }))?.text).toBe('Final answer')
  await clock.advance(6000)
  expect(calls).toBe(3)
  await ui.press({ key: 'reader-row' })
  expect(await ui.find({ key: 'detail:reader-row' })).toBeUndefined()
  await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
  await ui.unmount()
})

test('rings with data lead, reset captions are always present, and no-data clicks stay empty', async ($, on) => {
  mock.store(on)
  on('session.id', () => ({ value: 'owner' }))
  mock.clock(on)
  let verdict = fixture.verdict
  const limit = fixture.limits[0]
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12', value: {
    snapshot: { ...fixture, rows: [], verdict, licences: ['empty', 'safe', 'risk', 'stale', 'unused'].map((source) =>
      ({ ...fixture.licences[0], source, name: source, detail: source + ' detail' })), limits: [
      { ...limit, source: 'safe', name: 'Short window', used_pct: 80, projected_pct: 90, fresh: true },
      { ...limit, source: 'safe', name: 'Long window', used_pct: 40, projected_pct: 45, fresh: true },
      { ...limit, source: 'stale', used_pct: 90, projected_pct: 120, fresh: false },
      { ...limit, source: 'risk', used_pct: 60, projected_pct: 110, fresh: true }] }, error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    const slots = (await ui.findAll({ type: 'Box' })).filter((b) => String(b.key).startsWith('limit-slot:'))
    expect(slots.map((b) => b.key)).toEqual(['limit-slot:safe', 'limit-slot:risk', 'limit-slot:empty', 'limit-slot:stale', 'limit-slot:unused'])
    expect(slots[0].text).not.toContain('runs out')
    expect(slots[1].text).toContain('runs out')
    expect((await ui.find({ key: 'limit-caption:empty' }))?.children[0].props.color).toBe('subtle')
    expect((await ui.find({ key: 'limit-caption:stale' }))?.text).toBe('no data')
    expect((await ui.find({ key: 'limit-caption:safe' }))?.text).toMatch(/^resets /)
    expect((await ui.find({ key: 'limit-caption:risk' }))?.children[0].props.color).toBe('error')
    expect(slots.every((slot) => slot.props.width === 0 && slot.props.flexGrow === 1 && slot.props.minHeight === slots[0].props.minHeight)).toBe(true)
    expect(slots[3].text).not.toContain('runs out')
    if (surface === 'desktop') {
      const rings = (await ui.findAll({ type: 'Svg' })).filter((s) => Number(s.props.width) === 36)
      expect(rings.length).toBe(5)
      expect(rings.some((r) => r.props.alt === 'safe 80%')).toBe(true)
      expect(rings.filter((r) => String(r.props.source).includes('>–</text>')).length).toBe(3)
    }
    await ui.press({ key: 'licence:stale' })
    expect(await ui.find({ type: 'Text', text: 'stale detail' })).toBeUndefined()
    await ui.press({ key: 'licence:empty' })
    expect(await ui.find({ type: 'Text', text: 'empty detail' })).toBeUndefined()
    await ui.press({ key: 'licence:safe' })
    expect(await ui.find({ type: 'Text', text: 'safe detail' })).toBeDefined()
    await ui.unmount()
  }
  for (const level of ['clear', 'working'] as const) {
    verdict = { level, headline: level === 'clear' ? 'Idle' : '1 working', reasons: [] }
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    expect(await ui.find({ key: 'verdict' })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /Idle|1 working/ })).toBeUndefined()
    await ui.unmount()
  }
})

test('an older failed row stays visible while reading and is acknowledged only when closed', async ($, on) => {
  mock.store(on)
  on('session.id', () => ({ value: 'owner' }))
  mock.clock(on)
  on('ui.panes', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'owner' }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('session.usage', () => ({ value: { rateLimits: [] } }))
  const failed = { ...fixture.rows[0], session_id: 'old-failure', state: 'failed', failed: true,
    stop_requested: false, ended_at: fixture.now - 10000 }
  let acknowledged = false
  on('process.run', (_, e) => {
    if (e.argv.includes('tail')) return { value: { exitCode: 0, stdout: JSON.stringify({
      prompt: { text: 'Inspect this older failure', next: null }, answer: { text: 'Failed result', next: null }, items: [], earlier: null
    }), stderr: '', isStdoutTruncated: false } }
    acknowledged = e.argv[e.argv.indexOf('--ack') + 1].includes('old-failure')
    const ended = Array.from({ length: 12 }, (_, i) => ({ ...failed, session_id: `newer-${i}`, state: 'done',
      failed: false, section: 'Since you left', ended_at: fixture.now - i }))
    return { value: { exitCode: 0, stdout: JSON.stringify({ ...fixture,
      rows: [...ended, { ...failed, section: acknowledged ? 'Earlier' : 'Needs you' }] }), stderr: '', isStdoutTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  await ui.press({ key: 'old-failure' })
  expect(acknowledged).toBe(false)
  expect((await ui.find({ key: 'reader:prompt' }))?.text).toBe('Inspect this older failure')
  expect(await ui.find({ key: 'old-failure' })).toBeDefined()
  await ui.press({ key: 'old-failure' })
  expect(acknowledged).toBe(true)
  expect(await ui.find({ key: 'detail:old-failure' })).toBeUndefined()
  expect(await ui.find({ key: 'old-failure' })).toBeUndefined()
  await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
  await ui.unmount()
})

for (const surface of ['desktop', 'terminal'] as const) {
  test(`first section carries context colour, omits cost, and hides unknown or stale usage (${surface})`, async ($, on) => {
    mock.store(on)
    mock.clock(on)
    on('session.id', () => ({ value: 'owner' }))
    let usage: Snapshot['session_usage'], stale = false, rows = fixture.rows
    on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
      value: { snapshot: { ...fixture, rows, session_usage: usage }, error: stale, tick: 0 } }, version: 1 } }))
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    for (const [state, section, name] of [['running', 'Working', 'Running'], ['failed', 'Needs you', 'Needs you'], ['done', 'Earlier', 'Finished']] as const) {
      rows = [{ ...fixture.rows[0], state, section }]
      for (const [percent, color] of [[62, 'muted'], [70, 'warning'], [85, 'error'], [0, 'muted']] as const) {
        usage = { context_percent: percent, context_color: color, cost_usd: 3.4 }
        await ui.redraw()
        const context = await ui.find({ key: 'chat-context' })
        expect(context?.text).toBe(`this chat ${percent}% full`)
        expect(context?.children[0].props.color).toBe(color === 'muted' ? 'subtle' : color)
        const heading = await ui.find({ key: `section:${name}` })
        expect(heading?.text).toContain(context?.text)
        expect(heading?.props.paddingTop).toBe(1)
        expect(heading?.props.flexDirection).toBe('row')
        expect(heading?.children[0].props.flexGrow).toBe(1)
        expect((await ui.findAll({ key: 'chat-context' })).length).toBe(1)
      }
    }
    expect(await ui.find({ key: 'session-header' })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /This session|~\$|🏠|⌂/ })).toBeUndefined()
    for (const sample of [undefined, {}, { context_percent: null }, { cost_usd: 0 }]) {
      usage = sample
      await ui.redraw()
      expect(await ui.find({ key: 'chat-context' })).toBeUndefined()
    }
    stale = true
    usage = { context_percent: 85, context_color: 'error' }
    await ui.redraw()
    expect(await ui.find({ key: 'chat-context' })).toBeUndefined()
    expect((await ui.find({ key: 'pane-layout' }))?.props.paddingX).toBe(1)
    await ui.unmount()
  })

  test(`expired snapshot uses its blind headline without a failed refresh (${surface})`, async ($, on) => {
    mock.store(on)
    mock.clock(on, { now: (fixture.expires_at + 1) * 1000 })
    on('session.id', () => ({ value: 'owner' }))
    on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
      value: { snapshot: fixture, error: false, tick: fixture.now } }, version: 1 } }))
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    const prefix = surface === 'desktop' ? '⚪' : '○'
    expect(await ui.find({ type: 'Text', text: `${prefix} ${fixture.blind.headline}` })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: new RegExp(fixture.verdict.headline.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) })).toBeUndefined()
    expect(await ui.find({ key: 'chat-context' })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /this chat |~\$/ })).toBeUndefined()
    expect((await ui.findAll({ type: 'Svg' })).filter((s) => Number(s.props.width) === 36)
      .every((s) => String(s.props.source).includes('>–</text>'))).toBe(true)
    await ui.unmount()
  })

  test(`first failed refresh is blind and recovers on the next poll (${surface})`, async ($, on) => {
    mock.store(on)
    const clock = mock.clock(on)
    on('session.id', () => ({ value: 'owner' }))
    on('ui.panes', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
    on('session.end', () => ({ sessionId: 'owner' }))
    on('command.register', () => ({ value: { command: 'delegate-pane' } }))
    on('ui.open', () => ({ value: { isPlaced: true } }))
    on('process.hookEnv', () => ({ value: {} }))
    on('session.usage', () => ({ value: { rateLimits: [] } }))
    let fail = true, calls = 0
    on('process.run', (_, e) => {
      calls++
      expect(e.argv[e.argv.indexOf('--since') + 1]).toBe('-86400')
      return { value: { exitCode: fail ? 1 : 0, stdout: fail ? '' : JSON.stringify(fixture), stderr: '', isStdoutTruncated: false } }
    })
    await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    expect(calls).toBe(1)
    expect(await ui.find({ type: 'Text', text: /^Loading Delegate/ })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /No fresh data · as of/ })).toBeDefined()
    expect(await ui.find({ key: 'chat-context' })).toBeUndefined()
    fail = false
    await clock.advance(3000)
    expect(calls).toBe(2)
    expect(await ui.find({ type: 'Text', text: /No fresh data · as of/ })).toBeUndefined()
    expect(await ui.find({ key: fixture.rows[0].session_id })).toBeDefined()
    await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
    await ui.unmount()
  })

  test(`a visit resumes before thirty minutes and starts from the previous last visit at thirty minutes (${surface})`, async ($, on) => {
    mock.store(on, { 'pane-visit': { since: -5000, last: 0 } })
    const clock = mock.clock(on, { now: 1799000 })
    on('session.id', () => ({ value: 'owner' }))
    on('ui.panes', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
    on('session.end', () => ({ sessionId: 'owner' }))
    on('command.register', () => ({ value: { command: 'delegate-pane' } }))
    on('ui.open', () => ({ value: { isPlaced: true } }))
    on('ui.close', () => ({ value: undefined }))
    on('process.hookEnv', () => ({ value: {} }))
    on('session.usage', () => ({ value: { rateLimits: [] } }))
    const boundaries: string[] = []
    on('process.run', (_, e) => {
      boundaries.push(e.argv[e.argv.indexOf('--since') + 1])
      return { value: { exitCode: 0, stdout: JSON.stringify(fixture), stderr: '', isStdoutTruncated: false } }
    })
    await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
    for (const [index, since] of [[0, -5000], [1, 1799], [2, 1799]]) {
      if (index) await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
      const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
        props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
          scroll: { offset: 0, bodyRows: 20 }, view: {} } })
      expect(boundaries[index]).toBe(String(since))
      await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
      await ui.unmount()
      if (index < 2) await clock.advance(index === 0 ? 1800000 : 1799000)
    }
    expect(boundaries).toEqual(['-5000', '1799', '1799'])
  })
}

test('other owners remain visible on running and finished rows without groups or an extra column', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'owner-current' }))
  const base = fixture.rows[0]
  const rows = [
    { ...base, session_id: 'own-running', parent_id: 'owner-current', state: 'running', section: 'Working', owner_label: 'Current project' },
    { ...base, session_id: 'other-running', parent_id: 'owner-other', state: 'running', section: 'Working', owner_label: 'Other project' },
    { ...base, session_id: 'other-done', parent_id: '12345678-rest', state: 'done', section: 'Earlier', failed: false, owner_label: '' }
  ]
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
    value: { snapshot: { ...fixture, rows }, error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    expect(await ui.find({ key: 'own-running' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /^\[Current/ })).toBeUndefined()
    for (const [id, label] of [['other-running', '[Other pr] '], ['other-done', '[12345678] ']]) {
      const owner = (await ui.findAll({ type: 'Text' })).find((t) => t.text === label)
      expect(owner?.text).toBe(label)
      expect(owner?.props.color).toBe('subtle')
      const row = await ui.find({ key: `row:${id}` })
      expect(row?.children.length).toBe(5)
      expect(row?.children[1].props.width).toBe(0)
      expect(row?.children[3].props.width).toBe(6)
      expect((await ui.find({ key: id }))?.text.indexOf(label)).toBeLessThan((await ui.find({ key: id }))?.text.indexOf(base.title))
    }
    expect((await ui.findAll({ type: 'Button' })).some((b) => String(b.key).startsWith('group:'))).toBe(false)
    await ui.unmount()
  }
})

test('verdict reasons expand without repeating the headline and open the selected reader', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'owner' }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: JSON.stringify({
    prompt: { text: 'Prompt for the selected reason', next: null }, answer: { text: 'Result', next: null }, items: [], earlier: null
  }), stderr: '', isStdoutTruncated: false } }))
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
    value: { snapshot: fixture, error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    expect(await ui.find({ key: 'reason:0' })).toBeUndefined()
    expect((await ui.find({ key: 'reasons' }))?.text).toBe(`▸ ${fixture.verdict.reasons.length} more`)
    await ui.press({ key: 'reasons' })
    for (const [i, reason] of fixture.verdict.reasons.entries())
      expect((await ui.find({ key: `reason:${i}` }))?.text).toBe(reason.text)
    expect((await ui.findAll({ type: 'Text' })).filter((t) => t.text.endsWith(fixture.verdict.headline)).length).toBe(1)
    await ui.press({ key: 'reason:0' })
    expect((await ui.find({ key: 'reader:prompt' }))?.text).toBe('Prompt for the selected reason')
    await ui.press({ key: fixture.verdict.reasons[0].session_id! })
    expect(await ui.find({ key: `detail:${fixture.verdict.reasons[0].session_id}` })).toBeUndefined()
    await ui.press({ key: 'reasons' })
    expect(await ui.find({ key: 'reason:0' })).toBeUndefined()
    await ui.unmount()
  }
})

test('unchanged timer ticks and reader polls write no pane state or redraw; real display changes still publish', async ($, on) => {
  const clock = mock.clock(on)
  let draws = 0, writes = 0, visits = 0, polls = 0, tails = 0, cost = 3.4, context = 62, command = 'pytest -q'
  // The pane calls session.id once per render, and nowhere in its timer/poll path.
  on('session.id', () => { draws++; return { value: 'owner' } })
  on('state.set', { plugin: 'iorlas-delegate' }, (_, e, next) => { writes++; return next(e) })
  const store = new Map<string, unknown>()
  on('store.get', (_, e) => ({ value: store.get(e.key) }))
  on('store.set', (_, e) => { if (e.key === 'pane-visit') visits++; store.set(e.key, e.value); return { value: undefined } })
  on('ui.panes', () => ({ value: [] }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'owner' }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.usage', () => ({ value: { rateLimits: [] } }))
  on('process.hookEnv', () => ({ value: {} }))
  const row = { ...fixture.rows[0], session_id: 'steady', state: 'running', section: 'Working',
    started_at: fixture.now - 30000, ended_at: null, failed: false, stop_requested: false,
    alert: { level: 'good', why: null } }
  on('process.run', (_, e) => {
    const tail = e.argv.includes('tail')
    if (tail) tails++
    else polls++
    // Sampling timestamps/ages change in real feeds even when the display doesn't.
    const seconds = (polls - 1) * 3
    const payload = tail ? { prompt: { text: 'Initial prompt', next: null }, answer: { text: '', next: null },
      items: [{ id: 'latest', at: fixture.now, kind: 'command', text: command, cut: false }], earlier: null } :
      { ...fixture, now: fixture.now + seconds, expires_at: fixture.now + seconds + 15, rows: [row],
        session_usage: { context_percent: context, context_color: 'muted', cost_usd: cost },
        limits: fixture.limits.map((p) => ({ ...p, age: p.age + seconds })) }
    return { value: { exitCode: 0, stdout: JSON.stringify(payload), stderr: '', isStdoutTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 12, bodyRows: 10 }, view: {} } })
  await ui.press({ key: 'steady' })
  expect(await ui.find({ key: 'timeline:latest' })).toBeDefined()
  expect(draws).toBeGreaterThan(0)
  expect(writes).toBeGreaterThan(0)
  expect(visits).toBe(1)
  const baseline = { draws, writes, visits, polls, tails }
  await clock.advance(60000)
  await ui.drawn()
  expect(polls).toBe(baseline.polls + 20)
  expect(tails).toBe(baseline.tails + 20)
  expect(writes).toBe(baseline.writes)
  expect(draws).toBe(baseline.draws)
  expect(visits).toBe(baseline.visits + 20)
  const beforeDraw = visits
  await ui.redraw()
  expect(visits).toBe(beforeDraw)
  expect((await ui.find({ key: 'chat-context' }))?.text).toBe('this chat 62% full')
  expect(await ui.find({ type: 'Text', text: /No fresh data/ })).toBeUndefined()
  expect(draws).toBe(baseline.draws + 1)
  cost = 4.5
  await clock.advance(3000)
  expect(writes).toBe(baseline.writes)
  expect(draws).toBe(baseline.draws + 1)
  context = 70
  command = 'pytest tests/test_feed.py -q'
  await clock.advance(3000)
  expect((await ui.find({ key: 'chat-context' }))?.text).toBe('this chat 70% full')
  expect((await ui.find({ key: 'timeline:latest' }))?.text).toContain(command)
  expect(writes).toBeGreaterThan(baseline.writes)
  expect(draws).toBeGreaterThan(baseline.draws + 1)
  await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
  await ui.unmount()
})

test('pressed desktop controls get new keys, unpressed controls stay stable, and command opening requests no focus', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'owner' }))
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12', value: {
    snapshot: { ...fixture, rows: [fixture.rows[0]], verdict: { level: 'problem', headline: 'Worker needs attention',
      reasons: [{ text: 'Inspect worker', session_id: fixture.rows[0].session_id }] } }, error: false, tick: 0 } }, version: 1 } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: JSON.stringify({
    prompt: { text: 'Prompt\nMore text', next: null }, answer: { text: 'Answer\nMore text', next: null },
    items: [], earlier: null }), stderr: '', isStdoutTruncated: false } }))
  const opens: unknown[] = []
  // Returning unplaced lets this test observe command opening without starting a background poll.
  on('ui.open', (_, e) => { opens.push(e); return { value: { isPlaced: false } } })
  await $.command.run({ command: 'delegate-pane', args: '' })
  expect(opens.length).toBe(1)
  expect((opens[0] as { focus?: boolean }).focus).toBeUndefined()
  for (const surface of ['desktop', 'terminal'] as const) {
    // Deliberately use raw native keys here, without the logical-control test adapter.
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: false, bodyColumns: 80, placement: 'dock',
        scroll: { offset: 12, bodyRows: 10 }, view: {} } })
    const button = async (id: string) => (await ui.findAll({ type: 'Button' }))
      .find((b) => b.key === id || b.key?.startsWith(`${id}#press:`))!
    const check = async (id: string) => {
      const before = await button(id)
      expect(before).toBeDefined()
      await ui.press({ key: before.key! })
      const after = await button(id)
      expect(after).toBeDefined()
      if (surface === 'desktop') {
        expect(after.key).not.toBe(before.key)
        expect(await ui.find({ type: 'Button', key: before.key! })).toBeUndefined()
      } else expect(after.key).toBe(before.key)
      await ui.redraw()
      expect((await button(id)).key).toBe(after.key)
    }
    const rowId = fixture.rows[0].session_id
    const untouched = (await button('licence:claude')).key
    await check('reasons')
    expect((await button('licence:claude')).key).toBe(untouched)
    await check(rowId)
    expect(await ui.find({ key: `detail:${rowId}` })).toBeDefined()
    await check('reader:prompt')
    await check('reader:prompt')
    await check('reader:answer')
    await check('licence:claude')
    // Repeated presses also leave no old address behind.
    await check(rowId)
    expect(await ui.find({ key: `detail:${rowId}` })).toBeUndefined()
    await ui.unmount()
  }
})

test('fresh module load resumes an already placed pane without needing ui.open', async ($, on) => {
  mock.store(on)
  const clock = mock.clock(on, { now: (fixture.expires_at + 60) * 1000 })
  on('session.id', () => ({ value: 'owner' }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'owner' }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('session.usage', () => ({ value: { rateLimits: [] } }))
  on('ui.panes', () => ({ value: [{ id: 'delegate', title: 'Delegate', isPlaced: true, isShown: true, isFocused: false }] }))
  on('ui.open', () => { throw Error('An existing pane must recover without an open event') })
  on('state.get', { key: 'feed' }, async (_, e, next) => {
    const held = await next(e)
    return held.value?.value == null ? { value: { value: { shape: 'feed-12',
      value: { snapshot: fixture, error: false, tick: fixture.now } }, version: held.value?.version ?? 0 } } : held
  })
  on('process.hookEnv', () => ({ value: {} }))
  let calls = 0
  on('process.run', () => {
    calls++
    const now = fixture.expires_at + 60 + (calls - 1) * 3
    return { value: { exitCode: 0, stdout: JSON.stringify({ ...fixture, now, expires_at: now + 15 }),
      stderr: '', isStdoutTruncated: false } }
  })
  // State and placement survive a module reload, but its timer and latest sample do not.
  // session.start also runs on a fresh load; no new interactive visit/open is required.
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: false })
  expect(calls).toBe(1)
  const ui = await mountPane($, { plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: false, bodyColumns: 62, placement: 'dock',
      scroll: { offset: 12, bodyRows: 20 }, view: {} } })
  expect(await ui.find({ type: 'Text', text: /No fresh data/ })).toBeUndefined()
  await clock.advance(6000)
  expect(calls).toBe(3)
  await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
  await ui.unmount()
})
