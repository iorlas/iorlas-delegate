import { palette } from './theme'
import { path, rect, sample, svg, text } from './svg-kit'

export const kinds = ['read', 'edit', 'run', 'test', 'fail']
export const operations = Array.from({ length: 30 }, (_, i) => (i * 7 + Math.floor(i / 4)) % 5)
const kindColors = [palette.inactive, palette.accent, palette.warning, palette.success, palette.error]
export const timeline = (style: number) => {
  let body = kinds.map((kind, i) => text(10 + i * 62, 17, kind, kindColors[i]!, 10)).join('')
  if (style === 3) body += kinds.map((kind, i) => text(4, 41 + i * 20, kind, kindColors[i]!, 9)).join('')
  body += operations.map((kind, i) => {
    const x = 52 + i * 8, y = style === 3 ? 30 + kind * 20 : 43, color = kindColors[kind]!
    let mark = rect(x, y, style === 4 ? 8 : 5, style === 4 ? 14 : 18, color, style === 0 ? 2 : 0)
    if (style === 4 && kind === 4) mark += path(`M${x - 2} 36 l4 -7 l4 7 Z`, palette.error)
    return `<g>${mark}</g>`
  }).join('')
  return svg(body, 320, style === 3 ? 140 : 85)
}
export const timelineSamples = [['Colored ticks', 0], ['Five swimlanes', 3], ['Dense stripe + failure flags', 4]]
  .map(([label, i]) => sample(String(label), 320, i === 3 ? 140 : 85, () => timeline(Number(i))))
