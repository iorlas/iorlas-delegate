import { expect, test } from 'claude-code/testing'
import { appearance, compact, cost, dots, elapsed, relative, SLOW_AFTER, timestamp, tokens } from '../hooks/format'

test('compact observed tokens, money and unknowns', () => {
  expect([null, 0, 999, 12300, 84000, 3100000].map(compact)).toEqual(['—', '0', '999', '12.3k', '84k', '3.1M'])
  expect([null, 0, 0.04].map(cost)).toEqual(['—', '$0.00', '$0.04'])
  expect(tokens({ in: 84000, cached: 3100000, out: 6600 })).toBe('84k in · 3.1M cached · 6.6k out')
})

test('relative times, elapsed boundaries, future clock and missing dates', () => {
  const now = new Date(2026, 11, 19, 12).getTime() / 1000
  expect([0, 12, 59, 60, 240, 7200, 86400, -10].map(elapsed)).toEqual(['0s', '12s', '59s', '1m', '4m', '2h', '1d', '0s'])
  expect(relative(now - 12, now)).toBe('12s')
  expect(relative(now - 86400, now)).toBe('yesterday')
  expect(relative(new Date(2026, 11, 17, 12).getTime() / 1000, now)).toBe('Dec 17')
  expect(relative(now + 10, now)).toBe('0s')
  expect(relative(null, now)).toBe('—')
  expect(timestamp(null)).toBe('—')
  expect(timestamp(now)).toContain('Dec 19')
})


test('wait thresholds, stuck precedence, unknown activity and spinner frames', () => {
  const row = { state: 'running', last_activity_at: 100, stuck: false } as import('../types').Row
  for (const waiting_on of ['model', 'command', 'tool'] as const) {
    const r = { ...row, waiting_on }
    expect(appearance(r, 100 + SLOW_AFTER[waiting_on], 0).color).toBe('claude')
    expect(appearance(r, 101 + SLOW_AFTER[waiting_on], 0).color).toBe('warning')
    expect(appearance({ ...r, stuck: true }, 820, 0)).toEqual({ glyph: '⚠', color: 'error', label: 'stuck' })
  }
  expect(appearance({ ...row, last_activity_at: null, waiting_on: 'model' }, 999, 0).color).toBe('claude')
  expect(appearance(row, 999, 0).color).toBe('claude')
  expect(appearance({ ...row, state: 'unknown' }, 999, 0).label).toBe('unknown')
  expect(appearance(row, 100, 1).glyph).toBe(dots[1])
  expect(appearance(row, 100, 10).glyph).toBe(dots[0])
})
