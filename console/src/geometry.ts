import { end, start, steps } from './model';
import type { Activity, SessionRow, Turn } from './types';

interface Interval {
  start: number;
  end: number;
}
export function position(at: number, from: number, to: number): number {
  return to <= from ? 0 : Math.min(100, Math.max(0, ((at - from) / (to - from)) * 100));
}
export function box(interval: Interval, from: number, to: number) {
  const left = position(interval.start, from, to);
  return { left, width: Math.max(0, position(interval.end, from, to) - left) };
}
export function commandIntervals(items: Activity[], from: number, to: number) {
  return steps(items)
    .filter((i) => i.k === 'command' && Number.isFinite(i.at))
    .map((item) => ({
      item,
      start: Math.max(from, item.at),
      end: Math.min(to, item.s === 'running' ? to : item.at + Math.max(0, item.d ?? 0) / 1000),
    }))
    .filter((i) => i.end >= i.start && i.start <= to && i.end >= from);
}
export function union(intervals: Interval[]): Interval[] {
  const result: Interval[] = [];
  for (const span of [...intervals].sort((a, b) => a.start - b.start)) {
    const last = result.at(-1);
    if (span.end <= span.start) continue;
    if (last && span.start <= last.end) last.end = Math.max(last.end, span.end);
    else result.push({ start: span.start, end: span.end });
  }
  return result;
}
export function gaps(intervals: Interval[], from: number, to: number): Interval[] {
  const result: Interval[] = [];
  let cursor = from;
  for (const span of union(intervals.map((i) => ({ start: Math.max(from, i.start), end: Math.min(to, i.end) })))) {
    if (span.start > cursor) result.push({ start: cursor, end: span.start });
    cursor = Math.max(cursor, span.end);
  }
  if (cursor < to) result.push({ start: cursor, end: to });
  return result;
}
export function coverage(row: SessionRow, items: Activity[], now: number, since: number) {
  const from = Math.max(since, start(row)),
    to = Math.max(from, end(row, now));
  const observed = union(commandIntervals(items, from, to)).reduce((sum, i) => sum + i.end - i.start, 0);
  return { total: (to - from) / 60, observed: observed / 60, unobserved: (to - from - observed) / 60 };
}
export function turnSpeeds(turns: Turn[]) {
  return turns.flatMap((turn) => {
    const elapsed = turn.duration;
    const bad = elapsed == null || !Number.isFinite(turn.at) || !Number.isFinite(elapsed) || elapsed <= 0;
    if (bad || turn.out == null || !Number.isFinite(turn.out) || turn.out < 0) return [];
    const speed = turn.out / elapsed;
    return Number.isFinite(speed) ? [{ at: turn.at, speed }] : [];
  });
}
