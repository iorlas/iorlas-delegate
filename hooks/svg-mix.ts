import { colors, palette } from './theme'
import { rect, sample, svg, text, circle } from './svg-kit'

export const tokenMix = [40, 30, 20, 10]
export const tokenLabels = ['in', 'cached', 'out', 'reasoning']
export const mix = (style: number) => {
  let body = '', offset = 0
  tokenMix.forEach((value, i) => {
    const color = colors[i]!
    if (style === 0) body += circle(78, 76, 49, 'none', `stroke="${color}" stroke-width="22" pathLength="100" ` +
      `stroke-dasharray="${value} ${100 - value}" stroke-dashoffset="${-offset}" transform="rotate(-90 78 76)"`)
    if (style === 1) body += rect(12 + offset * 2.95, 52, value * 2.95, 35, color)
    if (style === 2) {
      const tiles: [number, number, number, number][] = [[12, 25, 194, 64], [12, 92, 194, 48], [209, 25, 84, 75], [209, 103, 84, 37]]
      body += rect(...tiles[i]!, color, 3) +
        text(tiles[i]![0] + 8, tiles[i]![1] + 22, `${tokenLabels[i]} ${value}%`, palette.ink, 11)
    }
    if (style === 3) body += Array.from({ length: value }, (_, j) => {
      const index = offset + j
      return rect(14 + index % 10 * 13, 10 + Math.floor(index / 10) * 13, 10, 10, color, 2)
    }).join('')
    offset += value
  })
  if (style !== 2) body += tokenLabels.map((label, i) => text(style === 1 ? 12 + i * 78 : 162, style === 1 ? 110 : 32 + i * 30,
    `${label} ${tokenMix[i]}%`, colors[i]!, 10)).join('')
  return svg(body, 320, 155)
}
export const mixSamples = ['Donut', 'Stacked horizontal bar', 'Four-tile treemap',
  '10 × 10 waffle'].map((label, i) => sample(label, 320, 155, () => mix(i)))

export const tokenSegments = (width: number, height: number, shades = palette.mix, y = 0) => {
  let offset = 0
  return tokenMix.map((v, i) => {
    const mark = rect(offset * width / 100, y, v * width / 100, height, shades[i]!)
    offset += v
    return mark
  }).join('')
}
export const tokenBar = (width = 100, height = 10, shades = palette.mix) => svg(tokenSegments(width, height, shades), width, height)
