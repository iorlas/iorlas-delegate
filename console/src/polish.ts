import type { Activity } from './types';
import { failed, steps } from './model';
import { commandIntervals, union } from './geometry';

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
