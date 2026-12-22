import { palette, path, rect, sample, svg, text } from './svg-kit'

export const verdictStates = ['good', 'watch', 'problem'] as const
export const statusColor = (state: string) => state === 'problem' || state === 'failed' ? palette.error :
  state === 'watch' || state === 'attention' ? palette.warning : palette.inactive
export const statusGlyph = (state: string, x = 16, y = 16) => {
  const d = state === 'good' ? `M${x} ${y + 11} l7 7 l15 -18` : state === 'watch' ?
    `M${x + 11} ${y} l12 22 h-24 Z M${x + 11} ${y + 8} v5 m0 3 v1` :
    `M${x} ${y} l22 22 m-22 0 l22 -22`
  return path(d, 'none', `stroke="${statusColor(state)}" stroke-width="2.5" stroke-linecap="round"`)
}
export const banner = (state: string, compact = false, width = 320) => {
  const h = compact ? 48 : 84, color = statusColor(state), count = state === 'good' ? 19 : state === 'watch' ? 2 : 1
  const verdict = state === 'good' ? 'All runs verified' : state === 'watch' ? 'Two results unread' : 'One run needs review'
  let body = rect(0, 0, width, h, palette.ink, 6)
  if (!compact) body += rect(0, 0, width, h, color, 6, 'opacity=".09"') + rect(0, 8, 3, h - 16, color, 1)
  body += statusGlyph(state, 13, compact ? 12 : 16) + text(47, compact ? 28 : 29, verdict, palette.paper, 13) +
    rect(width - 42, 12, 32, 23, palette.ink, 10, `stroke="${color}"`) + text(width - 32, 28, count, color, 11)
  if (!compact) body += text(47, 49, state === 'good' ? 'No action needed' : 'Open the latest result', palette.inactive, 11) +
    text(47, 67, state === 'problem' ? 'Verification failed' : 'Limits have headroom', palette.inactive, 11)
  return svg(body, width, h)
}
export const bannerR3Samples = [false, true].flatMap((compact) => verdictStates.map((state) =>
  sample(`${compact ? 'V14 compact' : 'V11 tint + accent'} · ${state}`, 320, compact ? 48 : 84, () => banner(state, compact))))
