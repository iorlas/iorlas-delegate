import { expect, test } from 'claude-code/testing'
import { appearance, compact, cost, elapsed, relative, shownTokens, SLOW_AFTER, timestamp, tokens } from '../hooks/format'

test('compact observed tokens, money and unknowns', () => {
  expect([null, 0, 999, 12300, 84000, 3100000].map(compact)).toEqual(['—', '0', '999', '12.3k', '84k', '3.1M'])
  expect([null, 0, 0.04].map(cost)).toEqual(['—', '$0.00', '$0.04'])
  expect(tokens({ in: 84000, cached: 3100000, out: 6600 })).toBe('84k in · 3.1M cached · 6.6k out')
  expect(shownTokens([])).toBe('—')
  expect(shownTokens([{ tokens: { in: null, out: null } }] as import('../types').Row[])).toBe('—')
  expect(shownTokens([{ tokens: { in: 100, out: null } }] as import('../types').Row[])).toBe('100+')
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


test('command start thresholds, stuck precedence and surface icons', () => {
  const row = { state: 'running', current_since: 100, last_activity_at: 999, stuck: false } as import('../types').Row
  for (const waiting_on of ['model', 'command', 'tool'] as const) {
    const r = { ...row, waiting_on }
    expect(appearance(r, 100 + SLOW_AFTER[waiting_on]).color).toBe('claude')
    expect(appearance(r, 101 + SLOW_AFTER[waiting_on]).color).toBe('warning')
    expect(appearance({ ...r, stuck: true }, 820).color).toBe('error')
  }
  expect(appearance({ ...row, current_since: null, waiting_on: 'model' }, 999).color).toBe('claude')
  const states = [row, { ...row, state: 'done' }, { ...row, failed: true }, { ...row, stuck: true },
    { ...row, state: 'stopped' }, { ...row, state: 'queued' }, { ...row, state: 'unknown' }]
  expect(states.map(r => appearance(r, 100, true).glyph)).toEqual(['⏳', '✅', '❌', '⚠️', '⏸', '🕓', '❓'])
  expect(states.map(r => appearance(r, 100).glyph)).toEqual(['…', '✓', '×', '!', 'Ⅱ', '◷', '?'])
})
