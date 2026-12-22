import { circle, colors, lanes, limits, palette, path, rect, ring, sample, svg, text } from './svg-kit'

export const gauges = (style: number) => svg(limits.map((value, i) => {
  const x = 42 + i * 80, color = colors[i]!
  let art = ''
  if (style === 0) {
    const arc = `M${x - 28} 49 A28 28 0 0 1 ${x + 28} 49`
    art = path(arc, 'none', `stroke="${palette.inactive}" stroke-opacity=".2" stroke-width="8"`) +
      path(arc, 'none', `stroke="url(#gradient)" stroke-width="8" pathLength="100" stroke-dasharray="${value} 100"`)
  } else if (style === 2) {
    art = Array.from({ length: 24 }, (_, t) => {
      const a = (t * 15 - 90) * Math.PI / 180
      return circle(x + 27 * Math.cos(a), 38 + 27 * Math.sin(a), 2.4, t < value * .24 ? color : palette.inactive,
        `opacity="${t < value * .24 ? 1 : .22}"`)
    }).join('')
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
  ...['Gradient semi-arcs', 'Full rings', '24 tick segments', 'Thin neon rings with glow'].map((label, i) =>
    sample(label, 330, 100, () => gauges(i))),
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
    if (style === 4) body += rect(12 + w, y, Math.min(12, 100 - value) * 2.9, 12, palette.warning, 2)
    body += rect(12, y, w, 12, style === 0 ? 'url(#gradient)' : style === 2 ? 'url(#stripes)' : color, 6)
  }
  return text(12, y - 6, `${name} ${value}%${style === 3 ? ` → ${Math.max(value, 21)}%` : ''}`) + body
}).join('') + `<defs><pattern id="stripes" width="8" height="8" patternUnits="userSpaceOnUse" ` +
  `patternTransform="rotate(45)">${rect(0, 0, 8, 8, palette.accent)}${rect(0, 0, 3, 8, palette.success)}</pattern></defs>`,
  330, 180)
export const barSamples = ['Rounded gradient + glow', 'Segmented battery', 'Diagonal stripes',
  'Ghost projection: Codex 7% → 21%', 'Used + reserved (12%)'].map((label, i) => sample(label, 330, 180, () => bars(i)))
