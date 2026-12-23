import fixture from './fixtures/pane'
import { expect, mock, test } from 'claude-code/testing'
import type { Snapshot } from '../types'

test('tabs share grouped rows, compact licences, deduplicated verdict and reversible folds', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: fixture.rows.find((r) => r.section === 'Needs you')!.parent_id! }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: '[]', stderr: '', isStdoutTruncated: false } }))
  on('state.get', { key: 'feed' }, () => ({
    value: { value: { shape: 'feed-12', value: { snapshot: fixture, error: false, tick: 0 } }, version: 1 }
  }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    if (!(await ui.find({ key: 'tab:Live' }))) throw Error("await ui.find({ key: 'tab:Live' })")
    await ui.press({ key: 'tab:Needs you' })
    expect((await ui.find({ key: 'tab:Needs you' }))?.text).toContain('Needs you · 6')
    expect(await ui.find({ type: 'Text', text: /✕ failed ·|✉ finished, result not read yet|──|┌/ })).toBeUndefined()
    for (const tab of ['Live', 'Needs you', 'Earlier']) {
      expect((await ui.find({ key: `tab:${tab}` }))?.text).toBe(tab === 'Live' ? 'Now' :
        `${tab} · ${fixture.rows.filter((r) => r.section === tab).length}`)
    }
    const chip = (await ui.findAll({ type: 'Box' })).find((b) => b.props.backgroundColor === 'claude')
    expect(chip?.props.borderStyle).toBe('round')
    expect(await ui.find({ key: 'reason:0' })).toBeUndefined()
    expect((await ui.find({ key: 'reasons' }))?.text).toBe('▸ 3 more')
    await ui.press({ key: 'reasons' })
    if (!(await ui.find({ key: 'reason:0' }))) throw Error("await ui.find({ key: 'reason:0' })")
    if (!(await ui.find({ key: 'reason:1' }))) throw Error("await ui.find({ key: 'reason:1' })")
    await ui.press({ key: 'reasons' })
    const headers = (await ui.findAll({ type: 'Button' })).filter((b) => String(b.key).startsWith('group:'))
    expect(headers[0].text).toContain('This session')
    expect(headers[0].text).not.toContain('┌')
    expect(headers[0].text).not.toContain(' done')
    expect(headers[0].text).not.toContain(' needs you')
    expect(headers[0].text).not.toContain('0 working')
    const first = fixture.rows.find((r) => r.section === 'Needs you')!
    expect((await ui.find({ key: first.session_id }))?.text).not.toContain('├─')
    expect(await ui.find({ type: 'Text', text: /├─|└─|│/ })).toBeUndefined()
    expect((await ui.findAll({ type: 'Box' })).some((b) => b.props.backgroundColor === 'surface-2')).toBe(true)
    expect((await ui.findAll({ type: 'Box' })).some((b) => b.props.paddingLeft === 1)).toBe(true)
    await ui.press({ key: `group:${first.parent_id}` })
    expect(await ui.find({ key: first.session_id })).toBeUndefined()
    await ui.press({ key: `group:${first.parent_id}` })
    if (!(await ui.find({ key: first.session_id }))) throw Error('await ui.find({ key: first.session_id })')
    await ui.press({ key: 'tab:Earlier' })
    const earlier = fixture.rows.find((r) => r.section === 'Earlier')!
    if (!(await ui.find({ key: earlier.session_id }))) throw Error('await ui.find({ key: earlier.session_id })')
    await ui.press({ key: earlier.session_id })
    if (!(await ui.find({ type: 'Text', text: /no activity recorded/ }))) throw Error('/no activity recorded/ })')
    if (!(await ui.find({ type: 'Text', text: /Esc closes/ }))) throw Error('/Esc closes/ })')
    expect(await ui.find({ key: `close:${earlier.session_id}` })).toBeUndefined()
    await ui.press({ key: 'tab:Live' })
    expect(await ui.find({ key: earlier.session_id })).toBeUndefined()
    await ui.press({ key: 'licence:codex' })
    if (!(await ui.find({ type: 'Text', text: fixture.licences[0].detail }))) throw Error('fixture.licences[0].detail })')
    expect((await ui.find({ key: 'licence:grok' }))?.text).toContain('Grok')
    await ui.press({ key: 'licence:codex' })
    for (const drawing of await ui.findAll({ type: 'Svg' })) {
      expect(Number(drawing.props.width)).toBeLessThanOrEqual(680)
      expect(Number(drawing.props.height)).toBeLessThanOrEqual(290)
    }
    expect((await ui.findAll({ type: 'Button' })).every((b) =>
      !b.children.some((c) => c.type === 'Svg' && c.props.isInteractive))).toBe(true)
    await ui.unmount()
  }
})

