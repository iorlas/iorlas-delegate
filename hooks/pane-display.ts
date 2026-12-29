import type { Feed, Snapshot, View } from '../types'
import { age, count, elapsed, licenceColor, modelAlias, modelName, paneRows, rowColor, statusText, working, newTokens, limitCaption } from './format'

export const paneFrame = ({ snapshot: snap, error, tick }: Feed, clock: number) => {
  const stale = error || !!snap && (clock > snap.expires_at || clock - tick > snap.expires_at - snap.now)
  return { stale, blind: stale || snap?.verdict.level === 'blind',
    now: (snap?.now ?? 0) + (stale || snap?.verdict.level === 'blind' ? 0 : Math.max(0, clock - tick)) }
}
export const licenceReading = (snap: Snapshot | null, source: string, stale: boolean) => stale ? undefined :
  snap?.limits.filter((p) => p.source === source && p.fresh)
    .sort((a, b) => (b.projected_pct ?? b.used_pct) - (a.projected_pct ?? a.used_pct))[0]

// Compare what the pane paints, not sampling timestamps, hidden history or unused feed lanes.
export const paneDisplay = (data: Feed, state: View, clock: number) => {
  const snap = data.snapshot, { stale, blind, now } = paneFrame(data, clock)
  const listing = paneRows(snap?.rows ?? [], state.finished)
  const rows = [...listing.running, ...listing.attention, ...listing.ended]
  const verdict = stale ? snap?.blind : snap?.verdict
  return JSON.stringify({
    machines: snap?.machine_status, blind, loading: !snap, header: blind || !rows.length ? null : [snap?.session_usage?.context_percent,
      snap?.session_usage?.context_color],
    verdict: verdict && ['problem', 'watch', 'blind'].includes(verdict.level) ?
      [verdict.level, verdict.headline, verdict.reasons.length, state.more ? verdict.reasons : null] : null,
    limits: [...snap?.licences ?? []].sort((a, b) => Number(!!licenceReading(snap, b.source, stale)) -
      Number(!!licenceReading(snap, a.source, stale))).map((p) => {
      const limit = licenceReading(snap, p.source, stale)
      return [p.source, p.name, limit ? licenceColor(p) : null, limit?.used_pct,
        limitCaption(limit, now),
        limit && p.source === state.licence ? p.detail : null]
    }),
    groups: [listing.running.length, listing.attention.length, listing.ended.length, listing.hidden],
    rows: rows.map((r) => [r.session_id, statusText(r), rowColor(r), r.title, r.parent_id, r.owner_label,
      modelAlias(r), newTokens(r),
      age(working(r) ? r.started_at : r.ended_at ?? r.updated_at ?? r.created_at, now),
      r.session_id === state.selected ? [modelName(r), r.attempts > 1 ? r.attempts : null,
        [r.tokens.fresh, r.tokens.cached, r.tokens.out, r.tokens.reasoning].map(count),
        r.started_at == null ? '—' : elapsed((r.ended_at ?? now) - r.started_at), r.commands] : null])
  })
}
