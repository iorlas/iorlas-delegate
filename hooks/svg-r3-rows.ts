import type { Scheme } from './theme'
import { palette, palettes, statusColor } from './theme'
import { rect, sample, svg, text } from './svg-kit'
import { operations } from './svg-timeline'
import { sessionRows } from './svg-r2-rows'
import { pulse } from './svg-r3-motion'

export const rowVariants = ['Model · 32px', 'Without model · 32px', 'Left status bar · 32px', 'Compact · 24px',
  'Hover detail · 32px']
export const opsStripe = () => svg(operations.map((kind, i) =>
  rect(i * 4, kind === 4 ? 0 : 3, 2, kind === 4 ? 14 : 8, kind === 4 ? palette.error : palette.mix[kind]!)).join(''), 120, 14)
export const statusPill = (state: string, height = 24, scheme?: Scheme) => {
  const preview = scheme ? palettes[scheme] : undefined
  const color = preview?.[state as 'done' | 'working' | 'failed' | 'stopped' | 'attention'] ?? statusColor(state)
  const y = height / 2
  return svg(rect(4, 3, 76, height - 6, state === 'failed' ? preview?.failure ?? palette.ink : preview?.surface ?? palette.ink, 9) +
    (state === 'failed' ? (preview ? '' : rect(4, 3, 76, height - 6, color, 9, 'opacity=".18"')) +
      rect(4, 3, 2, height - 6, color) : '') +
    (state === 'working' ? pulse(1, 13, y, color) :
      `<circle cx="13" cy="${y}" r="2.5" fill="${color}"/>`) + text(20, y + 3, state, color, 9), 84, height)
}
export const rowR3Samples = rowVariants.map((caption, i) => sample(caption, 84, i === 3 ? 24 : 32,
  () => statusPill(sessionRows[i % 5]!.state, i === 3 ? 24 : 32)))
