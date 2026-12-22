import { colors, palette } from './theme'
import { circle, lanes, rect, sample, svg, text } from './svg-kit'
import { tokenLabels, tokenMix } from './svg-mix'
import { segmentBody, segmentHits } from './svg-r2-overlays'
import type { Overlay } from './svg-r2-overlays'

type DonutOptions = { half?: boolean; shift?: number; shades?: string[]; shares?: number[]; strokeWidth?: number; rotation?: number }
export const donut = (x: number, y: number, radius: number, options: DonutOptions = {}) => {
  const { half = false, shift = 0, shades = colors, shares = tokenMix, strokeWidth = 12, rotation = -180 } = options
  let offset = 0
  return shares.map((_, i) => {
    const v = shares[(i + shift) % shares.length]!
    const length = half ? v / 2 : v, start = offset
    offset += length
    return circle(x, y, radius, 'none', `stroke="${shades[i]}" stroke-width="${strokeWidth}" pathLength="100" ` +
      `stroke-dasharray="${length} ${100 - length}" stroke-dashoffset="${-start}" transform="rotate(${rotation} ${x} ${y})"`)
  }).join('')
}
const mixBounds = (style: number) => style === 0 ? [41, 32] : style === 1 ? [41, 48] :
  style === 2 ? [16, 101] : style === 3 ? [16, 104] : style === 4 ? [16, 88] : style === 6 ? [16, 98] :
    style === 7 ? [24, 82] : [34, 66]
export const mixR2 = (style: number) => {
  let body = ''
  if (style === 0) body = segmentBody
  if (style === 1) {
    let offset = 0
    body = tokenMix.map((v, i) => {
      const result = rect(10 + offset * 3, 44, v * 3 - 3, 26, colors[i]!, 9)
      offset += v
      return result
    }).join('')
  }
  if (style === 2 || style === 3) body = donut(90, style === 3 ? 90 : 65, 42, { half: style === 3 }) +
    text(64, style === 3 ? 84 : 70, '100k', palette.label, 18)
  if (style === 4) {
    const tiles = [[10, 20, 120, 80], [130, 20, 90, 80], [220, 20, 90, 40], [220, 60, 42, 40], [262, 60, 48, 40]]
    body = tiles.map(([x, y, w, h], i) => rect(x!, y!, w!, h!, colors[i]!, 3) +
      text(x! + 4, y! + 16, `${[40, 30, 15, 7, 8][i]}k`, palette.ink, 9)).join('')
  }
  if (style === 6) body = Array.from({ length: 7 }, (_, day) => {
    const shares = [25 + day * 3, 40 - day * 2, 20, 15 - day]
    let offset = 0
    return shares.map((v, i) => {
      const mark = rect(12 + day * 44, 20 + offset * .7, 32, v * .7, colors[i]!)
      offset += v
      return mark
    }).join('') + text(12 + day * 44, 108, `D${day + 1}`, palette.inactive, 10)
  }).join('')
  if (style === 7) body = lanes.map((lane, i) => donut(40 + i * 79, 55, 23, { shift: i }) +
    text(17 + i * 79, 100, lane, palette.inactive, 10)).join('')
  if (style === 8) body = rect(10, 44, 300, 24, palette.inactive, 4, 'opacity=".15"') +
    rect(10, 44, 270, 24, palette.warning, 4, `opacity=".2" stroke-dasharray="3 3" stroke="${palette.warning}"`) +
    rect(10, 49, 190, 14, palette.accent, 3) + rect(235, 38, 2, 36, palette.label) +
    text(10, 94, '63k actual · 90k projected · 75k budget')
  if ([1, 2, 3].includes(style)) body += tokenLabels.map((label, i) =>
    text(style > 1 ? 170 : 10 + tokenMix.slice(0, i).reduce((a, b) => a + b, 0) * 3, style < 4 && style > 1 ? 25 + i * 24 : 84,
      ['in', 'cache', 'out', 'rsn'][i]!, colors[i]!, 10)).join('')
  const [top, height] = mixBounds(style)
  return svg(`<g transform="translate(0 -${top})">${body}</g>`, 320, height!)
}
export const mixR2Samples = ['Labels + segment hover', 'Segmented rounded bar', 'Donut · total at center',
  'Half donut · total', 'Five tiles · 40/30/15/7/8k', 'Seven days · 100% columns',
  'Claude / Codex / GLM / Grok mini donuts', 'Bullet + ghost projection'].map((caption, i) => sample(caption, 320,
  mixBounds(i < 5 ? i : i + 1)[1]!,
  () => mixR2(i < 5 ? i : i + 1)))
export const mixOverlay: Overlay = { ...mixR2Samples[0]!,
  hits: segmentHits.map((hit) => ({ ...hit, y: hit.y - 41 })), below: true, alignment: false }
