import { circle, palette, path, rect, sample, svg, text } from './svg-kit'

export const verdictArt = (style: number) => {
  const light = style === 4, background = light ? palette.paper : palette.ink
  const foreground = light ? palette.ink : palette.paper
  const state = style % 3, color = [palette.success, palette.warning, palette.error][state]!
  let body = rect(0, 0, 320, 128, background, 12)
  if (style === 0 || style === 4) body += rect(0, 0, 320, 128, 'url(#gradient)', 12, 'opacity=".2"')
  if (style === 1) body += '<defs><radialGradient id="mesh"><stop stop-color="' + palette.accent +
    '"/><stop offset="1" stop-color="' + background + '" stop-opacity="0"/></radialGradient></defs>' +
    circle(70, 5, 140, 'url(#mesh)') + circle(280, 100, 140, 'url(#mesh)')
  const pattern = style === 2 ? path('M0 16 L16 0 M0 32 L32 0 M16 32 L32 16', 'none',
    `stroke="${color}" stroke-opacity=".2"`) : style === 3 ? circle(8, 8, 1.2, color, 'opacity=".3"') :
    path('M0 0 H24 V24', 'none', `stroke="${palette.inactive}" stroke-opacity=".18"`)
  if (style >= 2) body += `<defs><pattern id="pattern" width="${style === 2 ? 32 : 24}" height="${style === 2 ? 32 : 24}" ` +
    `patternUnits="userSpaceOnUse">${pattern}</pattern></defs>` + rect(0, 0, 320, 128, 'url(#pattern)', 12)
  const glyph = state === 0 ? path('M23 58 l14 15 l25 -31', 'none', `stroke="${color}" stroke-width="6"`) :
    state === 1 ? path('M43 31 l24 44 h-48 Z', 'none', `stroke="${color}" stroke-width="4"`) + text(39, 66, '!', color, 26) :
      path('M25 38 l35 35 M60 38 l-35 35', 'none', `stroke="${color}" stroke-width="6"`)
  body += glyph + text(88, 53, ['All clear', 'Needs a look', 'Action required'][state]!, foreground, 21) +
    text(88, 80, ['19 runs verified', 'Two results unread', 'One verification failed'][state]!, foreground, 12)
  return svg(body, 320, 128)
}
export const verdictSamples = ['Good: gradient header, dark', 'Watch: mesh gradients, dark', 'Problem: diagonal stripes, dark',
  'Good: subtle dots, dark', 'Watch: grid + gradient, light-safe'].map((label, i) => sample(label, 320, 128, () => verdictArt(i)))
