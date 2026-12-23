import type { ButtonProps, ElementChildren, EngineInterface, RenderInput } from 'claude-code'

const presses = new Map<string, number>()

export function paneButton($: EngineInterface, e: RenderInput<'Pane'>) {
  const { Button } = $.ui.resolve(e)
  return (props: ButtonProps & ElementChildren & { key: string }) => {
    if (e.surface !== 'desktop') return Button(props)
    const key = props.key, version = presses.get(key) ?? 0
    // Drop pressed-button focus until https://github.com/anthropics/claude-code/issues/116129 is fixed.
    return Button({ ...props, key: version ? `${key}#press:${version}` : key, onPress: async (press) => {
      presses.set(key, (presses.get(key) ?? 0) + 1)
      try { return await props.onPress(press) }
      finally { $.ui.invalidate('ui.render') }
    } })
  }
}
