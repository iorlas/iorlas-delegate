import type { Activity, Session, SessionRow } from './types';
export const live = (row: SessionRow) => row.state === 'running' || row.state === 'launching';
export const troubled = (row: SessionRow) =>
  !!row.problems.length || ['failed', 'interrupted', 'unknown'].includes(row.state);
export const start = (row: SessionRow) => row.started_at ?? row.created_at;
export const end = (row: SessionRow, now: number) =>
  row.ended_at ?? (live(row) ? now : (row.last_activity_at ?? start(row)));
export const benign = (item: Activity) => ['no_match', 'differs', 'false'].includes(item.reason ?? '');
export const failed = (item: Activity) =>
  item.s !== 'running' && !benign(item) && item.reason != null && item.reason !== 'ok';
export const activityKey = (item: Activity) => (item.id ? `${item.k}:${item.id}` : `${item.k}:${item.n}`);
// Lines are append-only; a command's completion line updates its original card.
export function steps(items: Activity[]): Activity[] {
  const result = new Map<string, Activity>();
  for (const item of items) {
    const key = activityKey(item),
      previous = result.get(key);
    result.set(key, { ...previous, ...item, n: previous?.n ?? item.n });
  }
  return [...result.values()];
}
export function appendSession(previous: Session | undefined, incoming: Session): Session {
  const lines = new Map((previous?.activity ?? []).map((item) => [item.n, item]));
  for (const item of incoming.activity) lines.set(item.n, item);
  return {
    ...incoming,
    next: Math.max(previous?.next ?? 0, incoming.next),
    activity: [...lines.values()].sort((a, b) => a.n - b.n),
    capped: incoming.capped || !!previous?.capped,
  };
}
