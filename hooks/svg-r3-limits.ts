import { palette } from './theme'
import { lanes, limits, rect, ring, sample, svg, text } from './svg-kit'
import type { Overlay } from './svg-r2-overlays'

export const projections = [12, 21, 65, 112]
export const limitCard = (index: number, style = 0) => {
  const used = limits[index]!, projected = projections[index]!, warning = used >= 80 || projected >= 100
  const color = warning ? projected >= 100 ? palette.error : palette.warning : palette.mix[0]!
  const w = 160, h = 112, radius = style === 1 ? 18 : 22, x = style === 2 ? 36 : 80, y = 43
  const gauge = ring(x, y, radius, Math.min(projected, 100), color, 3, 'opacity=".25"') +
    ring(x, y, radius, used, color, 6) + text(x - (used < 10 ? 8 : 12), y + 4, `${used}%`, palette.paper, 12)
  return svg(rect(0, 0, w, h, palette.ink, style === 3 ? 0 : 5) +
    text(10, 14, lanes[index]!, palette.paper, 11) + gauge +
    text(10, 83, `projected ${projected}%`, color, 10) +
    text(10, 102, ['resets in 4d', 'resets in 2d 4h', 'resets in 3d', 'resets in 1d'][index]!, palette.inactive, 10), w, h)
}
export const limitR3Samples: Overlay[] = Array.from({ length: 4 }, (_, style) => ({
  ...sample(['Centered ring', 'Small ring', 'Side ring', 'Square card'][style]!, 160, 112, () => limitCard(style, style)),
  hits: style === 1 ? [{ x: 0, y: 0, width: 160, height: 112, detail: 'resets in 2d 4h · projected 21%' }] : [],
  below: true, alignment: false
}))

export const thinLimit = (index: number) => svg(rect(0, 0, 145, 8, palette.ink) +
  rect(0, 0, limits[index]! * 1.45, 8, limits[index]! >= 80 ? palette.error : palette.mix[0]!), 145, 8)
