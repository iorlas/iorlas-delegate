import type { ElementQuery, Engine, MountTarget } from 'claude-code/testing'

// Behaviour tests address logical controls; the focus regression below uses the raw mount and actual keys.
export async function mountPane($: Engine, target: MountTarget<'desktop' | 'terminal', 'Pane'>) {
  const ui = await $.ui.mount(target)
  const find = async (query: ElementQuery) => {
    const direct = await ui.find(query)
    if (direct || !query.key) return direct
    return (await ui.findAll({ ...query, type: 'Button', key: undefined }))
      .find((button) => button.key?.startsWith(`${query.key}#press:`))
  }
  return { ...ui, find, press: async (target: Parameters<typeof ui.press>[0]) => ui.press({ ...target,
    key: (await find({ type: 'Button', key: target.key }))?.key ?? target.key }) }
}
