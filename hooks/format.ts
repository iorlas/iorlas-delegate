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
