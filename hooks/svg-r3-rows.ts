import { palette, rect, sample, svg, text } from './svg-kit'
import { operations } from './svg-timeline'
import { sessionRows } from './svg-r2-rows'
import { pulse } from './svg-r3-motion'
import { statusColor } from './svg-r3-verdict'

export const rowVariants = ['Model · 32px', 'Without model · 32px', 'Left status bar · 32px', 'Compact · 24px',
  'Working pulse / failed pill halo', 'Hover detail · 32px']
export const opsStripe = () => svg(operations.map((kind, i) =>
  rect(i * 4, kind === 4 ? 0 : 3, 2, kind === 4 ? 14 : 8, kind === 4 ? palette.error : palette.mix[kind]!)).join(''), 120, 14)
export const statusPill = (state: string, animated = false, height = 24) => {
  const color = statusColor(state), y = height / 2
  const halo = state === 'failed' && animated ? `filter="url(#glow)"` : ''
  return svg(rect(4, 3, 76, height - 6, palette.ink, 9, `stroke="${color}" ${halo}`) +
    (state === 'working' && animated ? pulse(1, 13, y) :
      `<circle cx="13" cy="${y}" r="2.5" fill="${color}"/>`) + text(20, y + 3, state, color, 9), 84, height)
}
export const rowR3Samples = rowVariants.map((caption, i) => sample(caption, 84, i === 3 ? 24 : 32,
  () => statusPill(sessionRows[i % 5]!.state, i === 4, i === 3 ? 24 : 32)))
