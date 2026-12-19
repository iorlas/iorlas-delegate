import type { Row } from '../types'

/** Display only: timestamps are Unix seconds; missing observations stay unknown. */
export const compact = (value: number | null) => value == null ? '—' :
  new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(value).replace('K', 'k')
export const cost = (value: number | null) => value == null ? '—' : `$${value.toFixed(2)}`
export const elapsed = (seconds: number) => {
  const s = Math.max(0, Math.floor(seconds))
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`
}
export const relative = (stamp: number | null, now: number) => {
  if (stamp == null) return '—'
  if (now - stamp < 86400) return elapsed(now - stamp)
  const date = new Date(stamp * 1000)
  const today = new Date(now * 1000)
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1)
  return date >= yesterday ? 'yesterday' : date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}
export const timestamp = (stamp: number | null) => stamp == null ? '—' :
  new Date(stamp * 1000).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' })
export const tokens = (values: { in: number | null; cached: number | null; out: number | null }) =>
  `${compact(values.in)} in · ${compact(values.cached)} cached · ${compact(values.out)} out`

export const SLOW_AFTER = { model: 10, command: 60, tool: 60 } as const
export const working = (r: Row) => ['running', 'launching', 'queued', 'verifying'].includes(r.state)
export const appearance = (r: Row, now: number, desktop = false) => {
  const age = r.current_since == null ? null : Math.max(0, now - r.current_since)
  const style = (glyph: string, emoji: string, color: 'error' | 'warning' | 'claude' | 'success', label: string) =>
    ({ glyph: desktop ? emoji : glyph, color, label })
  if (r.stuck) return style('!', '⚠️', 'error', 'stuck')
  if (r.state === 'stopped' || r.state === 'paused') return style('Ⅱ', '⏸', 'warning', r.state)
  if (r.failed) return style('×', '❌', 'error', r.state)
  if (r.issues) return style('!', '⚠️', 'warning', 'done · issues')
  if (r.state === 'queued') return style('◷', '🕓', 'claude', 'queued')
  if (working(r)) return style('…', '⏳',
    r.waiting_on && age != null && age > SLOW_AFTER[r.waiting_on] ? 'warning' : 'claude', r.state)
  return r.state === 'done' ? style('✓', '✅', 'success', 'Completed') : style('?', '❓', 'warning', r.state)
}
export const waiting = (r: Row, now: number) => r.state === 'running'
  ? `${r.current ? `running ${r.current}` : r.waiting_on ? `waiting on ${r.waiting_on}` : 'Activity unavailable'} · ${r.current_since == null ? '—' : elapsed(now - r.current_since)}`
  : ''
export const totalTokens = (r: Row) => r.tokens.in == null && r.tokens.out == null ? null : (r.tokens.in ?? 0) + (r.tokens.out ?? 0)
export const shownTokens = (rows: Row[]) => {
  if (!rows.some(r => totalTokens(r) != null)) return '—'
  const total = rows.reduce((sum, r) => sum + (totalTokens(r) ?? 0), 0)
  const incomplete = rows.some(r => r.tokens.in == null || r.tokens.out == null || r.usage_incomplete)
  return `${compact(total)}${incomplete ? '+' : ''}`
}
const esc = (text: string) => text.replace(/[<>&"]/g, c => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' })[c]!)
const ink = '#62626c'
const colors = { error: '#c4453c', warning: '#b77b16', claude: '#c96442', success: '#3f8f5b' }
const svg = (height: number, body: string) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 ${height}"><style>text{font-family:system-ui,sans-serif;fill:${ink}}g:hover rect{stroke:#c96442}</style>${body}</svg>`
export const dimensions = (source: string) => {
  const match = /viewBox="0 0 (\d+) (\d+)"/.exec(source)!
  return { width: Number(match[1]), height: Number(match[2]) }
}
export const dashboard = (rows: Row[], now: number) => {
  const total = shownTokens(rows)
  const values = [String(rows.filter(working).length), String(rows.filter(r => r.section === 'NEEDS ATTENTION').length), total]
  const tiles = ['Working', 'Need you', 'Tokens · shown set · in + out'].map((label, i) =>
    `<g><title>${label}${i === 2 && total.endsWith('+') ? ' · incomplete' : ''}</title><rect x="${i * 226}" y="2" width="218" height="64" rx="12" fill="#88888812"/><text x="${i * 226 + 14}" y="22" font-size="12">${label}</text><text x="${i * 226 + 14}" y="54" font-size="28" font-weight="600">${values[i]}</text></g>`).join('')
  const buckets = Array<number>(24).fill(0)
  for (const r of rows) {
    if (r.started_at == null) continue
    const index = Math.floor((now - r.started_at) / 900)
    if (index >= 0 && index < 24) buckets[23 - index]!++
  }
  const max = Math.max(1, ...buckets)
  const bars = buckets.map((n, i) => {
    const height = n / max * 26
    return `<rect x="${10 + i * 28}" y="${126 - height}" width="18" height="${height}" rx="3" fill="#7a5cff"><title>${n} starts</title></rect>`
  }).join('')
  return svg(130, `${tiles}<text x="10" y="86" font-size="12">Session starts · last 6h · 15m buckets</text>${bars}`)
}
export const timelineRows = (rows: Row[]) => rows.filter(r => r.started_at != null && (r.state === 'running' || r.ended_at != null))
  .sort((a, b) => Number(b.state === 'running') - Number(a.state === 'running') || b.started_at! - a.started_at!)
export const timeline = (rows: Row[], now: number) => {
  const items = timelineRows(rows).slice(0, 8)
  const start = Math.min(now - 60, ...items.map(r => r.started_at!))
  const end = Math.max(now, ...items.map(r => r.ended_at ?? now))
  const x = (stamp: number) => 120 + (stamp - start) / (end - start) * 540
  const bars = items.map((r, i) => {
    const finish = r.state === 'running' ? now : r.ended_at!
    const width = Math.max(1, x(Math.max(r.started_at!, finish)) - x(r.started_at!))
    const color = colors[appearance(r, now).color]
    return `<g><title>${esc(r.title || r.session_id)} · ${esc(r.state)} · ${timestamp(r.started_at)} → ${r.state === 'running' ? 'now' : timestamp(finish)} · ${elapsed(finish - r.started_at!)}</title><text x="4" y="${48 + i * 29}" font-size="12">${esc((r.title || r.session_id).slice(0, 15))}</text><rect x="${x(r.started_at!)}" y="${34 + i * 29}" width="${width}" height="20" rx="6" fill="${color}">${r.state === 'running' ? '<animate attributeName="opacity" values="1;.45;1" dur="1.6s" repeatCount="indefinite"/>' : ''}</rect></g>`
  }).join('')
  return svg(42 + items.length * 29, `<text x="120" y="18" font-size="12">${esc(timestamp(start))}</text><text x="660" y="18" text-anchor="end" font-size="12">now</text>${bars}`)
}
export const counts = (rows: Row[]) => `${rows.filter(r => r.section === 'NEEDS ATTENTION').length} need you · ${rows.filter(r => r.section === 'ACTIVE').length} working · ${rows.filter(r => r.section === 'RECENT').length} done`
