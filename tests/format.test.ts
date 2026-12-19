import { expect, test } from 'claude-code/testing'
import { compact, cost, elapsed, relative, timestamp, tokens } from '../hooks/format'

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