test('poll passes persisted visit and acknowledgement; failure is blind and freezes row elapsed', { timeoutMs: 15000 }, async ($, on) => {
  const visit = { since: -5000, last: 0 }
  mock.store(on, { 'pane-visit': visit, 'pane-ack': { inspected: true } })
  const clock = mock.clock(on)
  on('session.id', () => ({ value: 'fresh' }))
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
    expect(e.argv).toContain('88:3.4')
    expect(e.argv).toContain('--since')
    expect(e.argv).toContain('--ack')
    expect(e.argv).toContain('inspected')
    expect(e.argv).toContain(`claude:five_hour:25:${Date.parse('2026-12-20T12:00:00Z') / 1000}`)
    expect(e.argv).toContain(`claude:seven_day:30:${Date.parse('2026-12-24T12:00:00Z') / 1000}`)
    expect(e.argv.some((v) => v.includes('spend_limit'))).toBe(false)
    return { value: { exitCode: fail ? 1 : 0, stdout: JSON.stringify({ ...fixture, default_tab: 'Live', rows: [running] }),
      stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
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

test('stale snapshots are blind and a section exception leaves the verdict and licences', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'fresh' }))
  let frame = 0
  on('state.get', { key: 'tick' }, () => ({
    value: { value: frame, version: 1 }
  }))
  const broken = { ...fixture, rows: [{ ...fixture.rows[0], alert: null }] } as unknown as Snapshot
  on('state.get', { key: 'feed' }, () => ({
    value: { value: { shape: 'feed-12', value: { snapshot: broken, error: false, tick: 0 } }, version: 1 }
  }))
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  if (!(await ui.find({ type: 'Text', text: /Codex runs dry before reset$/ }))) throw Error("'🔴 Codex runs dry before reset' })")
  if (!(await ui.find({ key: 'licence:codex' }))) throw Error("await ui.find({ key: 'licence:codex' })")
  expect(await ui.find({ key: 'tab:Timeline' })).toBeUndefined()
  await ui.unmount()
  frame = 16
  const stale = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  expect(await stale.find({ type: 'Text', text: /⚪ No fresh data · as of/ })).toBeDefined()
  await stale.unmount()
})

