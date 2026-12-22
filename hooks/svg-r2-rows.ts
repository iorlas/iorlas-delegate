import { colors, palette, path, rect, svg } from './svg-kit'
import { tokenMix } from './svg-mix'
import { sparkLine } from './svg-r2-overlays'
import { operations } from './svg-timeline'

export const rowSpark = () => svg(path(sparkLine(76, 18, 2, 0), 'none',
  `stroke="${palette.accent}" stroke-width="1.5"`), 80, 20)
export const rowOps = () => svg(operations.map((kind, i) => rect(i * 4, 2, 2, 12, colors[kind]!)).join(''), 120, 16)
export const rowTokens = () => {
  let offset = 0
  return svg(tokenMix.map((v, i) => {
    const mark = rect(offset * .8, 0, v * .8, 10, colors[i]!)
    offset += v
    return mark
  }).join(''), 80, 10)
}
export const rowDrawings = [
  { caption: 'Token trend', width: 80, height: 20, build: rowSpark },
  { caption: 'Operations', width: 120, height: 16, build: rowOps },
  { caption: 'Token mix', width: 80, height: 10, build: rowTokens }
]
export const sessionRows = [
  { state: 'done', title: 'Fix pane layout', model: 'Claude', age: '2m', airy: false, detail: false },
  { state: 'working', title: 'Inspect limits', model: 'Codex', age: 'now', airy: false, detail: false },
  { state: 'failed', title: 'Verify release', model: 'GLM', age: '5m', airy: false, detail: false },
  { state: 'stopped', title: 'Explore cache', model: 'Grok', age: '9m', airy: false, detail: false },
  { state: 'attention', title: 'Review result', model: 'Claude', age: '1m', airy: false, detail: true },
  { state: 'working', title: 'Inspect limits', model: 'Codex', age: 'now', airy: true, detail: false }
]
