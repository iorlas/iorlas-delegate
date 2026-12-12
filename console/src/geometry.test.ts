import { describe, expect, it } from 'vitest';
import fixture from '../fixtures/session.json';
import { box, commandIntervals, coverage, gaps, position, turnSpeeds, union } from './geometry';
import { appendSession, steps } from './model';
import type { Activity, Session } from './types';
import { defined } from './value';

const session = fixture as Session;
const command = (at: number, d: number, extra: Partial<Activity> = {}): Activity => ({
  n: at,
  k: 'command',
  s: 'finished',
  t: 'run',
  at,
  d,
  ...extra,
});
describe('shared timeline geometry', () => {
  it('clips boxes and positions without negative or nonfinite widths', () => {
    expect(position(-1, 0, 100)).toBe(0);
    expect(position(120, 0, 100)).toBe(100);
    expect(position(1, 1, 1)).toBe(0);
    expect(box({ start: -20, end: 60 }, 0, 100)).toEqual({ left: 0, width: 60 });
    expect(box({ start: 80, end: 70 }, 0, 100).width).toBe(0);
  });
  it('unions overlap, accounts for nested intervals, and finds all unobserved gaps', () => {
    const spans = [
      { start: 10, end: 30 },
      { start: 20, end: 25 },
      { start: 29, end: 40 },
      { start: 50, end: 60 },
    ];
    expect(union(spans)).toEqual([
      { start: 10, end: 40 },
      { start: 50, end: 60 },
    ]);
    expect(gaps(spans, 0, 70)).toEqual([
      { start: 0, end: 10 },
      { start: 40, end: 50 },
      { start: 60, end: 70 },
    ]);
    expect(gaps([{ start: -50, end: 90 }], 0, 70)).toEqual([]);
  });
  it('uses milliseconds and bounds running command time at the snapshot', () => {
    expect(
      commandIntervals([command(10, 5000), command(50, 0, { s: 'running' })], 0, 60).map(({ start, end }) => [
        start,
        end,
      ]),
    ).toEqual([
      [10, 15],
      [50, 60],
    ]);
    expect(commandIntervals([command(70, 500)], 0, 60)).toEqual([]);
  });
  it('counts overlapping command coverage once, clipped to the 7-day window', () => {
    const row = { ...session, created_at: 0, started_at: 0, ended_at: 180 };
    expect(coverage(row, [command(0, 120000), command(60, 60000)], 180, 60)).toEqual({
      total: 2,
      observed: 1,
      unobserved: 1,
    });
  });
  it('does not label missing durations as observed work', () => {
    expect(coverage({ ...session, started_at: 0, ended_at: 60 }, [command(10, 0)], 60, 0)).toEqual({
      total: 1,
      observed: 0,
      unobserved: 1,
    });
  });
  it('uses successive real token events, ignoring zero-time intervals and the first event', () => {
    expect(
      turnSpeeds([
        { model: '', usage_incomplete: false, duration: null, at: 0, in: 1, cached: 0, out: 999 },
        { model: '', usage_incomplete: false, duration: 10, at: 10, in: 1, cached: 0, out: 100 },
        { model: '', usage_incomplete: false, duration: null, at: 10, in: 1, cached: 0, out: 100 },
      ]),
    ).toEqual([{ at: 10, speed: 10 }]);
  });
});
describe('incremental activity', () => {
  it('appends by line index without duplicating retries or decreasing the cursor', () => {
    const first = { ...session, activity: session.activity.slice(0, 2), next: 2 };
    const next = appendSession(first, { ...session, activity: session.activity.slice(1, 4), next: 4 });
    expect(next.activity.map((a) => a.n)).toEqual([0, 1, 2, 3]);
    expect(appendSession(next, { ...session, activity: [], next: 2 }).next).toBe(4);
  });
  it('updates the original command in place by stable identity', () => {
    const items = steps(session.activity);
    expect(items.filter((i) => i.id === 'typecheck')).toHaveLength(1);
    expect(items.find((i) => i.id === 'typecheck')).toMatchObject({
      s: 'finished',
      reason: 'ok',
      o: 'TypeScript: no errors.',
    });
    expect(defined(items[1]).id).toBe('typecheck');
  });
});

it.each([null, NaN, Infinity, -1])('excludes invalid or unknown output %s from speed samples', (out) => {
  expect(
    turnSpeeds([
      { model: '', usage_incomplete: false, duration: null, at: 0, in: 0, cached: 0, out: 0 },
      { model: '', usage_incomplete: false, duration: 10, at: 10, in: 0, cached: 0, out },
    ]),
  ).toEqual([]);
});
it('keeps measured zero speed and excludes nonfinite intervals and ratios', () => {
  const turn = { model: '', usage_incomplete: false, duration: 10, in: 0, cached: 0, out: 0 };
  expect(
    turnSpeeds([
      { ...turn, at: 0, duration: null },
      { ...turn, at: 10 },
    ]),
  ).toEqual([{ at: 10, speed: 0 }]);
  expect(
    turnSpeeds([
      { ...turn, at: 0, duration: null },
      { ...turn, at: Infinity },
    ]),
  ).toEqual([]);
  const tiny = { ...turn, at: Number.MIN_VALUE, duration: Number.MIN_VALUE, out: Number.MAX_VALUE };
  expect(turnSpeeds([{ ...turn, at: 0, duration: null }, tiny])).toEqual([]);
});

it('keeps the first activity line as the durable command number through completion', () => {
  const initial = { n: 2, k: 'command' as const, s: 'running' as const, at: 10, t: 'run', id: 'stable' };
  const finished = { ...initial, n: 9, s: 'finished' as const, reason: 'ok' as const };
  expect(steps([initial, finished])[0]).toMatchObject({ n: 2, s: 'finished', reason: 'ok' });
});
