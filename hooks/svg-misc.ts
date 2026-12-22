import { colors, palette } from './theme'
import { circle, lanes, path, rect, ring, sample, svg, text, title } from './svg-kit'

export const laneSpend = [[12, 18, 15, 22, 26, 20, 30], [8, 12, 18, 14, 20, 24, 22],
  [6, 8, 5, 11, 8, 13, 10], [3, 5, 8, 4, 7, 6, 9]]
export const stackedArea = () => {
  const base = Array(7).fill(0) as number[]
  let body = ''
  laneSpend.forEach((values, lane) => {
    const bottom = [...base]
    values.forEach((v, i) => { base[i] = base[i]! + v })
    const top = base.map((v, i) => `${i ? 'L' : 'M'}${22 + i * 45} ${130 - v}`).join(' ')
    const back = bottom.map((v, i) => `L${22 + i * 45} ${130 - v}`).reverse().join(' ')
    body += path(`${top} ${back} Z`, colors[lane]!, 'opacity=".75"') +
      text(10 + lane * 78, 18, lanes[lane]!, colors[lane]!, 10)
  })
  body += Array.from({ length: 7 }, (_, i) => text(18 + i * 45, 148, `D${i + 1}`, palette.inactive, 9)).join('')
  return svg(body, 330, 160)
}
export const heatmap = () => svg(Array.from({ length: 168 }, (_, i) => {
  const day = Math.floor(i / 24), hour = i % 24, intensity = (day * 7 + hour * 3) % 11 / 10
  return `<g>${title(`Day ${day + 1}, hour ${hour}: ${Math.round(intensity * 100)}k tokens`)}` +
    rect(30 + hour * 11, 25 + day * 14, 8, 10, palette.accent, 2, `opacity="${.12 + intensity * .88}"`) + '</g>'
}).join('') + [0, 6, 12, 18, 23].map((h) => text(28 + h * 11, 15, `${h}h`, palette.inactive, 9)).join('') +
  Array.from({ length: 7 }, (_, i) => text(4, 34 + i * 14, `D${i + 1}`, palette.inactive, 9)).join(''), 310, 135)
export const ageRing = () => svg(ring(76, 72, 48, 37.5, palette.warning, 5) + text(53, 76, '45m', palette.warning, 22) +
  text(143, 64, 'Since last activity') + text(143, 85, '45m / 2h quiet window'), 320, 140)
export const milestones = () => svg(rect(20, 50, 280, 5, palette.inactive, 2, 'opacity=".2"') +
  rect(20, 50, 196, 5, palette.success, 2) + [0, 1, 2, 3].map((i) => circle(20 + i * 93, 52, 7,
    i < 3 ? palette.success : palette.inactive) + text(8 + i * 93, 83, ['Plan', 'Build', 'Test', 'Ship'][i]!,
    i < 3 ? palette.success : palette.inactive, 10)).join('') + text(20, 25, '70% · tests running'), 330, 105)
export const lineage = () => svg(path('M160 42 V65 M55 65 H265 M55 65 V85 M160 65 V85 M265 65 V85', 'none',
  `stroke="${palette.inactive}" stroke-width="1.5"`) + rect(115, 12, 90, 30, palette.accent, 6) +
  text(136, 32, 'Parent', palette.ink) + ['Scout', 'Builder', 'Review'].map((label, i) =>
    rect(15 + i * 105, 85, 80, 30, colors[i]!, 6) + text(32 + i * 105, 105, label, palette.ink, 11)).join(''), 330, 135)
export const miscSamples = [sample('Seven-day spend per lane: stacked area', 330, 160, stackedArea),
  sample('7 × 24 activity heatmap', 310, 135, heatmap, true), sample('Age ring: 45m since activity', 320, 140, ageRing),
  sample('Progress + milestones', 330, 105, milestones), sample('Session lineage: parent + three children', 330, 135, lineage)]
