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

// cli-spinners' dots frames, advanced by the single pane clock.
export const dots = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']
export const SLOW_AFTER = { model: 10, command: 60, tool: 60 } as const
export const working = (r: Row) => ['running', 'launching', 'queued', 'verifying'].includes(r.state)
export const appearance = (r: Row, now: number, frame: number) => {
  const age = r.last_activity_at == null ? null : Math.max(0, now - r.last_activity_at)
  if (r.stuck) return { glyph: '⚠', color: 'error' as const, label: 'stuck' }
  if (r.state === 'stopped') return { glyph: '⏸', color: 'warning' as const, label: 'stopped' }
  if (r.failed) return { glyph: '✕', color: 'error' as const, label: r.state }
  if (r.issues) return { glyph: '!', color: 'warning' as const, label: 'done · issues' }
  if (working(r)) return {
    glyph: dots[frame % dots.length],
    color: r.waiting_on && age != null && age > SLOW_AFTER[r.waiting_on] ? 'warning' as const : 'claude' as const,
    label: r.waiting_on ? `Working · ${r.waiting_on}` : r.state === 'running' ? 'Working' : r.state,
  }
  return r.state === 'done' ? { glyph: '✓', color: 'success' as const, label: 'Completed' } :
    { glyph: '?', color: 'warning' as const, label: r.state }
}
export const counts = (rows: Row[]) => `${rows.filter(r => r.section === 'NEEDS ATTENTION').length} need you · ${rows.filter(r => r.section === 'ACTIVE').length} working · ${rows.filter(r => r.section === 'RECENT').length} done`
