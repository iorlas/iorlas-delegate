import { palette } from './theme'
import { circle, path, rect, sample, svg, text, title } from './svg-kit'

const animate = (attribute: string, values: string, duration = '1.6s', extra = '') =>
  `<animate attributeName="${attribute}" values="${values}" dur="${duration}" repeatCount="indefinite" ${extra}/>`
export const motion = (style: number) => {
  let body = ''
  if (style === 0) body = [0, 1, 2].map((i) => `<circle cx="${115 + i * 25}" cy="50" r="6" fill="${palette.accent}">` +
    animate('cy', '50;35;50', '1.2s', `begin="${i * .16}s"`) + '</circle>').join('')
  if (style === 1) body = `<circle cx="140" cy="50" r="10" fill="none" stroke="${palette.success}">` +
    animate('r', '8;35') + animate('opacity', '1;0') + '</circle>' + circle(140, 50, 6, palette.success)
  if (style === 2) body = [0, 1, 2, 3, 4].map((i) => `<rect x="${105 + i * 15}" y="30" width="8" height="30" ` +
    `rx="4" fill="${palette.accent}">${animate('height', '10;40;10', '1s', `begin="${i * .12}s"`)}` +
    animate('y', '50;20;50', '1s', `begin="${i * .12}s"`) + '</rect>').join('')
  if (style === 3) body = `<g>${path('M140 23 A27 27 0 1 1 113 50', 'none',
    `stroke="url(#gradient)" stroke-width="5" stroke-linecap="round"`)}` +
    '<animateTransform attributeName="transform" type="rotate" from="0 140 50" to="360 140 50" ' +
    'dur="1.4s" repeatCount="indefinite"/></g>'
  if (style === 4) body = `<circle cx="70" cy="50" r="13" fill="${palette.success}" filter="url(#glow)">` +
    animate('opacity', '.2;1;.2', '2.4s') + '</circle>' + circle(70, 50, 5, palette.success) +
    rect(120, 25, 150, 50, palette.inactive, 5, 'opacity=".12"') +
    `<rect x="125" y="26" width="3" height="48" fill="${palette.accent}">` + animate('x', '125;265;125', '2.4s') + '</rect>'
  return svg(title('Working: animated activity indicator') + body + text(110, 98, 'Working'), 300, 110)
}
export const motionSamples = ['Bouncing dots', 'Expanding ring', 'Equalizer bars', 'Spinner arc',
  'Breathing glow + scanning line'].map((label, i) => sample(label, 300, 110, () => motion(i), true))
