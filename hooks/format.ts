import type { Activity, Licence, Row, Spend, Tab, Tail } from '../types'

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
  return date >= yesterday ? 'yesterday' : now - stamp < 15 * 86400 ? `${Math.floor((now - stamp) / 86400)}d ago` :
    date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}
export const age = (stamp: number | null, now: number) => {
  if (stamp == null) return '—'
  const seconds = Math.max(0, now - stamp)
  return seconds < 60 ? `${Math.floor(seconds)}s` : elapsed(Math.round(seconds / 60) * 60).split(' ')[0]
}
export const working = (r: Row) => ['running', 'launching', 'queued', 'verifying'].includes(r.state)
export const appearance = (r: Row, desktop = false) => {
  const color = r.alert.level === 'problem' ? 'error' : r.alert.level === 'watch' ? 'warning' :
    working(r) ? 'claude' : r.verification_text.startsWith('✓ accepted') ? 'success' : 'muted'
  const glyph = unread(r) ? '✉' : r.stuck || r.state === 'needs-attention' ? '!' : (r.state === 'stopped' || r.state === 'owner-stopped' || r.stop_requested) ? 'Ⅱ' : r.failed ? '×' :
    working(r) ? '…' : r.state === 'done' ? '✓' : '?'
  const emoji = unread(r) ? '✉' : r.stuck || r.state === 'needs-attention' ? '⚠️' : (r.state === 'stopped' || r.state === 'owner-stopped' || r.stop_requested) ? '⏸' : r.failed ? '❌' : working(r) ? '⏳' :
    color === 'success' ? '✅' : r.state === 'done' ? '🏁' : '❔'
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
export const unread = (r: Row) => r.state === 'done' && r.delivered === false && r.section === 'Needs you' &&
  !r.verification_text.includes('rejected')
export const rowDetail = (r: Row, now: number) => {
  const activity = working(r)
    ? [r.stuck ? `stuck · no activity ${r.last_activity_at == null ? '—' : elapsed(now - r.last_activity_at)}` : '', waiting(r, now)]
        .filter(Boolean)
        .join(' · ') || r.state
    : [r.state === 'done' ? '' : r.state, r.reason].filter(Boolean).join(' · ')
  return { activity: unread(r) ? '✉ result not read yet' : r.alert.why || activity, metadata: [
    r.started_at != null ? `took ${elapsed((r.ended_at ?? now) - r.started_at)}` : '',
    !working(r) && r.harness && !modelName(r).startsWith(r.harness) ? r.harness : '', working(r) ? '' : modelName(r)
  ].filter(Boolean).join(' · ') }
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
export const licenceColor = (p: Licence) => p.level === 2 ? 'error' : p.level === 1 ? 'warning' :
  p.hollow ? 'muted' : 'success'
export const count = (value: number | null) => value == null ? '—' : value >= 1e6 ? `${+(value / 1e6).toFixed(1)}M` :
  value >= 1000 ? `${Math.round(value / 1000)}k` : String(value)
export const tabFor = (r: Row): Tab => r.section === 'Needs you' || r.section === 'Earlier' ? r.section : 'Live'
export const groups = (rows: Row[], session: string) => [...new Set(rows.map((r) => r.parent_id))].map((id) => ({
  id: id ?? 'unknown', rows: rows.filter((r) => r.parent_id === id), own: id === session
})).sort((a, b) => Number(b.own) - Number(a.own) ||
  Number(b.rows.some((r) => working(r) || r.section === 'Needs you')) -
  Number(a.rows.some((r) => working(r) || r.section === 'Needs you')))
export const tailIcon = (kind: string, desktop: boolean) => (desktop ? {
  message: '💬', command: '⚡', read: '📖', edit: '✏️', search: '🔍', test: '🧪', error: '❌', final: '🏁'
} : { message: '"', command: '$', read: 'r', edit: '+', search: '/', test: '?', error: '✕', final: '✓' })[kind] ?? '·'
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
export const tailSvg = (items: Tail[], now: number) => svg(items.length * 22,
  items.map((item, i) => `<g><title>${esc(item.text)}</title><text x="0" y="${16 + i * 22}" font-size="12">` +
    `${tailIcon(item.kind, true)} ${esc(item.text.length > 90 ? item.text.slice(0, 89) + '…' : item.text)}` +
    ` · ${relative(item.at, now)}</text></g>`).join(''))

export const rowStatus = (r: Row) => r.stop_requested || r.state === 'stopped' || r.state === 'owner-stopped' ? 'stopped' :
  r.state === 'interrupted' ? 'interrupted' : (r.state === 'needs-attention' || r.section === 'Needs you' && !r.failed) ? 'review' : r.state
export const tokenSummary = (r: Row) => `${r.tokens.in == null ? '?' : count(r.tokens.in)} in / ${r.tokens.out == null ? '?' : count(r.tokens.out)} out`
