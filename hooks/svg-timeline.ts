import { palette, path, rect, sample, svg, text, title } from './svg-kit'

export const kinds = ['read', 'edit', 'run', 'test', 'fail']
export const operations = Array.from({ length: 30 }, (_, i) => (i * 7 + Math.floor(i / 4)) % 5)
const kindColors = [palette.inactive, palette.accent, palette.warning, palette.success, palette.error]
export const timeline = (style: number) => {
  let body = kinds.map((kind, i) => text(10 + i * 62, 17, kind, kindColors[i]!, 10)).join('')
  if (style === 3) body += kinds.map((kind, i) => text(4, 41 + i * 20, kind, kindColors[i]!, 9)).join('')
  body += operations.map((kind, i) => {
    const x = 52 + i * 8, y = style === 3 ? 30 + kind * 20 : 43, color = kindColors[kind]!
    let mark = rect(x, y, style === 2 || style === 4 ? 8 : 5, style === 2 ? 24 : style === 4 ? 14 : 18, color, style === 0 ? 2 : 0,
      style === 2 ? `opacity="${.25 + (i % 4) * .2}"` : '')
    if (style === 1) {
      const shapes = [rect(x, y, 6, 9, color, 1), path(`M${x} ${y + 12} l6 -9 l2 2 l-6 9 Z`, color),
        path(`M${x} ${y} l7 6 l-7 6 Z`, color), path(`M${x} ${y + 6} l3 4 l5 -9`, 'none', `stroke="${color}"`),
        path(`M${x} ${y} l7 12 m-7 0 l7 -12`, 'none', `stroke="${color}"`)]
      mark = shapes[kind]!
    }
    if (style === 4 && kind === 4) mark += path(`M${x - 2} 36 l4 -7 l4 7 Z`, palette.error)
    return `<g>${title(`Operation ${i + 1}: ${kinds[kind]} · ${2 + i % 9}s`)}${mark}</g>`
  }).join('')
  return svg(body, 320, style === 3 ? 140 : 85)
}
export const timelineSamples = ['Colored ticks', 'Glyph shapes per operation', 'Heat strip', 'Five swimlanes',
  'Dense stripe + failure flags'].map((label, i) => sample(label, 320, i === 3 ? 140 : 85, () => timeline(i), true))
