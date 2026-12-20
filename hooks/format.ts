import type { Limit, Row } from '../types'

/** Display only: timestamps are Unix seconds; missing observations stay unknown. */
export const compact = (value: number | null) =>
  value == null ? '—' : new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(value).replace('K', 'k')
export const cost = (value: number | null) => (value == null ? '—' : `$${value.toFixed(2)}`)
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
export const tokens = (v: Row['tokens']) =>
  `${compact(v.new)} new · fresh ${compact(v.fresh)} · out ${compact(v.out)} · cached ${compact(v.cached)}` +
  ` (hit ${v.in ? Math.round((v.cached ?? 0) / v.in * 100) + '%' : '—'})`

export const SLOW_AFTER = { model: 10, command: 60, tool: 60 } as const
export const working = (r: Row) => ['running', 'launching', 'queued', 'verifying'].includes(r.state)
export const appearance = (r: Row, now: number, desktop = false) => {
  const age = r.current_since == null ? null : Math.max(0, now - r.current_since)
  const style = (glyph: string, emoji: string, color: 'error' | 'warning' | 'claude' | 'success', label: string) => ({
    glyph: desktop ? emoji : glyph,
    color,
    label
  })
  if (r.stuck) return style('!', '⚠️', 'error', 'stuck')
  if (r.state === 'stopped') return style('Ⅱ', '⏸', 'warning', r.state)
  if (r.failed) return style('×', '❌', 'error', r.state)
  if (r.state === 'queued') return style('◷', '🕓', 'claude', 'queued')
  if (working(r)) return style('…', '⏳', r.waiting_on && age != null && age > SLOW_AFTER[r.waiting_on] ? 'warning' : 'claude', r.state)
  return r.state === 'done' ? style('✓', '✅', 'success', 'Completed') : style('?', '❓', 'warning', r.state)
}
export const waiting = (r: Row, now: number) => {
  if (r.state !== 'running') return ''
  if (!r.current && !r.waiting_on)
    return 'thinking' + (r.last_activity_at == null ? '' : ` · last activity ${elapsed(now - r.last_activity_at)} ago`)
  return (r.current ? `running ${r.current}` : `waiting on ${r.waiting_on}`) +
    (r.current_since == null ? '' : ` · ${elapsed(now - r.current_since)}`)
}
export const shownTokens = (rows: Row[]) => rows.some((r) => r.tokens.new != null)
  ? compact(rows.reduce((sum, r) => sum + (r.tokens.new ?? 0), 0)) : '—'