test('a new visit uses the last render after 30 minutes away; a first failed refresh is blind', async ($, on) => {
  mock.store(on, { 'pane-visit': { since: -86400, last: 0 } })
  const clock = mock.clock(on)
  await clock.advance(1801000)
  on('session.id', () => ({ value: 'new-session' }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.usage', () => ({ value: { rateLimits: [] } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('process.run', (_, e) => {
    expect(e.argv[e.argv.indexOf('--since') + 1]).toBe('0')
    return { value: { exitCode: 1, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  if (!(await ui.find({ type: 'Text', text: /⚪ No fresh data · as of/ }))) throw Error('/⚪ No fresh data · as of/ })')
  await clock.advance(3000)
  await ui.unmount()
})


test('empty activity is hidden on both surfaces with no ghost bars or axis', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'fresh' }))
  const empty = { ...fixture, activity: { ...fixture.activity, lanes: [] } }
  on('state.get', { key: 'feed' }, () => ({
    value: { value: { shape: 'feed-12', value: { snapshot: empty, error: false, tick: 0 } }, version: 1 }
  }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    const line = await ui.find({ type: 'Text', text: /^No runs since / })
    expect(line).toBeUndefined()
    expect((await ui.findAll({ type: 'Svg' })).some((s) => s.props.isInteractive)).toBe(false)
    expect((await ui.findAll({ type: 'Button' })).some((b) => String(b.key).startsWith('lane:'))).toBe(false)
    await ui.unmount()
  }
})

test('selected running tails poll every three seconds; finished tails once with icons and hover text', async ($, on) => {
  mock.store(on)
  const clock = mock.clock(on)
  on('session.id', () => ({ value: 'owner' }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'owner' }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('session.usage', () => ({ value: { rateLimits: [] } }))
  let finished = false
  let tails = 0
  const full = 'A message ' + 'x'.repeat(130)
  const row = { ...fixture.rows[0], parent_id: 'owner', session_id: 'tail-row', state: 'running', section: 'Working',
    started_at: fixture.now - 120, ended_at: null, alert: { level: 'good', why: null }, delivered: true,
    tokens: { ...fixture.rows[0].tokens, fresh: null, out: null, cached: null } }
  on('process.run', (_, e) => {
    const tail = e.argv.includes('tail')
    if (tail) tails++
    const kinds = finished ? ['error', 'final'] : ['message', 'command', 'read', 'edit', 'search', 'test']
    const payload = tail ? kinds.map((kind) => ({ at: fixture.now - 12, kind, text: kind === 'message' ? full : kind })) :
      { ...fixture, default_tab: 'Live', rows: [{ ...row, state: finished ? 'done' : 'running',
        section: finished ? 'Since you left' : 'Working', tokens: finished ? { ...row.tokens, fresh: 0 } : row.tokens }] }
    return { value: { exitCode: 0, stdout: JSON.stringify(payload), stderr: '', isStdoutTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  await ui.press({ key: 'tail-row' })
  expect(tails).toBe(1)
  expect(await ui.find({ type: 'Text', text: 'Esc closes' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /^fresh .*Esc closes$/ })).toBeUndefined()
  const message = (await ui.findAll({ type: 'Svg' })).find((g) => g.props.alt === 'Recent activity')
  for (const icon of ['💬', '⚡', '📖', '✏️', '🔍', '🧪']) expect(message?.props.source).toContain(icon)
  expect(message?.props.source).toContain('…')
  expect(message?.props.source).toContain('12s ago')
  expect(message?.props.source).not.toContain('│')
  expect(await ui.find({ type: 'Text', text: /running · .*\/.* ·/ })).toBeUndefined()
  expect((await ui.find({ key: 'tail-row' }))?.text).not.toContain('▾ ')
  expect(message?.props.source).toContain(`<title>${full}</title>`)
  await clock.advance(2000)
  expect(tails).toBe(1)
  await clock.advance(1000)
  expect(tails).toBe(2)
  finished = true
  await clock.advance(3000)
  expect(tails).toBe(3)
  expect(await ui.find({ type: 'Text', text: /^fresh 0 · out — · cached — · Esc closes$/ })).toBeDefined()
  expect(((await ui.findAll({ type: 'Svg' })).find((g) => g.props.alt === 'Recent activity'))?.props.source).toContain('❌ error')
  expect(((await ui.findAll({ type: 'Svg' })).find((g) => g.props.alt === 'Recent activity'))?.props.source).toContain('🏁 final')
  await clock.advance(6000)
  expect(tails).toBe(3)
  await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
  await ui.unmount()
})

test('unread selection acknowledges through the existing path and follows its row into Now', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'owner' }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.end', () => ({ sessionId: 'owner' }))
  on('command.register', () => ({ value: { command: 'delegate-pane' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.hookEnv', () => ({ value: {} }))
  on('session.usage', () => ({ value: { rateLimits: [] } }))
  const unread = fixture.rows.find((r) => r.alert.why === 'result not read yet')!
  let acknowledged = false
  on('process.run', (_, e) => {
    if (e.argv.includes('tail')) return { value: { exitCode: 0,
      stdout: JSON.stringify([{ at: fixture.now, kind: 'final', text: 'Finished' }]), stderr: '', isStdoutTruncated: false } }
    acknowledged = e.argv[e.argv.indexOf('--ack') + 1].includes(unread.session_id)
    return { value: { exitCode: 0, stdout: JSON.stringify({ ...fixture, default_tab: acknowledged ? 'Live' : 'Needs you',
      rows: [{ ...unread, section: acknowledged ? 'Since you left' : 'Needs you',
        alert: acknowledged ? { level: 'good', why: null } : unread.alert }] }), stderr: '', isStdoutTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'terminal',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  expect((await ui.find({ key: 'tab:Needs you' }))?.text).toContain('Needs you · 1')
  await ui.press({ key: unread.session_id })
  expect(acknowledged).toBe(true)
  expect((await ui.find({ key: 'tab:Live' }))?.text).toBe('Now')
  expect((await ui.find({ key: 'tab:Needs you' }))?.text).toBe('Needs you · 0')
  expect(await ui.find({ type: 'Text', text: /✓ Finished/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /fresh .*Esc closes/ })).toBeDefined()
  await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
  await ui.unmount()
})


test('only the current-session header shows context colour and estimated cost on both surfaces', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: fixture.rows[0].parent_id! }))
  let usage: Snapshot['session_usage'] = fixture.session_usage as Snapshot['session_usage']
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
    value: { snapshot: { ...fixture, session_usage: usage }, error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    for (const [percent, color] of [[62, 'muted'], [70, 'warning'], [85, 'error']] as const) {
      usage = { context_percent: percent, context_color: color, cost_usd: 3.4 }
      const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
        props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
          scroll: { offset: 0, bodyRows: 20 }, view: {} } })
      await ui.press({ key: 'tab:Needs you' })
      const context = await ui.findAll({ type: 'Text', text: new RegExp(`^ · ctx ${percent}%$`) })
      expect(context.length).toBe(1)
      expect(context[0].props.color).toBe(color)
      const headers = (await ui.findAll({ type: 'Button' })).filter((b) => String(b.key).startsWith('group:'))
      expect(headers[0].text).toContain(`ctx ${percent}%`)
      expect(headers[0].text).toContain('~$3.40')
      expect(headers.slice(1).every((h) => !h.text.includes('ctx') && !h.text.includes('~$'))).toBe(true)
      await ui.unmount()
    }
    usage = {}
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    expect(await ui.find({ type: 'Text', text: / · ctx / })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /~\$/ })).toBeUndefined()
    await ui.unmount()
  }
})

test('a failed native usage call still refreshes workers and omits session figures', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: fixture.rows[0].parent_id! }))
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
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  expect(calls).toBe(1)
  expect(await ui.find({ key: 'tab:Live' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: / · ctx / })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /~\$/ })).toBeUndefined()
  await $.session.end({ reason: 'clear', sessionId: 'owner', resume: { id: 'owner' } })
  await ui.unmount()
})

