import { palette } from './theme'
import { circle, rect, sample, svg } from './svg-kit'

export const pulseSpeeds = ['3s', '1.8s', '.9s']
export const pulse = (speed: number, x = 8, y = 8, color = palette.accent) => `<g>` +
  `<animate attributeName="opacity" values=".4;1;.4" dur="${pulseSpeeds[speed % 3]}" repeatCount="indefinite"/>` +
  circle(x, y, 3, color) + '</g>'
export const pulseDrawing = (speed: number) => svg(pulse(speed), 16, 16)
export const ripple = () => svg([1, 'indefinite'].map((repeat, i) => circle(50 + i * 120, 30, 4, palette.inactive) +
  `<circle cx="${50 + i * 120}" cy="30" r="6" fill="none" stroke="${palette.inactive}">` +
  `<animate attributeName="r" values="6;26" dur="2s" repeatCount="${repeat}" fill="freeze"/>` +
  `<animate attributeName="opacity" values=".8;0" dur="2s" repeatCount="${repeat}" fill="freeze"/></circle>`).join(''), 240, 60)
export const newRowFade = (width = 680) => svg(`<g>` +
  '<animate attributeName="opacity" values=".3;0" dur="2s" repeatCount="1" fill="freeze"/>' +
  rect(0, 0, width, 32, palette.mix[0]!, 3) + '</g>', width, 32)
export const motionR3Samples = [sample('One-shot ripple (left) / looping (right)', 240, 60, ripple),
  sample('New row · 2s highlight fade', 680, 32, () => newRowFade()),
  ...pulseSpeeds.map((speed, i) => sample(`W3 · state speed ${speed}`, 16, 16, () => pulseDrawing(i)))]
