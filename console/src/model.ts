import type { Activity, Session, SessionRow } from './types';
export const live = (row: SessionRow) => row.state === 'running' || row.state === 'launching';
export const troubled = (row: SessionRow) => !!row.problems.length || ['failed', 'interrupted', 'unknown'].includes(row.state);
export const stateLabel = (row: SessionRow) => row.state === 'done' && row.problems.length ? 'done with problems' : row.state;
export const start = (row: SessionRow) => row.started_at ?? row.created_at;
export const end = (row: SessionRow, now: number) => row.ended_at ?? (live(row) ? now : row.last_activity_at ?? start(row));
export const duration = (seconds: number) => {
  const s = Math.max(0, Math.floor(seconds));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}m`;
};
export const age = (at: number, now: number) => `${duration(now - at)} ago`;
export const resetDuration = (seconds: number) => seconds >= 86400
  ? `${Math.floor(seconds / 86400)}d ${Math.floor(seconds % 86400 / 3600)}h` : duration(seconds);
export const number = (n: number | null) => n == null ? 'unknown'
  : Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(n);
export const modelLabel = (row: SessionRow) => `${row.harness} / ${row.actual_model || row.model || 'default'}`
  + (row.requested && row.requested !== (row.actual_model || row.model) ? ` · asked ${row.requested}` : '');
export const benign = (item: Activity) => ['no_match', 'differs', 'false'].includes(item.reason ?? '');
export const failed = (item: Activity) => item.s !== 'running' && !benign(item) && item.reason != null && item.reason !== 'ok';
export const activityKey = (item: Activity) => item.id ? `${item.k}:${item.id}` : `${item.k}:${item.n}`;
// Lines are append-only; a command's completion line updates its original card.
export function steps(items: Activity[]): Activity[] {
  const result = new Map<string, Activity>();
  for (const item of items) {
    const key = activityKey(item), previous = result.get(key);
    result.set(key, { ...previous, ...item, n: previous?.n ?? item.n });
  }
  return [...result.values()];
}
export function appendSession(previous: Session | undefined, incoming: Session): Session {
  const lines = new Map((previous?.activity ?? []).map(item => [item.n, item]));
  for (const item of incoming.activity) lines.set(item.n, item);
  return {
    ...incoming, next: Math.max(previous?.next ?? 0, incoming.next),
    activity: [...lines.values()].sort((a, b) => a.n - b.n), capped: incoming.capped || !!previous?.capped,
  };
}
