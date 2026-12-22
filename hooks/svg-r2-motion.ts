import { circle, colors, palette, path, rect, ring, sample, svg, text } from './svg-kit'
import { sparkLine } from './svg-r2-overlays'
import { operations } from './svg-timeline'

const animate = (attribute: string, values: string, duration: string, extra = '') =>
  `<animate attributeName="${attribute}" values="${values}" dur="${duration}" repeatCount="indefinite" ${extra}/>`
const animatedPath = (d: string, color: string, animation: string, extra = '') =>
  `<path d="${d}" fill="none" stroke="${color}" stroke-width="2" ${extra}>${animation}</path>`
export const motionR2 = (style: number) => {
  let body = ''
  if (style === 0) body = animatedPath(sparkLine(), palette.accent,
    animate('stroke-dashoffset', '100;0;0', '6s'), 'pathLength="100" stroke-dasharray="100"')
  if (style === 1) body = [0, 25, 50, 75, 100].map((v, i) => `<g opacity="0">` +
    animate('opacity', [0, 1, 2, 3, 4, 0].map((step) => step === i ? 1 : 0).join(';'), '6s', 'calcMode="discrete"') +
    text(105, 75, `${v}k`, palette.accent, 36) + '</g>').join('')
  if (style === 2) body = ['3s', '1.8s', '.9s'].map((duration, i) => `<g>` +
    animate('opacity', '.45;.9;.45', duration) + circle(50 + i * 105, 50, 12, palette.accent) + '</g>' +
    text(24 + i * 105, 92, `${[20, 70, 180][i]} tok/s`, palette.inactive, 11)).join('')
  if (style === 3) body = ring(80, 57, 33, 65, palette.accent) + text(59, 110, '65% steady', palette.inactive, 10) +
    '<g>' + animate('opacity', '.55;1;.55', '3s') + ring(230, 57, 33, 88, palette.warning) + '</g>' +
    text(206, 110, '88% breathes', palette.warning, 10)
  if (style === 4) body = circle(160, 60, 6, palette.success) +
    `<circle cx="160" cy="60" r="8" fill="none" stroke="${palette.success}">` +
    animate('r', '8;40;40', '5s', 'keyTimes="0;.35;1"') +
    animate('opacity', '.6;0;0', '5s', 'keyTimes="0;.35;1"') + '</circle>'
  if (style === 5) body = '<defs><clipPath id="sweepClip">' + rect(12, 48, 296, 24, palette.ink, 8) + '</clipPath></defs>' +
    rect(12, 48, 296, 24, palette.inactive, 8, 'opacity=".15"') + rect(12, 48, 210, 24, palette.accent, 8) +
    '<g clip-path="url(#sweepClip)"><g opacity=".2">' +
    '<animateTransform attributeName="transform" type="translate" from="-60 0" to="340 0" dur="5s" ' +
    'repeatCount="indefinite"/>' + rect(0, 48, 32, 24, palette.paper, 8) + '</g></g>'
  if (style === 6) body = '<defs><clipPath id="feedClip">' + rect(10, 40, 300, 35, palette.ink) + '</clipPath></defs>' +
    '<g clip-path="url(#feedClip)"><g><animateTransform attributeName="transform" type="translate" ' +
    'from="0 0" to="-300 0" dur="15s" repeatCount="indefinite"/>' +
    [...operations, ...operations].map((kind, i) => rect(10 + i * 10, 44, 6, 22, colors[kind]!)).join('') + '</g></g>'
  if (style === 7) body = animatedPath('M10 65 H80 L95 60 L105 67 L115 42 L126 88 L138 57 L150 65 H310',
    palette.success, animate('stroke-dashoffset', '100;0', '5s'), 'pathLength="100" stroke-dasharray="30 70"') +
    path('M10 65 H310', 'none', `stroke="${palette.inactive}" opacity=".15"`)
  if (style === 8) body = rect(100, 38, 120, 44, palette.ink, 22) + text(125, 65, 'working', palette.accent, 15) +
    `<ellipse cx="160" cy="60" rx="85" ry="40" fill="none" stroke="${palette.inactive}" opacity=".2"/>` +
    `<circle r="3" fill="${palette.accent}"><animateMotion dur="8s" repeatCount="indefinite" ` +
    'path="M245 60 A85 40 0 1 1 75 60 A85 40 0 1 1 245 60"/></circle>'
  return svg(body, 320, 120)
}
export const motionR2Samples = [
  'Draw line · new token history', 'Stepped count-up · cumulative tokens', 'Three pulse speeds · token rate',
  'Breathe only above 80% · limit pressure', 'State-change ripple · one-shot in product, loops for demo',
  'Progress shimmer · active work', 'Left-scrolling ticks · live operation feed', 'Heartbeat · live session',
  'Orbit dot · working badge'
].map((caption, i) => sample(`${caption} · prefers-reduced-motion: static in product`, 320, 120, () => motionR2(i), true))
