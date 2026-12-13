import { plural } from './humanize';
import { describe, expect, it } from 'vitest';
import { stripSummary } from './polish';
import type { Activity } from './types';
const command = (n: number, at: number, d?: number, extra: Partial<Activity> = {}): Activity => ({
  n, k: 'command', s: 'finished', t: `command ${n}`, at, d, reason: 'ok', ...extra,
});
describe('console polish helpers', () => {
  it('pluralizes zero, one, many, and irregular nouns', () => {
    expect(plural(0, 'worker')).toBe('0 workers');
    expect(plural(1, 'worker')).toBe('1 worker');
    expect(plural(2, 'command')).toBe('2 commands');
    expect(plural(2, 'process', 'processes')).toBe('2 processes');
  });
  it('counts drawn unique commands, failures and messages, and unions clipped coverage', () => {
    const activity: Activity[] = [
      command(0, -2, 6000, { id: 'a', s: 'running' }), command(1, -2, 6000, { id: 'a' }),
      command(2, 2, 6000, { reason: 'failed' }), command(3, 10, 3200),
      { n: 4, at: 1, k: 'message', s: 'finished', t: 'hello' }, { n: 5, at: 17, k: 'message', s: 'finished', t: 'bye' },
    ];
    expect(stripSummary(activity, 0, 18)).toEqual({ commands: 3, failed: 1, messages: 2, percent: 62 });
  });
  it('draws zero and unknown durations without inventing observed time; ignores outside events', () => {
    expect(stripSummary([command(1, 1), command(2, 2, 0), command(3, 20, 1000), command(4, -10, 1000)], 0, 18)).toEqual({
      commands: 2, failed: 0, messages: 0, percent: 0,
    });
    expect(stripSummary([], 0, 0).percent).toBe(0);
    expect(stripSummary([command(1, 5, undefined, { s: 'running' })], 0, 10).percent).toBe(50);
  });

});
