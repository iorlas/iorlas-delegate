import { palette } from './theme'
import { lanes, rect, sample, svg, text } from './svg-kit'
import { tokenLabels, tokenMix, tokenBar } from './svg-mix'
import { donut as donutArt } from './svg-r2-mix'
import type { Hit, Overlay } from './svg-r2-overlays'

const legend = (x: number, y: number) => tokenMix.map((v, i) =>
  rect(x, y + i * 19 - 9, 6, 6, palette.mix[i]!) +
  text(x + 12, y + i * 19, `${tokenLabels[i]} ${v}k · ${v}%`, palette.label, 10)).join('')
const donut = (x: number, y: number, radius: number, value?: number) => donutArt(x, y, radius,
  { shares: value === undefined ? tokenMix : [value, 100 - value], shades: palette.mix, strokeWidth: 9, rotation: -90 })
export const mixR3 = (style: number): Overlay => {
  const hits: Hit[] = []
  let body = '', width = 320, height = 110, offset = 0
  if (style === 0) {
    body = tokenMix.map((v, i) => {
      const x = offset * 3 + 10
      hits.push({ x, y: 0, width: v * 3, height: 18, detail: `${tokenLabels[i]} ${v}k · ${v}%` })
      offset += v
      return rect(x, 0, v * 3, 18, palette.mix[i]!)
    }).join('') + legend(10, 36)
  }
  if (style === 1) body = donut(65, 52, 40) + text(42, 57, '100k', palette.label, 18) + legend(135, 25)
  if (style === 2) {
    height = 88
    body = lanes.map((lane, i) => donut(39 + i * 80, 32, 23, tokenMix[i]) +
      text(27 + i * 80, 36, `${tokenMix[i]}%`, palette.label, 11) +
      text(17 + i * 80, 76, lane, palette.inactive, 10)).join('')
  }
  if (style === 3) {
    height = 96
    body = Array.from({ length: 7 }, (_, day) => {
      const shares = [25 + day * 3, 40 - day * 2, 20, 15 - day]
      let y = 0
      hits.push({ x: 10 + day * 44, y: 0, width: 32, height: 72,
        detail: `Day ${day + 1}: ${shares.join('/')}% · ${80 + day * 5}k` })
      return shares.map((v, i) => {
        const mark = rect(10 + day * 44, y, 32, v * .72, palette.mix[i]!)
        y += v * .72
        return mark
      }).join('') + text(15 + day * 44, 90, `D${day + 1}`, palette.inactive, 10)
    }).join('')
  }
  if (style === 4) {
    height = 84
    const tiles = [[0, 0, 120, 80], [122, 0, 90, 80], [214, 0, 106, 40], [214, 42, 49, 38], [265, 42, 55, 38]]
    body = tiles.map(([x, y, w, h], i) => {
      const v = [40, 30, 15, 7, 8][i]!
      hits.push({ x: x!, y: y!, width: w!, height: h!, detail: `${[...tokenLabels, 'other'][i]} ${v}k · ${v}%` })
      return rect(x!, y!, w!, h!, palette.mix[i]!, 2) + text(x! + 5, y! + 22, `${v}k`, palette.ink, 11)
    }).join('')
  }
  if (style === 5) { width = 100; height = 10 }
  const caption = ['U1 · value legend + segment hover', 'U3 · total + value legend', 'U8 · four centered shares',
    'U7 · seven days + column hover', 'U5 · five tiles + hover', '100 × 10 inline mix'][style]!
  return { ...sample(caption, width, height, () => style === 5 ? tokenBar() : svg(body, width, height)),
    hits, below: true, alignment: false }
}
export const mixR3Samples = Array.from({ length: 6 }, (_, i) => mixR3(i))

export const tokenBarOverlay = (width = 80, height = 8): Overlay => {
  let offset = 0
  return { ...sample('Token mix · hover for legend', width, height, () => tokenBar(width, height)),
    hits: tokenMix.map((value, i) => {
      const hit = { x: offset * width / 100, y: 0, width: value * width / 100, height,
        detail: `${tokenLabels[i]} · ${value}k · ${value}%` }
      offset += value
      return hit
    }), below: true, alignment: false }
}
