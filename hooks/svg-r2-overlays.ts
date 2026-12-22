import { colors, palette } from './theme'
import { circle, lanes, limits, path, rect, sample, svg, text } from './svg-kit'
import type { Sample } from './svg-kit'
import { states } from './svg-badge'
import { tokenLabels, tokenMix } from './svg-mix'
import { spendPoints } from './svg-spark'
import { kinds, operations } from './svg-timeline'

export type Hit = { x: number; y: number; width: number; height: number; detail: string }
export type Overlay = Sample & { hits: Hit[]; below: boolean; alignment: boolean; clamp?: boolean }
const width = 320
export const sparkLine = (w = 288, h = 64, x = 16, y = 24) => spendPoints.map((v, i) =>
  `${i ? 'L' : 'M'}${x + i * w / (spendPoints.length - 1)} ${y + h - v / 60 * h}`).join(' ')
const make = (caption: string, hits: Hit[], body: string, below = false, alignment = false, clamp = false): Overlay =>
  {
    const top = Math.max(0, Math.min(...hits.map((h) => h.y)) - 3)
    const height = Math.max(...hits.map((h) => h.y + h.height)) - top + 6
    return { ...sample(caption, width, height, () => svg(`<g transform="translate(0 -${top})">${body}</g>`, width, height)),
      hits: hits.map((h) => ({ ...h, y: h.y - top })), below, alignment, clamp }
  }
const sparkHits = spendPoints.map((v, i) => ({ x: 16 + i * 12, y: 24, width: 12, height: 64,
  detail: `Hour ${i + 1}: ${v}k tokens` }))
const sparkBody = path(sparkLine(276, 64, 22), 'none', `stroke="${palette.accent}" stroke-width="2"`) +
  spendPoints.map((v, i) => circle(22 + i * 12, 88 - v / 60 * 64, 2, palette.accent)).join('')
const ticks = operations.map((kind, i) => ({ x: 10 + i * 10, y: 44, width: 10, height: 24,
  detail: `Op ${i + 1}: ${kinds[kind]} · ${2 + i % 9}s` }))
let offset = 0
export const segmentHits: Hit[] = tokenMix.map((v, i) => {
  const hit = { x: 10 + offset * 3, y: 44, width: v * 3, height: 26, detail: `${tokenLabels[i]}: ${v}k (${v}%)` }
  offset += v
  return hit
})
export const segmentBody = segmentHits.map((h, i) => rect(h.x, h.y, h.width, h.height, colors[i]!) +
  text(h.x + 4, h.y + 17, `${['in', 'cache', 'out', 'rsn'][i]} ${tokenMix[i]}%`, palette.ink, 8)).join('')
const gauges = limits.map((v, i) => ({ x: 8 + i * 76, y: 34, width: 76, height: 42,
  detail: `${lanes[i]}: ${v}% · weekly` }))
const heat = Array.from({ length: 7 * 24 }, (_, i) => ({ x: 16 + i % 24 * 12, y: 20 + Math.floor(i / 24) * 12,
  width: 12, height: 12, detail: `Day ${Math.floor(i / 24) + 1} hour ${i % 24}: ${i * 7 % 58}k` }))
const badges = states.map((state, i) => ({ x: 5 + i * 62, y: 44, width: 62, height: 26, detail: `${state} · demo session` }))
export const overlaySamples: Overlay[] = [
  make('24 spark slots · above · hover outline', sparkHits, sparkBody),
  make('24 spark slots · below · alignment ON', sparkHits, sparkBody, true, true),
  make('30 operation slots · below', ticks, ticks.map((h, i) =>
    rect(h.x + 2, h.y, 6, h.height, colors[operations[i]!]!)).join(''), true),
  make('Four weekly limits · above', gauges, gauges.map((h, i) =>
    rect(h.x + 4, h.y, 65, 6, palette.inactive) + rect(h.x + 4, h.y, limits[i]! * .65, 6, colors[i]!) +
    text(h.x + 4, h.y + 28, `${limits[i]}%`, colors[i]!)).join('')),
  make('Four token segments · below', segmentHits, segmentBody, true),
  make('7 × 24 heat cells · hover any row', heat, heat.map((h, i) =>
    rect(h.x + 1, h.y + 1, 10, 10, palette.accent, 1, `opacity="${.15 + i * 7 % 9 / 10}"`)).join(''), false, false, true),
  make('Five badges · above', badges, badges.map((h, i) => rect(h.x + 1, h.y, 60, 26, colors[i]!, 12) +
    text(h.x + 5, h.y + 17, states[i]!, palette.ink, 8)).join(''))
]
