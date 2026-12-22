import { palette } from './theme'
import { circle, rect, sample, svg, text } from './svg-kit'

export const states = ['done', 'working', 'failed', 'stopped', 'attention']
const stateColors = [palette.success, palette.accent, palette.error, palette.inactive, palette.warning]
export const badges = (style: number) => svg([false, true].map((filled, row) =>
  states.map((state, i) => {
    const x = 6 + i * 106, y = 14 + row * 52, color = stateColors[i]!
    const fill = filled ? color : 'none', stroke = `stroke="${color}" stroke-width="1.5"`
    let shape = rect(x, y, 98, 30, fill, 15, stroke)
    if (style === 4) shape = circle(x + 12, y + 15, 9, 'none', `stroke="${color}" stroke-width="2"`) +
      circle(x + 12, y + 15, 4, color) + (filled ? rect(x + 26, y, 72, 30, color, 4, 'opacity=".18"') : '')
    const labelColor = filled && style !== 4 ? palette.ink : color
    return shape + (style === 0 ? circle(x + 12, y + 15, 3, labelColor) : '') +
      text(x + (style === 4 ? 28 : 22), y + 19, state, labelColor, 10)
  }).join('')).join('') + text(8, 128, 'Top: outlined / bottom: filled'), 540, 140)
export const badgeSamples = [['Pill + dot', 0], ['Ring dot + label', 4]].map(([label, i]) =>
  sample(`${label}; all five states, outlined / filled`, 540, 140, () => badges(Number(i))))
