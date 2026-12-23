import type { Row } from '../types'
import { palette } from './theme'
import { rect, svg } from './svg-kit'

export const r5Grid = { inset: 1, gap: 2, height: 2, status: 13, model: 6, tokens: 14, age: 4 } as const
export const tokenLegend = ['Fresh', 'Cached', 'Output', 'Reasoning']

// Sqrt of the largest visible total; segment weights with a 3px floor prevent cached input swallowing the other marks.
// Reasoning is part of output, so subtract it before drawing the output segment.
export const tokenBar = (t: Row['tokens'], maximum = 5e6, split = false) => {
  if (t.in == null && t.out == null) return svg(
    rect(1, 8, 46, 8, 'none', 2, `stroke="${palette.inactive}" stroke-dasharray="3 3"`), 48, 24)
  const clean = (n: number | null) => n != null && Number.isFinite(n) ? Math.max(0, n) : 0
  const reasoning = Math.min(clean(t.reasoning), clean(t.out))
  const values = [clean(t.fresh), clean(t.cached), clean(t.out) - reasoning, reasoning]
  const weights = values.map(Math.sqrt)
  const total = weights.reduce((a, b) => a + b, 0)
  const active = values.filter((n) => n > 0).length
  const length = Math.max(3, 48 * Math.sqrt(Math.min(1, (clean(t.in) + clean(t.out)) / Math.max(1, clean(maximum)))))
  if (!split) return svg(rect(0, 8, length, 8, palette.inactive), 48, 24)
  const splitLength = Math.max(active * 3, length)
  let x = 0
  return svg(values.map((value, i) => {
    if (!value) return ''
    const width = 3 + (splitLength - active * 3) * weights[i]! / total
    const mark = rect(x, 8, width, 8, palette.mix[i]!)
    x += width
    return mark
  }).join(''), 48, 24)
}
