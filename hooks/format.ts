import type { Activity, Licence, Row, Spend } from '../types'

/** Display only: timestamps are Unix seconds; missing observations stay unknown. */
export const elapsed = (seconds: number) => {
  const s = Math.max(0, Math.floor(seconds))
  if (s >= 3600 && s < 21600) return `${Math.floor(s / 3600)}h` + (s % 3600 >= 60 ? ` ${Math.floor(s % 3600 / 60)}m` : '')
  if (s >= 60 && s < 3600) return `${Math.floor(s / 60)}m` + (s % 60 ? ` ${s % 60}s` : '')
  return s < 60 ? `${s}s` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`
}
export const relative = (stamp: number | null, now: number) => {
  if (stamp == null) return '—'
  if (now - stamp < 86400) return `${elapsed(now - stamp)} ago`
  const date = new Date(stamp * 1000)
  const today = new Date(now * 1000)
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1)
  return date >= yesterday ? 'yesterday' : date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}
export const timestamp = (stamp: number | null) =>
  stamp == null
    ? '—'
    : new Date(stamp * 1000).toLocaleString('en-US', {
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
        second: '2-digit'
      })
export const working = (r: Row) => ['running', 'launching', 'queued', 'verifying'].includes(r.state)
export const appearance = (r: Row, desktop = false) => {
  const color = r.alert.level === 'problem' ? 'error' : r.alert.level === 'watch' ? 'warning' :
    working(r) ? 'claude' : r.verification_text.startsWith('✓ accepted') ? 'success' : 'muted'
  const glyph = r.stuck ? '!' : r.state === 'stopped' ? 'Ⅱ' : r.failed ? '×' : working(r) ? '…' : r.state === 'done' ? '✓' : '?'
  const emoji = r.stuck ? '⚠️' : r.state === 'stopped' ? '⏸' : r.failed ? '❌' : working(r) ? '⏳' :
    color === 'success' ? '✅' : glyph
  return { glyph: desktop ? emoji : glyph, color: color as 'error' | 'warning' | 'claude' | 'success' | 'muted' }
}
export const waiting = (r: Row, now: number) => {
  if (r.state !== 'running') return ''
  if (!r.current && !r.waiting_on)
    return 'thinking' + (r.last_activity_at == null ? '' : ` · last activity ${elapsed(now - r.last_activity_at)} ago`)
  return (r.current ? `running ${r.current}` : `waiting on ${r.waiting_on}`) +
    (r.current_since == null ? '' : ` · ${elapsed(now - r.current_since)}`)
}
export const ownerName = (r: Row, sessionId: string) =>
  r.parent_id === sessionId
    ? 'This session'
    : r.owner_label && r.owner_label !== r.parent_id && !/^[0-9a-f]{8}-[0-9a-f-]{27}$/i.test(r.owner_label)
      ? r.owner_label
      : `Claude session · ${(r.parent_id || r.owner_label || 'unknown').slice(0, 8)}`
export const modelName = (r: Row) => [r.actual_model, r.requested, r.model].find((v) => v && v !== 'default') || '—'
export const rowDetail = (r: Row, now: number) => {
  const activity = working(r)
    ? [r.stuck ? `stuck · no activity ${r.last_activity_at == null ? '—' : elapsed(now - r.last_activity_at)}` : '', waiting(r, now)]
        .filter(Boolean)
        .join(' · ') || r.state
    : [r.state === 'done' ? '' : r.state, r.reason,
        r.started_at != null && r.ended_at != null ? `took ${elapsed(r.ended_at - r.started_at)}` : '']
        .filter(Boolean)
        .join(' · ')
  return { activity: r.alert.why || activity, metadata: [r.harness ?? '?', modelName(r)].join(' · ') }
}
const esc = (text: string) => text.replace(/[<>&"]/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' })[c]!)
const ink = '#62626c'
const colors = { error: '#c4453c', warning: '#b77b16', claude: '#c96442', success: '#3f8f5b', muted: '#888888' }
const svg = (height: number, body: string, width = 680) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}">` +
  `<style>text{font-family:system-ui,sans-serif}text:not([fill]){fill:${ink}}g:hover rect{stroke:#c96442}</style>${body}</svg>`
export const dimensions = (source: string) => {
  const match = /viewBox="0 0 (\d+) (\d+)"/.exec(source)!
  return { width: Number(match[1]), height: Number(match[2]) }
}
export const licencePills = (licences: Licence[]) => {
  const visible = licences.filter((p, i) => i < 4 || p.level > 0 || p.hollow)
  return { visible, hidden: licences.length - visible.length }
}
export const licenceColor = (p: Licence) => p.level === 2 ? 'error' : p.level === 1 ? 'warning' :
  p.hollow ? 'muted' : 'success'
export const licenceSvg = (p: Licence, width: number) => svg(28,
  `<defs><pattern id="stale" width="6" height="6" patternUnits="userSpaceOnUse">` +
  `<path d="M0 6L6 0" stroke="#88888833"/></pattern></defs><g><title>${esc(p.title)}</title>` +
  `<rect x="1" y="1" width="${width - 2}" height="26" rx="12" stroke="${colors[licenceColor(p)]}"` +
  ` fill="${p.stale ? 'url(#stale)' : p.hollow ? 'none' : '#88888812'}"/>` +
  `<text x="8" y="18" font-size="12" fill="${colors[licenceColor(p)]}" opacity="${p.stale ? 0.65 : 1}">` +
  `${esc(fitLabel(p.text, width - 16))}</text></g>`, width)
// Estimate proportional sans glyph widths so the ellipsis fits the label column.
export const fitLabel = (title: string, width = 106) => {
  const size = (c: string) => (/[ilI.,' ]/.test(c) ? 3 : /[MW@]/.test(c) ? 10 : c.charCodeAt(0) > 255 ? 12 : 6.5)
  if ([...title].reduce((sum, c) => sum + size(c), 0) <= width) return title
  let text = '',
    used = 12
  for (const c of title) {
    if (used + size(c) > width) break
    text += c
    used += size(c)
  }
  return text + '…'
}
export const spendColor = (s: { level: number; day: { hit: number | null } }) =>
  s.level === 2 ? 'error' : s.level === 1 ? 'warning' : s.day.hit == null ? 'muted' : 'success'
export const strip = (rows: Row[], activity: Activity, spend: Spend, now: number) => {
  const width = 590, height = 30 + activity.lanes.length * 20
  const x = (stamp: number) => 3 + Math.max(0, Math.min(1, (stamp - activity.start) / (activity.end - activity.start))) * 584
  const ticks = [0, 0.5, 1].map((f) => {
    const at = activity.start + (activity.end - activity.start) * f
    return `<text x="${x(at)}" y="${height - 1}" text-anchor="${f === 0 ? 'start' : f === 1 ? 'end' : 'middle'}"` +
      ` font-size="10" fill="${colors.muted}">${f === 1 ? 'now' : '-' + elapsed(activity.end - at)}</text>`
  }).join('')
  const bars = activity.lanes.map((lane, i) => lane.session_ids.map((id) => {
    const r = rows.find((r) => r.session_id === id)!
    const start = r.started_at ?? r.created_at ?? activity.start
    const end = working(r) ? now : r.ended_at ?? r.updated_at ?? start
    const left = Math.min(584, x(start)), size = Math.max(3, x(end) - left)
    const color = colors[appearance(r).color]
    const usage = r.tokens.new == null ? 'unknown new' : `${r.tokens.new.toLocaleString('en-US')} new`
    return `<g><title>${esc(r.title)} · ${elapsed(end - start)} · ${usage}</title>` +
      `<rect x="${left}" y="${20 + i * 20}" width="${size}" height="12" rx="2" fill="${color}">` +
      (working(r) ? '<animate attributeName="opacity" values="1;.45;1" dur="1.6s" repeatCount="indefinite"/>' : '') +
      '</rect></g>'
  }).join('')).join('')
  return svg(height, `<text x="587" y="12" text-anchor="end" font-size="12" fill="${colors[spendColor(spend)]}">` +
    `${esc(spend.pair)}</text>${bars}<path d="M3 ${height - 12}H587" stroke="#88888844"/>${ticks}`, width)
}
