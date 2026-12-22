import { palette } from './theme'
import { circle, path, rect, ring, sample, svg, text } from './svg-kit'
import { sparkLine } from './svg-r2-overlays'

export const calmBanner = (style: number, alert = false) => {
  const color = alert ? palette.error : palette.inactive, h = style === 3 ? 44 : 84
  let body = rect(4, 4, 312, h - 8, palette.ink, 8, style === 1 ? `stroke="${color}"` : '')
  if (style === 0) body += rect(4, 4, 312, h - 8, color, 8, 'opacity=".12"') + rect(4, 12, 3, h - 24, color, 1)
  if (style === 2) body += rect(4, 4, 48, h - 8, color, 8, 'opacity=".16"')
  body += text(18, style === 3 ? 29 : 45, '!', color, 20) +
    text(style === 2 ? 64 : 48, style === 3 ? 28 : 37, 'One run needs review', palette.paper, style === 3 ? 13 : 16)
  if (style !== 3) body += text(style === 2 ? 64 : 48, 59, 'Verification failed · open result', palette.inactive, 11)
  return body
}
export const pairArt = (style: number, alert: boolean) => {
  const color = alert ? palette.error : palette.inactive
  // Glow is a halo behind exactly one problem mark; ordinary marks stay flat.
  const halo = alert ? circle(280, 22, 4, color, 'filter="url(#glow)" opacity=".6"') : ''
  let body = halo + circle(280, 22, 3, color)
  if (style === 0) body += ring(70, 65, 37, 88, color) + text(50, 70, '88%', color, 16)
  if (style === 1) body += rect(12, 50, 280, 20, palette.inactive, 5, 'opacity=".15"') +
    rect(12, 50, 275, 20, color, 5, 'opacity=".25"') + rect(12, 54, 220, 12, palette.accent, 4) +
    text(12, 94, '79% now → 98% projected', color)
  if (style === 2) body += path(`${sparkLine()} L304 100 L16 100 Z`, palette.accent, 'opacity=".12"') +
    path(sparkLine(), 'none', `stroke="${color}" stroke-width="2"`)
  if (style === 3) body += rect(50, 42, 210, 36, palette.ink, 18, `stroke="${color}"`) +
    text(72, 65, 'attention · 1 result', color, 15)
  if (style === 4) body += calmBanner(0, alert)
  return svg(body, 320, 120)
}
export const pairSamples = ['Ring gauge', 'Ghost projection', 'Sparkline area', 'Pill badge', 'Verdict banner']
  .flatMap((caption, i) => [false, true].map((alert) => sample(`${caption} · ${alert ? 'alert halo only' : 'flat muted'}`,
    320, 120, () => pairArt(i, alert))))
export const calmSamples = ['Tint + left accent', 'Outline + status glyph', 'Split glyph block + text', 'Compact one-line']
  .map((caption, i) => sample(`Calm: ${caption}`, 320, i === 3 ? 44 : 84, () => svg(calmBanner(i), 320, i === 3 ? 44 : 84)))
