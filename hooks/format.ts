import type { Licence, Limit, Row } from '../types'

/** Display only: timestamps are Unix seconds; missing observations stay unknown. */
export const elapsed = (seconds: number) => {
  const s = Math.max(0, Math.floor(seconds))
  if (s >= 3600 && s < 21600) return `${Math.floor(s / 3600)}h` + (s % 3600 >= 60 ? ` ${Math.floor(s % 3600 / 60)}m` : '')
  if (s >= 60 && s < 3600) return `${Math.floor(s / 60)}m` + (s % 60 ? ` ${s % 60}s` : '')
  return s < 60 ? `${s}s` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`
}
export const age = (stamp: number | null, now: number) => {
  if (stamp == null) return '—'
  const seconds = Math.max(0, now - stamp)
  return seconds < 60 ? `${Math.floor(seconds)}s` : elapsed(Math.round(seconds / 60) * 60).split(' ')[0]
}
export const working = (r: Row) => ['running', 'launching', 'queued', 'verifying'].includes(r.state)
export const rowColor = (r: Row) => rowStatus(r) === 'stopped' ? 'subtle' :
  r.alert.level === 'problem' ? 'error' : r.alert.level === 'watch' ? 'warning' :
    working(r) ? 'claude' : r.state === 'done' ? 'success' : 'subtle'
export const modelAlias = (r: Row) => (r.requested && r.requested !== 'default' ? r.requested : modelName(r)).replace(/^.*(?:gpt-[\d.]+-|claude-)/, '').replace(/-\d.*$/, '')
export const modelName = (r: Row) => [r.actual_model, r.requested, r.model].find((v) => v && v !== 'default') || ''
export const licenceColor = (p: Licence) => p.level === 2 ? 'error' : p.level === 1 ? 'warning' :
  p.hollow ? 'muted' : 'success'
export const count = (value: number | null) => value == null ? '—' : value >= 1e6 ? `${+(value / 1e6).toFixed(1)}M` :
  value >= 1000 ? `${Math.round(value / 1000)}k` : String(value)
export const tailIcon = (kind: string, desktop: boolean) => (desktop ? {
  message: '💬', command: '⚡', read: '📖', edit: '✏️', search: '🔍', test: '🧪', error: '❌', final: '🏁'
} : { message: '"', command: '$', read: 'r', edit: '+', search: '/', test: '?', error: '✕', final: '✓' })[kind] ?? '·'
export const rowStatus = (r: Row) => r.stop_requested || r.state === 'stopped' || r.state === 'owner-stopped' ? 'stopped' :
  r.state === 'interrupted' ? 'interrupted' : (r.state === 'needs-attention' || r.section === 'Needs you' && !r.failed) ? 'review' : r.state
export const newTokens = (r: Row) => r.tokens.fresh == null || r.tokens.out == null ? null : r.tokens.fresh + r.tokens.out
export const limitCaption = (limit: Limit | undefined, now: number) => !limit ? 'no data' :
  limit.used_pct >= 100 || (limit.projected_pct ?? 0) >= 100 ? 'runs out' :
    limit.resets_at == null ? 'reset ?' : `resets ${elapsed(limit.resets_at - now).split(' ')[0]}`

export const paneRows = (rows: Row[], finished: number) => {
  const recent = (a: Row, b: Row) => (b.ended_at ?? b.updated_at ?? b.created_at ?? 0) -
    (a.ended_at ?? a.updated_at ?? a.created_at ?? 0) || a.session_id.localeCompare(b.session_id)
  const running = rows.filter(working).sort((a, b) => (b.started_at ?? 0) - (a.started_at ?? 0))
  const attention = rows.filter((r) => !working(r) && r.section === 'Needs you').sort(recent)
  const ended = rows.filter((r) => !working(r) && r.section !== 'Needs you').sort(recent)
  return { running, attention, ended: ended.slice(0, finished), hidden: Math.max(0, ended.length - finished) }
}
export const statusText = (r: Row) => rowStatus(r) === 'done' ? '●' : `● ${rowStatus(r)}`
export const ownerLabel = (r: Row) => ((r.owner_label || '').replace(/\s+/g, ' ').trim() || r.parent_id || 'unknown').slice(0, 8)
export const plain = (text: string) => text.replace(/\*\*|__|`{1,3}/g, '').replace(/^\s*[#>*-]+\s+/gm, '')
  .replace(/\*([^*\n]+)\*/g, '$1').trim()
