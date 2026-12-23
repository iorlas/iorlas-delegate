import { palette } from './theme'
import { ring, svg, text } from './svg-kit'

// Cells, not pixels. The longest supported status is "● interrupted"; only the title shrinks.
export const paneGrid = { inset: 1, gap: 2, height: 2, status: 13, model: 6, tokens: 6, age: 4 } as const
export const limitRing = (used: number | null, pressured = false, centered = false) => svg(
  ring(18, 18, 15, used == null ? 0 : Math.max(0, Math.min(100, used)),
    pressured ? palette.error : palette.mix[0]!, 3) +
    (centered ? text(18, 21, used == null ? '–' : `${Math.round(used)}%`, palette.label, 10)
      .replace('<text ', '<text text-anchor="middle" ') : ''), 36, 36)

