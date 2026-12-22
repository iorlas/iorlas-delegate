import { circle, num, palette, path, rect, sample, svg, text, title } from './svg-kit'

export const spendPoints = [8, 12, 9, 18, 14, 25, 20, 17, 30, 22, 28, 36, 29, 33, 24, 42, 38, 35, 48, 41, 52, 46, 57, 54]
const points: [number, number][] = spendPoints.map((v, i) => [14 + i * 12, 95 - v])
export const spark = (style: number) => {
  const line = points.map(([x, y], i) => `${i ? 'L' : 'M'}${x} ${y}`).join(' ')
  let body = ''
  if (style === 0) body += path(`${line} L290 100 L14 100 Z`, 'url(#gradient)', 'opacity=".25"')
  if (style === 0 || style === 1 || style === 3) {
    let d = line
    if (style === 1) d = points.map(([x, y], i) => i ? `H${x} V${y}` : `M${x} ${y}`).join(' ')
    if (style === 3) d = points.map(([x, y], i) => {
      if (!i) return `M${x} ${y}`
      const [px, py] = points[i - 1]!, mid = (px + x) / 2
      return `C${mid} ${py} ${mid} ${y} ${x} ${y}`
    }).join(' ')
    body += path(d, 'none', `stroke="${palette.accent}" stroke-width="2"`)
  }
  if (style === 4) {
    body += path(line, 'none', `stroke="${palette.accent}" stroke-width="1" stroke-dasharray="2 4"`)
    body += path(points.map(([x, y], i) => `${i ? 'L' : 'M'}${x} ${num(y + spendPoints[i]! * .48)}`).join(' '),
      'none', `stroke="${palette.success}" stroke-width="2"`)
    body += text(14, 18, 'In (dots) / out (green)')
  }
  body += points.map(([x, y], i) => `<g>${title(`Hour ${i + 1}: in ${spendPoints[i]}k, out ${num(spendPoints[i]! * .52)}k`)}` +
    (style === 2 ? rect(x - 4, y, 8, 100 - y, palette.accent, 2) :
      circle(x, y, style === 4 ? 3 : 5, palette.accent, `opacity="${style === 4 ? 1 : .01}"`)) + '</g>').join('')
  if (style === 3) body += circle(290, 41, 4, palette.success) + text(255, 29, '54k', palette.success)
  return svg(body, 320, 120)
}
export const sparkSamples = ['Line + gradient area', 'Step line', 'Bars', 'Smooth curve, end dot + last value',
  'Dotted input + output line'].map((label, i) => sample(label, 320, 120, () => spark(i), true))
