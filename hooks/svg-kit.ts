export const palette = { success: '#34d399', warning: '#fbbf24', error: '#fb7185', inactive: '#8291ab',
  mix: ['#96a6bd', '#788ba7', '#a19bab', '#6f9c9a', '#818898'], accent: '#818cf8', ink: '#101827', paper: '#f4f6fc' }
export const colors = [palette.success, palette.warning, palette.error, palette.inactive, palette.accent]
export const lanes = ['Claude', 'Codex', 'GLM', 'Grok']
export const limits = [3, 7, 41, 88]
export const esc = (value: string | number) => String(value).replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;' })[c]!)
export const num = (value: number) => Number.isFinite(value) ? Math.round(value * 100) / 100 : 0
export const text = (x: number, y: number, value: string | number, color = palette.inactive, size = 12) =>
  `<text x="${num(x)}" y="${num(y)}" fill="${color}" font-family="sans-serif" font-size="${size}">${esc(value)}</text>`
export const title = (value: string) => `<title>${esc(value)}</title>`
export const rect = (x: number, y: number, w: number, h: number, color: string, radius = 0, extra = '') =>
  `<rect x="${num(x)}" y="${num(y)}" width="${num(w)}" height="${num(h)}" rx="${radius}" fill="${color}" ${extra}/>`
export const circle = (x: number, y: number, r: number, color: string, extra = '') =>
  `<circle cx="${num(x)}" cy="${num(y)}" r="${num(r)}" fill="${color}" ${extra}/>`
export const path = (d: string, color: string, extra = '') => `<path d="${d}" fill="${color}" ${extra}/>`
export const gradient = `<linearGradient id="gradient"><stop stop-color="${palette.accent}"/>` +
  `<stop offset="1" stop-color="${palette.success}"/></linearGradient>`
export const glow = '<filter id="glow" x="-100%" y="-100%" width="300%" height="300%">' +
  '<feGaussianBlur stdDeviation="3"/></filter>'
export const svg = (body: string, width: number, height: number) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">` +
  `<defs>${gradient}${glow}</defs>${body}</svg>`
export const ring = (x: number, y: number, r: number, value: number, color: string, width = 7, extra = '') =>
  circle(x, y, r, 'none', `stroke="${palette.inactive}" stroke-opacity=".18" stroke-width="${width}"`) +
  circle(x, y, r, 'none', `stroke="${color}" stroke-width="${width}" pathLength="100" ` +
    `stroke-dasharray="${value} ${100 - value}" transform="rotate(-90 ${x} ${y})" ${extra}`)
export type Sample = { caption: string; width: number; height: number; interactive?: boolean; build: () => string }
export type GalleryGroup = { id: string; label: string; samples: Sample[] }
export const sample = (caption: string, width: number, height: number, build: () => string, interactive = false): Sample =>
  ({ caption, width, height, build, interactive })
