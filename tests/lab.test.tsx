import { expect, test } from 'claude-code/testing'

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
