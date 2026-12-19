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
    return { value: { exitCode: fail ? 1 : 0, stdout: JSON.stringify({ type: 'snapshot', now: 1800000000, corrupt: [{}], rows: ['running', 'done', 'failed'].map((state, n) => ({ session_id: `s${n}`, state, title: `Task ${state}`, harness: 'codex', model: 'sol', created_at: 1799999900, problems: [], verification_text: '' })) }), stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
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
