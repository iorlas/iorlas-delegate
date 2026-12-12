import { describe, expect, it } from 'vitest';
import fixture from '../fixtures/session.json';
import { plural } from './humanize';
import { barLayout, issueEvidence, quietLabel, stripSummary } from './polish';
import type { Activity, Session } from './types';

const row = fixture as Session;
const command = (n: number, at: number, d?: number, extra: Partial<Activity> = {}): Activity => ({
  n,
  k: 'command',
  s: 'finished',
  t: `command ${n}`,
  at,
  d,
  reason: 'ok',
  ...extra,
});
describe('console polish helpers', () => {
  it('pluralizes zero, one, many, and irregular nouns', () => {
    expect(plural(0, 'worker')).toBe('0 workers');
    expect(plural(1, 'worker')).toBe('1 worker');
    expect(plural(2, 'command')).toBe('2 commands');
    expect(plural(2, 'process', 'processes')).toBe('2 processes');
  });
  it('puts a whole label inside only if the character estimate fits', () => {
    expect(barLayout(10, 38, 600, 'done').placement).toBe('inside');
    expect(barLayout(10, 37, 600, 'done').placement).toBe('right');
    expect(barLayout(10, 4, 600, 'done')).toMatchObject({ x: 10, width: 6, labelX: 22, anchor: 'start' });
  });
  it('moves narrow bars and whole labels away from the right edge', () => {
    expect(barLayout(599, 1, 600, 'running')).toMatchObject({
      x: 594,
      width: 6,
      labelX: 588,
      anchor: 'end',
      placement: 'left',
    });
    for (const viewport of [344, 600, 1000])
      for (const label of ['running', 'done', 'done with problems', 'failed'])
        for (const left of [0, viewport / 2, viewport - 1]) {
          const b = barLayout(left, 1, viewport, label);
          const textLeft = b.anchor === 'end' ? b.labelX - label.length * 7 : b.labelX;
          expect(textLeft).toBeGreaterThanOrEqual(0);
          expect(textLeft + label.length * 7).toBeLessThanOrEqual(viewport);
          expect(b.x + b.width).toBeLessThanOrEqual(viewport);
        }
  });
  it('counts drawn unique commands, failures and messages, and unions clipped coverage', () => {
    const activity: Activity[] = [
      command(0, -2, 6000, { id: 'a', s: 'running' }),
      command(1, -2, 6000, { id: 'a' }),
      command(2, 2, 6000, { reason: 'failed' }),
      command(3, 10, 3200),
      { n: 4, at: 1, k: 'message', s: 'finished', t: 'hello' },
      { n: 5, at: 17, k: 'message', s: 'finished', t: 'bye' },
    ];
    expect(stripSummary(activity, 0, 18)).toEqual({ commands: 3, failed: 1, messages: 2, percent: 62 });
  });
  it('draws zero and unknown durations without inventing observed time; ignores outside events', () => {
    expect(stripSummary([command(1, 1), command(2, 2, 0), command(3, 20, 1000), command(4, -10, 1000)], 0, 18)).toEqual(
      {
        commands: 2,
        failed: 0,
        messages: 0,
        percent: 0,
      },
    );
    expect(stripSummary([], 0, 0).percent).toBe(0);
    expect(stripSummary([command(1, 5, undefined, { s: 'running' })], 0, 10).percent).toBe(50);
  });
  it('marks only live sessions with two minutes of silence as quiet', () => {
    const live = { ...row, state: 'running' as const, started_at: 0, last_activity_at: 60 };
    expect(quietLabel(live, 179)).toBeNull();
    expect(quietLabel(live, 180)).toBe('No activity for 2 min');
    expect(quietLabel({ ...live, last_activity_at: null }, 120)).toBe('No activity for 2 min');
    expect(quietLabel({ ...live, state: 'done' }, 300)).toBeNull();
  });
  it('finds the first matching failure or denial after merging updates', () => {
    const activity = [
      command(1, 0, 1, { reason: 'no_match', x: 1 }),
      command(2, 1, 1, { reason: 'failed', o: 'build error' }),
      command(3, 2, 1, { reason: 'denied', o: 'sandbox detail' }),
    ];
    expect(issueEvidence(activity, 'failing')).toBe('command 2\nbuild error');
    expect(issueEvidence(activity, 'denied')).toBe('command 3\nsandbox detail');
    expect(issueEvidence([], 'denied')).toBeNull();
  });
});
