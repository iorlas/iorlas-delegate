import type { Row } from '../types'
import { palette } from './theme'
import { rect, ring, svg, text } from './svg-kit'

// Cells, not pixels. Only the title shrinks; fixed budget including four gaps is 43 cells.
export const r5Grid = { inset: 1, gap: 2, height: 2, status: 11, model: 6, tokens: 14, age: 4 } as const
export const tokenLegend = ['Fresh', 'Cached', 'Output', 'Reasoning']
export const limitRing = (used: number | null, pressured = false, centered = false) => svg(
  ring(18, 18, 15, used == null ? 0 : Math.max(0, Math.min(100, used)),
    pressured ? palette.error : palette.mix[0]!, 3) +
    (centered ? text(18, 21, used == null ? '?' : `${Math.round(used)}%`, palette.label, 10)
      .replace('<text ', '<text text-anchor="middle" ') : ''), 36, 36)

// Log total length; sqrt segment weights with a 3px floor prevent cached input swallowing the other marks.
// Reasoning is part of output, so subtract it before drawing the output segment.
export const tokenBar = (t: Row['tokens']) => {
  if (t.in == null && t.out == null) return svg(
    rect(1, 8, 46, 8, 'none', 2, `stroke="${palette.inactive}" stroke-dasharray="3 3"`), 48, 24)
  const clean = (n: number | null) => n != null && Number.isFinite(n) ? Math.max(0, n) : 0
  const reasoning = Math.min(clean(t.reasoning), clean(t.out))
  const values = [clean(t.fresh), clean(t.cached), clean(t.out) - reasoning, reasoning]
  const weights = values.map(Math.sqrt)
  const total = weights.reduce((a, b) => a + b, 0)
  const active = values.filter((n) => n > 0).length
  const length = Math.max(active * 3, Math.min(48, 48 * Math.log1p(clean(t.in) + clean(t.out)) / Math.log1p(1e7)))
  let x = 0
  return svg(values.map((value, i) => {
    if (!value) return ''
    const width = 3 + (length - active * 3) * weights[i]! / total
    const mark = rect(x, 8, width, 8, palette.mix[i]!)
    x += width
    return mark
  }).join(''), 48, 24)
}
export const tooltipBelow = (index: number, length: number) => index < length / 2