test('Now counts only working rows and captions finished rows on both surfaces', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'owner' }))
  let rows: Snapshot['rows'] = []
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12',
    value: { snapshot: { ...fixture, default_tab: 'Live', rows }, error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    for (const [running, finished] of [[0, 0], [0, 8], [2, 0], [2, 3]]) {
      rows = Array.from({ length: running + finished }, (_, i) => ({ ...fixture.rows[0],
        session_id: `row${i}`, parent_id: 'owner', state: i < running ? 'running' : 'done',
        section: i < running ? 'Working' : 'Since you left', stuck: false, delivered: true,
        alert: { level: 'good', why: null } }))
      const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
        props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
          scroll: { offset: 0, bodyRows: 20 }, view: {} } })
      expect((await ui.find({ key: 'tab:Live' }))?.text).toBe(running ? `Now · ${running}` : 'Now')
      const caption = await ui.find({ type: 'Text', text: `Finished since you left · ${finished}` })
      if (finished) {
        expect(caption?.props.dimColor).toBe(true)
        expect(caption?.props.size).toBe('caption')
      } else expect(caption).toBeUndefined()
      for (const row of rows) expect(await ui.find({ key: row.session_id })).toBeDefined()
      await ui.unmount()
    }
  }
})

test('real R5 rows keep a bounded identical grid and one inert graphic for every feed state', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'owner' }))
  const states = ['launching', 'queued', 'running', 'verifying', 'done', 'failed', 'interrupted', 'stopped',
    'owner-stopped', 'needs-attention', 'unknown']
  const rows = states.map((state, i) => ({ ...fixture.rows[0], session_id: `shape-${i}`, parent_id: 'owner',
    title: 'Long title '.repeat(20), actual_model: 'very-long-model-name'.repeat(6), state,
    section: 'Working' as const, stop_requested: state === 'owner-stopped',
    tokens: i % 2 ? { in: null, out: null, fresh: null, cached: null, reasoning: null, new: null } :
      { in: 5000000, out: 20000, cached: 4950000, fresh: 50000, reasoning: 8000, new: 70000 } }))
  const licences = Array.from({ length: 9 }, (_, i) => ({ ...fixture.licences[0], source: `lane-${i}`, name: `Lane ${i}` }))
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12', value: {
    snapshot: { ...fixture, default_tab: 'Live', rows, licences, limits: [], activity: { ...fixture.activity, lanes: [] } },
    error: false, tick: 0 } }, version: 1 } }))
  type Node = { type: string; props: Record<string, any>; children: Node[] }
  const graphics = (node: Node): Node[] => !node || typeof node !== 'object' ? [] :
    [node, ...(node.children ?? []).flatMap(graphics)].filter((n) => n.type === 'Svg')
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    const rendered = (await ui.findAll({ type: 'Box' })).filter((b) => String(b.key).startsWith('row:'))
    expect(rendered.length).toBe(states.length)
    for (const row of rendered) {
      const cells = row.children as Node[]
      expect(cells.map((c) => c.props.width)).toEqual([11, 0, 6, 14, 4])
      expect(cells[1].props.flexShrink).toBe(1)
      expect(cells.filter((_, i) => i !== 1).every((c) => c.props.flexShrink === 0)).toBe(true)
      expect(cells[1].children[0].props.maxLines).toBe(1)
      expect(cells[2].children[0].props.maxLines).toBe(1)
      expect(11 + 6 + 14 + 4 + Number(row.props.gap) * 4 + 1).toBeLessThanOrEqual(62)
      const marks = graphics(row as Node)
      expect(marks.length).toBe(surface === 'desktop' ? 1 : 0)
      expect(marks.every((g) => g.props.isInteractive === false)).toBe(true)
    }
    expect((await ui.findAll({ type: 'Button' })).filter((b) => String(b.key).startsWith('licence:')).length).toBe(9)
    expect((await ui.findAll({ type: 'Text', text: 'No limit data' })).length).toBe(9)
    if (surface === 'desktop') {
      const scopes = (await ui.findAll({ type: 'Box' })).filter((b) => String(b.key).startsWith('scope:'))
      const tips = scopes.map((scope) => ({ ...scope.children.find((c) => c.props?.display === 'none')!, key: scope.key }))
      expect(tips.length).toBe(states.length)
      const order = ['shape-0', 'shape-1', 'shape-2', 'shape-3', ...rows.slice(4).map((r) => r.session_id)]
      for (const tip of tips) {
        const index = order.indexOf(String(tip.key).slice(6))
        expect(tip.props.top).toBe(index < states.length / 2 ? 2 : undefined)
        expect(tip.props.bottom).toBe(index < states.length / 2 ? undefined : 2)
        expect(tip.props.backgroundColor).toBe('surface-1')
      }
      expect((await ui.findAll({ type: 'Svg' })).some((g) => String(g.props.alt) === '? in / ? out')).toBe(true)
    }
    await ui.unmount()
  }
})

