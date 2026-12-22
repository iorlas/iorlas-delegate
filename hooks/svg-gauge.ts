import { colors, palette } from './theme'
import { lanes, limits, path, rect, ring, sample, svg, text } from './svg-kit'

export const gauges = (style: number) => svg(limits.map((value, i) => {
  const x = 42 + i * 80, color = colors[i]!
  let art = ''
  if (style === 0) {
    const arc = `M${x - 28} 49 A28 28 0 0 1 ${x + 28} 49`
    art = path(arc, 'none', `stroke="${palette.inactive}" stroke-opacity=".2" stroke-width="8"`) +
      path(arc, 'none', `stroke="url(#gradient)" stroke-width="8" pathLength="100" stroke-dasharray="${value} 100"`)
  } else {
    art = ring(x, 38, 27, value, color, style === 3 ? 2 : 7)
    if (style === 3) art = ring(x, 38, 27, value, color, 5, 'filter="url(#glow)"') + art
  }
  return art + text(x - 13, 43, `${value}%`, color) + text(x - 23, 85, lanes[i]!)
}).join(''), 330, 100)

export const multiGauge = () => svg(limits.map((v, i) => ring(78, 77, 59 - i * 13, v, colors[i]!, 8)).join('') +
  lanes.map((name, i) => text(155, 30 + i * 32, `${name} ${limits[i]}%`, colors[i]!) +
    rect(155, 38 + i * 32, 150, 5, palette.inactive, 2, 'opacity=".2"') +
    rect(155, 38 + i * 32, limits[i]! * 1.5, 5, colors[i]!, 2) +
    rect(155 + 150 * .75, 34 + i * 32, 2, 13, palette.warning)).join(''), 330, 166)

export const gaugeSamples = [
  ...[["Gradient semi-arcs", 0], ['Full rings', 1], ['Thin neon rings with glow', 3]].map(([label, i]) =>
    sample(String(label), 330, 100, () => gauges(Number(i)))),
  sample('Concentric rings + bullet bars; target 75%', 330, 166, multiGauge)
]

export const bars = (style: number) => svg(lanes.map((name, i) => {
  const y = 24 + i * 42, value = limits[i]!, color = colors[i]!, w = value * 2.9
  let body = rect(12, y, 290, 12, palette.inactive, 6, 'opacity=".2"')
  if (style === 1) {
    body += Array.from({ length: 25 }, (_, t) => rect(12 + t * 11.6, y, 9, 12,
      t < value / 4 ? color : palette.inactive, 2, `opacity="${t < value / 4 ? 1 : .15}"`)).join('')
  } else {
    if (style === 0) body += rect(12, y, w, 12, color, 6, 'filter="url(#glow)"')
    if (style === 3) body += rect(12, y, Math.max(value, 21) * 2.9, 12, color, 6, 'opacity=".25"')
    body += rect(12, y, w, 12, style === 0 ? 'url(#gradient)' : color, 6)
  }
  return text(12, y - 6, `${name} ${value}%${style === 3 ? ` → ${Math.max(value, 21)}%` : ''}`) + body
}).join(''), 330, 180)
export const barSamples = [['Rounded gradient + glow', 0], ['Segmented battery', 1], ['Ghost projection: Codex 7% → 21%', 3]]
  .map(([label, i]) => sample(String(label), 330, 180, () => bars(Number(i))))
