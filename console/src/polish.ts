import type { Activity, Issue, SessionRow } from './types';
import { failed, live, start, steps } from './model';
import { commandIntervals, union } from './geometry';

export const plural = (count: number, singular: string, multiple = `${singular}s`) =>
  `${count.toLocaleString()} ${count === 1 ? singular : multiple}`;

// All coordinates and the conservative character estimate are in rendered pixels.
export function barLayout(left: number, width: number, viewport: number, label: string) {
  const size = Math.min(viewport, Math.max(6, width));
  const x = Math.max(0, Math.min(left, viewport - size));
  const textWidth = label.length * 7;
  if (size >= textWidth + 10) return { x, width: size, labelX: x + 5, anchor: 'start' as const, placement: 'inside' };
  if (viewport - x - size >= textWidth + 6) return { x, width: size, labelX: x + size + 6, anchor: 'start' as const, placement: 'right' };
  return { x, width: size, labelX: Math.max(textWidth, x - 6), anchor: 'end' as const, placement: 'left' };
}

export function stripSummary(activity: Activity[], from: number, to: number) {
  const items = steps(activity);
  const intervals = commandIntervals(activity, from, to);
  const commands = intervals.map(interval => interval.item);
  const messages = items.filter(item => item.k === 'message' && item.at >= from && item.at <= to);
  const observed = union(intervals).reduce((sum, interval) => sum + interval.end - interval.start, 0);
  return {
    commands: commands.length, failed: commands.filter(failed).length, messages: messages.length,
    percent: to > from ? Math.round(observed / (to - from) * 100) : 0,
  };
}

export function quietLabel(row: SessionRow, now: number) {
  const seconds = now - (row.last_activity_at ?? start(row));
  return live(row) && now - start(row) >= 120 && seconds >= 120 ? `quiet ${Math.floor(seconds / 60)}m` : null;
}
export function issueEvidence(activity: Activity[], kind: Issue['kind']) {
  const item = steps(activity).find(item => item.k === 'command' &&
    (kind === 'denied' || kind === 'crashed' ? item.reason === kind : failed(item)));
  return item ? `${item.t}${item.o ? `\n${item.o}` : ''}` : null;
}

export function groupIssues(issues: Issue[], rows: SessionRow[]) {
  const priority: Issue['kind'][] = ['denied', 'crashed', 'failing', 'quiet', 'limit', 'spawns', 'expensive'];
  const groups = new Map<string, { session: string; row?: SessionRow; reasons: Issue[] }>();
  for (const issue of issues) {
    const session = issue.kind === 'limit' ? '' : issue.session;
    const group = groups.get(session) ?? { session, row: rows.find(row => row.session_id === session), reasons: [] };
    group.reasons.push(issue);
    groups.set(session, group);
  }
  const result = [...groups.values()];
  for (const group of result) group.reasons.sort((a, b) => priority.indexOf(a.kind) - priority.indexOf(b.kind));
  return result.sort((a, b) => Number(!!b.row && live(b.row)) - Number(!!a.row && live(a.row)) ||
    priority.indexOf(a.reasons[0].kind) - priority.indexOf(b.reasons[0].kind));
}