export const bySection = (rows: Row[]) => ({
  'NEEDS ATTENTION': rows.filter((r) => r.section === 'NEEDS ATTENTION'),
  ACTIVE: rows.filter((r) => r.section === 'ACTIVE'), RECENT: rows.filter((r) => r.section === 'RECENT')
})
export const attentionKey = (r: Row) => JSON.stringify([r.host, r.parent_id, r.session_id, r.state, r.stuck, r.started_at, r.ended_at])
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
  const failed = r.state === 'done' ? r.problems?.map((p) => /^(\d+) of (\d+) commands failed$/.exec(p))
    .find((m) => m && Number(m[1]) / Number(m[2]) >= 0.25)?.[1] : null
  const metadata = [
    r.harness ?? '?',
    modelName(r),
    r.state === 'running' && r.tokens.new == null ? '' : `${compact(r.tokens.new)} new`,
    failed ? `${failed} failed cmds` : ''
  ]
    .filter(Boolean)
    .join(' · ')
  return { activity, metadata }
}
const esc = (text: string) => text.replace(/[<>&"]/g, (c) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' })[c]!)
const ink = '#62626c'
const colors = { error: '#c4453c', warning: '#b77b16', claude: '#c96442', success: '#3f8f5b' }
const svg = (height: number, body: string) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 ${height}">` +
  `<style>text{font-family:system-ui,sans-serif}text:not([fill]){fill:${ink}}g:hover rect{stroke:#c96442}</style>${body}</svg>`
export const dimensions = (source: string) => {
  const match = /viewBox="0 0 (\d+) (\d+)"/.exec(source)!
  return { width: Number(match[1]), height: Number(match[2]) }
}
export const pressingLimit = (limits: Limit[]) => {
  const projected = limits.filter((l) => l.projected_pct != null), fresh = projected.filter((l) => l.fresh)
  return (fresh.length ? fresh : projected)
    .reduce<Limit | undefined>((held, l) => !held || l.projected_pct! > held.projected_pct! ? l : held, undefined) ?? limits[0]
}
export const limitWindow = (l: Limit) =>
  l.window_minutes >= 10080 ? 'weekly' : l.window_minutes % 60 === 0 ? `${l.window_minutes / 60}h` : `${l.window_minutes}m`
export const limitLine = (l: Limit) =>
  `Limit ${l.source} ${limitWindow(l)} ${Math.round(l.used_pct)}%` +
  (l.projected_pct == null ? '' : ` · projected ${Math.round(l.projected_pct)}%`)
const limitTitle = (l: Limit, now: number) => {
  const minutes = l.resets_at == null ? null : Math.max(0, Math.ceil((l.resets_at - now) / 60))
  const reset = minutes == null ? 'reset unknown' : `resets in ${Math.floor(minutes / 60)}h ${minutes % 60}m`
  return `used ${Math.round(l.used_pct)}% · ${reset}` +
    (l.projected_pct == null ? '' : ` · projected ${Math.round(l.projected_pct)}% at reset`)
}
const limitRing = (limits: Limit[], now: number) => {
  const l = pressingLimit(limits)
  if (!l) return ''
  const color = l.pace === 'healthy' ? colors.success : l.pace === 'watch' ? colors.warning :
    ['will-run-out', 'exhausted now'].includes(l.pace) ? colors.error : '#888888'
  const title = [limitTitle(l, now), ...limits.filter((other) => other !== l)
    .map((other) => `${other.source} · ${limitWindow(other)} · ${limitTitle(other, now)}`)].join('\n')
  return `<g><title>${esc(title)}</title><rect x="438" y="2" width="240" height="64" rx="12" fill="#88888812"/>` +
    `<g><circle cx="472" cy="34" r="25" fill="none" stroke="#88888833" stroke-width="5"/>` +
    `<circle cx="472" cy="34" r="25" fill="none" stroke="${color}" stroke-width="5" pathLength="100"` +
    ` stroke-dasharray="${Math.min(100, Math.max(0, l.used_pct))} 100" transform="rotate(-90 472 34)"/>` +
    `<text x="472" y="39" text-anchor="middle" font-size="14" fill="${color}">${Math.round(l.used_pct)}%</text>` +
    `<text x="510" y="28" font-size="12">${esc(fitLabel(`${l.source} · ${limitWindow(l)}`, 154))}</text>` +
    (!l.fresh ? `<text x="510" y="49" font-size="12" fill="#888888">` +
      `${l.age >= 3600 ? Math.round(l.age / 3600) + 'h' : elapsed(l.age)} old</text>` : '') +
    `</g></g>`
}
export const dashboard = (rows: Row[], now: number, limits: Limit[] = []) => {
  const total = shownTokens(rows)
  const groups = bySection(rows)
  const values = [String(groups.ACTIVE.length), String(groups['NEEDS ATTENTION'].length), total]
  const incomplete = rows.some((r) => r.tokens.in == null || r.tokens.out == null || r.usage_incomplete)
  const tileColors = [Number(values[0]) ? colors.claude : ink, Number(values[1]) ? colors.warning : colors.success, ink]
  const step = limits.length ? 146 : 226
  const input = rows.reduce((sum, r) => sum + (r.tokens.in ?? 0), 0)
  const output = rows.reduce((sum, r) => sum + (r.tokens.out ?? 0), 0)
  const cached = rows.reduce((sum, r) => sum + (r.tokens.cached ?? 0), 0)
  const tokenTitle = ` · total in + out ${compact(input + output)} · cache hit ${input ? Math.round(cached / input * 100) + '%' : '—'}`
  const tiles = ['Working', 'Need you', 'New tokens · shown']
    .map(
      (label, i) =>
        `<g><title>${label}${i === 2 ? tokenTitle + (incomplete ? ' · incomplete' : '') : ''}</title>` +
        `<rect x="${i * step}" y="2" width="${step - 8}" height="64" rx="12" fill="#88888812"/>` +
        `<text x="${i * step + 14}" y="22" font-size="12">${label}</text>` +
        `<text x="${i * step + 14}" y="54" font-size="28" font-weight="600" fill="${tileColors[i]}"` +
        ` opacity="${i === 1 && !Number(values[1]) ? '.65' : '1'}">${values[i]}</text></g>`
    )
    .join('')
  const buckets = Array<number>(24).fill(0)
  for (const r of rows) {
    if (r.started_at == null) continue
    const index = Math.floor((now - r.started_at) / 900)
    if (index >= 0 && index < 24) buckets[23 - index]!++
  }
  const max = Math.max(1, ...buckets)
  const bars = buckets
    .map((n, i) => {
      const height = (n / max) * 26
      return (
        `<rect x="${10 + i * 28}" y="${n ? 126 - height : 124}" width="18" height="${n ? height : 2}"` +
        ` rx="${n ? 3 : 1}" fill="${n ? '#7a5cff' : '#7a5cff44'}"><title>${n} starts</title></rect>`
      )
    })
    .join('')
  return svg(
    130,
    `${tiles}${limitRing(limits, now)}<text x="10" y="86" font-size="12">Session starts · last 6h · 15m buckets</text>` +
      `<line x1="10" x2="672" y1="126" y2="126" stroke="#88888844"/>${bars}`
  )
}
export const timelineRows = (rows: Row[]) =>
  rows
    .filter((r) => r.started_at != null && (r.state === 'running' || r.ended_at != null))
    .sort((a, b) => Number(b.state === 'running') - Number(a.state === 'running') || b.started_at! - a.started_at!)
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
export const timeline = (rows: Row[], now: number) => {
  const items = timelineRows(rows).slice(0, 8)
  const start = Math.min(now - 60, ...items.map((r) => r.started_at!))
  const end = Math.max(now, ...items.map((r) => r.ended_at ?? now))
  // Reserve room after the longest bar for duration and tokens.
  const x = (stamp: number) => 120 + ((stamp - start) / (end - start)) * 436
  const height = 42 + items.length * 29
  const ticks = [0, 1 / 3, 2 / 3, 1]
    .map((f) => {
      const stamp = start + (end - start) * f
      return (
        `<line x1="${x(stamp)}" x2="${x(stamp)}" y1="26" y2="${height - 8}" stroke="#88888822"/>` +
        `<text x="${x(stamp)}" y="18" text-anchor="middle" font-size="12">${f === 1 ? 'now' : '-' + elapsed(now - stamp)}</text>`
      )
    })
    .join('')
  const bars = items
    .map((r, i) => {
      const finish = r.state === 'running' ? now : r.ended_at!
      const width = Math.max(1, x(Math.max(r.started_at!, finish)) - x(r.started_at!))
      const color = colors[appearance(r, now).color]
      return (
        `<g><title>${esc(r.title || r.session_id)} · ${esc(r.state)} · ${timestamp(r.started_at)} → ` +
        `${r.state === 'running' ? 'now' : timestamp(finish)} · ${elapsed(finish - r.started_at!)}</title>` +
        `<svg x="4" y="${34 + i * 29}" width="108" height="22"><text y="14" font-size="12">` +
        `${esc(fitLabel(r.title || r.session_id))}</text></svg>` +
        `<rect x="${x(r.started_at!)}" y="${34 + i * 29}" width="${width}" height="20" rx="6" fill="${color}">` +
        (r.state === 'running' ? '<animate attributeName="opacity" values="1;.45;1" dur="1.6s" repeatCount="indefinite"/>' : '') +
        `</rect><text x="${x(r.started_at!) + width + 6}" y="${48 + i * 29}" font-size="12" opacity=".7">` +
        `${elapsed(finish - r.started_at!)} · ${compact(r.tokens.new)} new</text></g>`
      )
    })
    .join('')
  return svg(height, ticks + bars)
}
export const counts = (rows: Row[]) => {
  const groups = bySection(rows)
  return `${groups['NEEDS ATTENTION'].length} need you · ${groups.ACTIVE.length} working · ${groups.RECENT.length} earlier`
}
