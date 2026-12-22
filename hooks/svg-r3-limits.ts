import { lanes, limits, palette, rect, ring, sample, svg, text } from './svg-kit'
import type { Overlay } from './svg-r2-overlays'

export const projections = [12, 21, 65, 112]
export const limitCard = (index: number, style = 0) => {
  const used = limits[index]!, projected = projections[index]!, warning = used >= 80 || projected > 100
  const color = warning ? projected > 100 ? palette.error : palette.warning : palette.mix[0]!
  const w = 160, h = 112, radius = style === 1 ? 22 : 27, x = style === 2 ? 36 : 80, y = 36
  let gauge = ring(x, y, radius, Math.min(projected, 100), color, 3, 'opacity=".25" stroke-dashoffset="-2"') +
    ring(x, y, radius, used, color, 6) + text(x - (used < 10 ? 8 : 12), y + 4, `${used}%`, palette.paper, 12)
  if (used >= 80) gauge = '<g><animate attributeName="opacity" values=".6;1;.6" dur="3s" repeatCount="indefinite"/>' +
    gauge + '</g>'
  if (style === 2) gauge += text(76, 32, lanes[index]!, palette.paper, 12) + text(76, 50, 'weekly', palette.inactive, 10)
  return svg(rect(0, 0, w, h, palette.ink, style === 3 ? 0 : 5) + gauge +
    text(10, 83, `${lanes[index]} · ${used}% → ${projected}%`, color, 10) +
    text(10, 102, ['resets in 4d', 'resets in 2d 4h', 'resets in 3d', 'resets in 1d'][index]!, palette.inactive, 10), w, h)
}
export const limitR3Samples: Overlay[] = Array.from({ length: 4 }, (_, style) => ({
  ...sample(['Centered ring', 'Small ring', 'Side ring', 'Square card'][style]!, 160, 112, () => limitCard(style, style)),
  hits: style === 1 ? [{ x: 0, y: 0, width: 160, height: 112, detail: 'resets in 2d 4h · projected 21%' }] : [],
  below: true, alignment: false
}))

export const thinLimit = (index: number) => svg(rect(0, 0, 145, 8, palette.ink) +
  rect(0, 0, limits[index]! * 1.45, 8, limits[index]! >= 80 ? palette.error : palette.mix[0]!), 145, 8)
