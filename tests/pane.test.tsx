import fixture from './fixtures/pane'
import { expect, mock, test } from 'claude-code/testing'
import type { Snapshot } from '../types'

test('flat fixture on both surfaces, new owner, reversible Earlier, reason details and neutral tick', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'brand-new-session' }))
  on('state.get', { key: 'feed' }, () => ({
    value: { value: { shape: 'feed-10', value: { snapshot: fixture, error: false, tick: 0 } }, version: 1 }
  }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    expect(await ui.find({ type: 'Text', text: '🔴 Codex runs dry before reset' })).toBeDefined()
    expect(await ui.find({ key: 'reason:1' })).toBeDefined()
    expect(await ui.find({ key: 'reason:2' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'Needs you · 6' })).toBeDefined()
    if (surface === 'desktop') {
      expect(await ui.find({ key: 'licence:grok' })).toBeDefined()
      await ui.press({ key: 'licence:more' })
      const detail = fixture.licences.find((p) => p.source === 'claude')!.detail
      expect(await ui.find({ type: 'Text', text: detail })).toBeDefined()
      expect(detail).toContain('5h')
      expect(detail).toContain('wk')
      await ui.press({ key: 'licence:more' })
      expect(await ui.find({ type: 'Text', text: detail })).toBeUndefined()
    } else {
      expect(await ui.find({ type: 'Text', text: [...fixture.licences.slice(0, 4).map((p) => p.text), '+1 ok'].join('   ') })).toBeDefined()
    }
    const buttons = await ui.findAll({ type: 'Button' })
    expect(buttons.some((b) => String(b.key).startsWith('group:'))).toBe(false)
    const visible = buttons.filter((b) => fixture.rows.some((r) => r.session_id === b.key))
    expect(visible.map((b) => b.key)).toEqual(fixture.rows.filter((r) => r.section !== 'Earlier').map((r) => r.session_id))
    const earlier = fixture.rows.find((r) => r.section === 'Earlier')!
    expect(await ui.find({ key: earlier.session_id })).toBeUndefined()
    await ui.press({ key: 'earlier' })
    expect(await ui.find({ key: earlier.session_id })).toBeDefined()
    await ui.press({ key: earlier.session_id })
    expect(await ui.find({ key: `close:${earlier.session_id}` })).toBeDefined()
    await ui.press({ key: 'earlier' })
    expect(await ui.find({ key: earlier.session_id })).toBeUndefined()
    await ui.press({ key: 'reason:2' })
    const result = fixture.rows.find((r) => r.session_id === fixture.verdict.reasons[2].session_id)!
    expect(await ui.find({ key: `close:${result.session_id}` })).toBeDefined()
    expect((await ui.find({ key: result.session_id }))?.text).toContain('✓')
    expect((await ui.find({ key: result.session_id }))?.text).not.toContain('✅')
    expect(await ui.find({ type: 'Text', text: /All quiet|Click a session|Updates unavailable|New tokens/ })).toBeUndefined()
    for (const drawing of await ui.findAll({ type: 'Svg' })) {
      expect(Number(drawing.props.width)).toBeLessThanOrEqual(680)
      expect(Number(drawing.props.height)).toBeLessThanOrEqual(290)
      expect(drawing.props.isInteractive === true).toBe(String(drawing.props.alt).startsWith('Activity ·'))
    }
    await ui.press({ key: `close:${result.session_id}` })
    expect(buttons.some((b) => String(b.key).startsWith('tab:'))).toBe(false)
    const codex = fixture.spend.harnesses.find((p) => p.harness === 'codex')!
    await ui.press({ key: 'lane:codex' })
    expect(await ui.find({ type: 'Text', text: codex.detail[0] })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: codex.flags[0].text })).toBeDefined()
    await ui.press({ key: 'lane:codex' })
    expect(await ui.find({ type: 'Text', text: codex.detail[0] })).toBeUndefined()
    if (surface === 'terminal') {
      const lines = (await ui.findAll({ type: 'Button' })).filter((b) => String(b.key).startsWith('lane:'))
      expect(lines.length).toBe(fixture.activity.lanes.length)
      expect(lines.every((b) => b.text.includes('new') && b.text.includes('cached'))).toBe(true)
    } else {
      expect((await ui.findAll({ type: 'Svg' })).filter((s) => s.props.isInteractive).length).toBe(1)
      expect(buttons.every((b) => !b.children.some((c) => c.type === 'Svg' && c.props.isInteractive))).toBe(true)
    }
    await ui.unmount()
  }
})

test('poll passes persisted visit and acknowledgement; failure is blind and freezes row elapsed', async ($, on) => {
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
  on('session.usage', () => ({ value: { rateLimits: [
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
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  await clock.advance(1000)
  fail = true
  await clock.advance(2000)
  expect(await ui.find({ type: 'Text', text: /⚪ No fresh data · as of/ })).toBeDefined()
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
    value: { value: { shape: 'feed-10', value: { snapshot: broken, error: false, tick: 0 } }, version: 1 }
  }))
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'desktop',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
      scroll: { offset: 0, bodyRows: 20 }, view: {} } })
  expect(await ui.find({ type: 'Text', text: '🔴 Codex runs dry before reset' })).toBeDefined()
  expect(await ui.find({ key: 'licence:codex' })).toBeDefined()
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
  expect(await ui.find({ type: 'Text', text: /⚪ No fresh data · as of/ })).toBeDefined()
  await clock.advance(3000)
  await ui.unmount()
})


test('empty activity is one dim line on both surfaces with no ghost bars or axis', async ($, on) => {
  mock.store(on)
  mock.clock(on)
  on('session.id', () => ({ value: 'fresh' }))
  const empty = { ...fixture, activity: { ...fixture.activity, lanes: [] } }
  on('state.get', { key: 'feed' }, () => ({
    value: { value: { shape: 'feed-10', value: { snapshot: empty, error: false, tick: 0 } }, version: 1 }
  }))
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface,
      props: { title: 'Delegate', isFocused: true, bodyColumns: 80, placement: 'dock',
        scroll: { offset: 0, bodyRows: 20 }, view: {} } })
    const line = await ui.find({ type: 'Text', text: /^No runs since / })
    expect(line?.props.dimColor).toBe(true)
    expect((await ui.findAll({ type: 'Svg' })).some((s) => s.props.isInteractive)).toBe(false)
    expect((await ui.findAll({ type: 'Button' })).some((b) => String(b.key).startsWith('lane:'))).toBe(false)
    await ui.unmount()
  }
})