test('ring strip keeps every observed window and labels missing, stale and unknown projections', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'owner' }))
  const limit = fixture.limits[0]
  const limits = [
    { ...limit, source: 'multi', name: 'Short window', used_pct: 88, projected_pct: 112, fresh: true },
    { ...limit, source: 'multi', name: 'Long window', used_pct: 41, projected_pct: null, fresh: true },
    { ...limit, source: 'stale', name: 'Stale window', used_pct: 90, projected_pct: 120, fresh: false }
  ]
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12', value: {
    snapshot: { ...fixture, rows: [], licences: [{ ...fixture.licences[0], source: 'no-limit' }], limits,
      activity: { ...fixture.activity, lanes: [] } }, error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    const marks = await ui.findAll({ type: 'Svg' })
    expect(marks.length).toBe(surface === 'desktop' ? 4 : 0)
    if (surface === 'desktop') {
      expect(marks.every((g) => g.props.isInteractive === false)).toBe(true)
      expect(marks.some((g) => String(g.props.alt).includes('Stale window unknown'))).toBe(true)
      expect(marks.some((g) => String(g.props.alt).includes('Short window 88%'))).toBe(true)
    }
    expect(await ui.find({ type: 'Text', text: 'No limit data' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'Long window · 41% → ?' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'Stale window · ? → ?' })).toBeDefined()
    await ui.unmount()
  }
})

test('all-clear verdict shows only its headline without zero-count clutter', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'owner' }))
  const headline = 'Idle 2m · 3 runs since you left · 0 failed'
  on('state.get', { key: 'feed' }, () => ({ value: { value: { shape: 'feed-12', value: {
    snapshot: { ...fixture, rows: [], verdict: { level: 'clear', headline, reasons: [] } },
    error: false, tick: 0 } }, version: 1 } }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    expect(await ui.find({ type: 'Text', text: `${surface === 'desktop' ? '🟢' : '✓'} ${headline}` })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /0 needs review/ })).toBeUndefined()
    await ui.unmount()
  }
})

test('one-failed verdict adds only a missing nonzero count', async ($, on) => {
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
      ['Worker needs attention', '1 failed · Worker needs attention'],
      ['1 failed start · inspect result', '1 failed start · inspect result'],
      ['11 failed starts in history', '1 failed · 11 failed starts in history']
    ]) {
      headline = text
      const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
        props: { title: 'Delegate', isFocused: true, bodyColumns: 62, placement: 'dock',
          scroll: { offset: 0, bodyRows: 20 }, view: {} } })
      expect(await ui.find({ type: 'Text', text: `${surface === 'desktop' ? '🔴' : '✕'} ${expected}` })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: /0 needs review/ })).toBeUndefined()
      await ui.unmount()
    }
  }
})
