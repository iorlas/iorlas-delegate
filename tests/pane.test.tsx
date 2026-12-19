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
    expect((await ui.find({ type: 'Text', text: /1 need you · 2 working · 10 done/ }))?.text).toContain('1 need you · 2 working · 10 done')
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
    expect(!!(await ui.find({ type: 'Text', text: 'codex / observed' }))).toBe(width >= 78)
    expect(!!(await ui.find({ type: 'Text', text: '1m' }))).toBe(width >= 44)
    expect(await ui.find({ type: 'Text', text: 'Task run-full-id' })).toBeDefined()
    await ui.unmount()
  }
  // Inspecting never launches detail commands or acknowledges results.
  expect(calls).toBe(3)
})


test('local activity clock, wait colours, spinner and session cancellation', async ($, on) => {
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
        current: `current ${kind}`, tokens: {}, problems: [] })) }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'iorlas-delegate', component: 'Pane', requestId: 'delegate', surface: 'terminal',
    props: { title: 'Delegate', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} } })
  expect((await ui.find({ type: 'Text', text: '1 need you · 3 working · 0 done' }))?.text).toBeDefined()
  for (const label of ['NEEDS YOU · 1', 'WORKING · 3']) expect(await ui.find({ type: 'Text', text: label })).toBeDefined()
  expect((await ui.find({ type: 'Text', text: '⠋ Working · model' }))?.props.color).toBe('claude')
  expect((await ui.find({ type: 'Text', text: '⠋ Working · tool' }))?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: '⚠ stuck' }))?.props.color).toBe('error')
  expect((await ui.find({ type: 'Text', text: 'no activity 12m' }))?.props.color).toBe('error')
  await clock.advance(1000)
  expect(calls).toBe(1)
  expect((await ui.find({ type: 'Text', text: '⠙ Working · model' }))?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: '⠙ Working · command' }))?.props.color).toBe('warning')
  expect(await ui.find({ type: 'Text', text: '11s' })).toBeDefined()
  await $.session.end({ reason: 'clear', sessionId: 'test-session', resume: { id: 'test-session' } })
  await clock.advance(6000)
  expect(calls).toBe(1)
  expect(await ui.find({ type: 'Text', text: '⠙ Working · model' })).toBeDefined()
  await ui.unmount()
})
