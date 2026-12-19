import { expect, test } from 'claude-code/testing'
import {
  appearance,
  compact,
  cost,
  elapsed,
  relative,
  shownTokens,
  SLOW_AFTER,
  timestamp,
  tokens,
  waiting,
  ownerName,
  rowDetail,
  attentionKey,
  fitLabel,
  dashboard,
  timeline
} from '../hooks/format'

test('compact observed tokens, money and unknowns', () => {
  expect([null, 0, 999, 12300, 84000, 3100000].map(compact)).toEqual(['—', '0', '999', '12.3k', '84k', '3.1M'])
  expect([null, 0, 0.04].map(cost)).toEqual(['—', '$0.00', '$0.04'])
  expect(tokens({ in: 84000, cached: 3100000, out: 6600 })).toBe('84k in · 3.1M cached · 6.6k out')
  expect(shownTokens([])).toBe('—')
  expect(shownTokens([{ tokens: { in: null, out: null } }] as import('../types').Row[])).toBe('—')
  expect(shownTokens([{ tokens: { in: 100, out: null } }] as import('../types').Row[])).toBe('100')
})

test('relative times, elapsed boundaries, future clock and missing dates', () => {
  const now = new Date(2026, 11, 19, 12).getTime() / 1000
  expect([0, 12, 59, 60, 240, 7200, 86400, -10].map(elapsed)).toEqual(['0s', '12s', '59s', '1m', '4m', '2h', '1d', '0s'])
  expect(relative(now - 12, now)).toBe('12s ago')
  expect(relative(now - 3600, now)).toBe('1h ago')
  expect(relative(now - 86400, now)).toBe('yesterday')
  expect(relative(new Date(2026, 11, 17, 12).getTime() / 1000, now)).toBe('Dec 17')
  expect(relative(now + 10, now)).toBe('0s ago')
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
  const states = [
    row,
    { ...row, state: 'done' },
    { ...row, failed: true },
    { ...row, stuck: true },
    { ...row, state: 'stopped' },
    { ...row, state: 'queued' },
    { ...row, state: 'unknown' }
  ]
  expect(states.map((r) => appearance(r, 100, true).glyph)).toEqual(['⏳', '✅', '❌', '⚠️', '⏸', '🕓', '❓'])
  expect(states.map((r) => appearance(r, 100).glyph)).toEqual(['…', '✓', '×', '!', 'Ⅱ', '◷', '?'])
})

test('running activity omits unknown observations and tokens', () => {
  const r = {
    state: 'running', current: null, waiting_on: null, current_since: null, last_activity_at: 988,
    harness: 'codex', model: 'sol', tokens: { in: null, cached: 123, out: null }
  } as import('../types').Row
  expect(rowDetail(r, 1000)).toEqual({ activity: 'thinking · last activity 12s ago', metadata: 'codex · sol' })
  expect(waiting({ ...r, last_activity_at: null }, 1000)).toBe('thinking')
  expect(waiting({ ...r, last_activity_at: 1001 }, 1000)).toBe('thinking · last activity 0s ago')
  expect(waiting({ ...r, current_since: 100 }, 1000)).toBe('thinking · last activity 12s ago')
  expect(appearance({ ...r, current_since: 100 }, 1000).color).toBe('claude')
  expect(appearance({ ...r, stuck: true }, 1000).color).toBe('error')
  for (const waiting_on of ['command', 'tool', 'model'] as const) {
    expect(waiting({ ...r, waiting_on }, 1000)).toBe(`waiting on ${waiting_on}`)
    expect(waiting({ ...r, waiting_on, current_since: 988 }, 1000)).toBe(`waiting on ${waiting_on} · 12s`)
    expect(waiting({ ...r, waiting_on, current: 'pytest' }, 1000)).toBe('running pytest')
    expect(waiting({ ...r, waiting_on, current: 'pytest', current_since: 988 }, 1000)).toBe('running pytest · 12s')
  }
  expect(waiting({ ...r, state: 'done' }, 1000)).toBe('')
  for (const state of ['done', 'failed', 'stopped'])
    expect(rowDetail({ ...r, state }, 1000).metadata).toBe('codex · sol · — tok')
  for (const tokens of [{ in: 0, out: null }, { in: null, out: 0 }, { in: 100, out: 20 }])
    expect(rowDetail({ ...r, tokens: { cached: null, reasoning: null, ...tokens } }, 1000).metadata)
      .toBe(`codex · sol · ${tokens.in === 100 ? '120' : '0'} tok`)
})

test('finished descriptions, honest totals, owner labels and bounded timeline labels', () => {
  const r = {
    state: 'done',
    issues: true,
    failed: false,
    stuck: false,
    session_id: 'task',
    host: 'Claude',
    parent_id: '12345678-abcd-1234-abcd-123456789abc',
    owner_label: '12345678-abcd-1234-abcd-123456789abc',
    started_at: 100,
    ended_at: 820,
    harness: 'codex',
    actual_model: 'gpt-6.1-sol',
    tokens: { in: 2800000, out: 0 },
    problems: ['6 of 48 commands failed']
  } as import('../types').Row
  expect(rowDetail(r, 900)).toEqual({ activity: 'took 12m', metadata: 'codex · gpt-6.1-sol · 2.8M tok · 6 failed cmds' })
  expect(rowDetail({ ...r, started_at: null, issues: false, problems: [] }, 900)).toEqual({
    activity: '',
    metadata: 'codex · gpt-6.1-sol · 2.8M tok'
  })
  expect(rowDetail({ ...r, state: 'failed', failed: true }, 900)).toEqual({
    activity: 'failed · took 12m',
    metadata: 'codex · gpt-6.1-sol · 2.8M tok'
  })
  expect(appearance(r, 900, true).glyph).toBe('✅')
  expect(appearance(r, 900).color).toBe('success')
  expect(ownerName(r, 'another')).toBe('Claude session · 12345678')
  expect(ownerName({ ...r, owner_label: 'Review' }, 'another')).toBe('Review')
  expect(ownerName(r, r.parent_id!)).toBe('This session')
  expect(attentionKey(r)).not.toBe(attentionKey({ ...r, ended_at: 1000 }))
  expect(fitLabel('Short title')).toBe('Short title')
  expect(fitLabel('A long title that needs an ellipsis')).toContain('…')
  expect(fitLabel('iiiiiiiiiiiiiiiiiiii').length).toBeGreaterThan(fitLabel('MMMMMMMMMMMMMMMMMMMM').length)
  const source = timeline([{ ...r, title: 'A long title that needs an ellipsis' }], 900)
  expect(source).toContain('…</text>')
  expect(source).toContain('12m · 2.8M')
  expect(source.match(/<line /g)?.length).toBe(4)
  expect(source).toContain('>now</text>')
  expect(source).toContain('>-')
  const empty = dashboard([], 900)
  expect(empty).toContain('fill="#3f8f5b" opacity=".65">0')
  const active = dashboard([{ ...r, state: 'running', section: 'NEEDS ATTENTION', usage_incomplete: true }], 900)
  expect(active).toContain('fill="#c96442" opacity="1">1')
  expect(active).toContain('fill="#b77b16" opacity="1">1')
  expect(active).toContain('Tokens · shown sessions · input + output · incomplete</title>')
  expect(active).not.toContain('2.8M+')
})

test('limit ring geometry, pressure, health, stale and missing projection', () => {
  const now = 1800000000
  const limit: import('../types').Limit = {
    name: 'primary', source: 'codex', used_pct: 62, window_minutes: 300, resets_at: now + 11400,
    at: now, health: 'watch', projected_pct: 91, stale: false
  }
  const source = dashboard([], now, [limit])
  expect(source).toContain('viewBox="0 0 680 130"')
  expect(source).toContain('r="25"')
  expect(source).toContain('pathLength="100" stroke-dasharray="62 100"')
  expect(source).toContain('>62%</text>')
  expect(source).toContain('codex · 5h')
  expect(source).toContain('used 62% · resets in 3h 10m · projected 91% at reset')
  expect(source.match(/height="64"/g)?.length).toBe(4)
  for (const [health, color] of [['healthy', '#3f8f5b'], ['watch', '#b77b16'], ['will-run-out', '#c4453c'],
    ['exhausted now', '#c4453c'], ['unknown', '#888888']] as const) {
    expect(dashboard([], now, [{ ...limit, health }])).toContain(`stroke="${color}"`)
  }
  const stale = { ...limit, at: now - 600, stale: true, health: 'stale' as const, projected_pct: null }
  const old = dashboard([], now, [stale])
  expect(old).toContain('stroke="#888888"')
  expect(old).toContain('opacity=".5"')
  expect(old).toContain('stale 10m')
  expect(old).not.toContain('projected')
  const weekly = { ...limit, name: 'secondary', used_pct: 25, window_minutes: 10080, projected_pct: 101 }
  const multiple = dashboard([], now, [limit, weekly])
  expect(multiple).toContain('>25%</text>')
  expect(multiple).toContain('codex · weekly')
  expect(multiple).toContain('\ncodex · 5h · used 62%')
  expect(dashboard([], now, [{ ...weekly, stale: true }, limit])).toContain('>62%</text>')
  expect(dashboard([], now, [stale, { ...weekly, stale: true }])).toContain('>62%</text>')
  expect(dashboard([], now, [{ ...limit, resets_at: null, projected_pct: null }])).toContain('reset unknown')
  const empty = dashboard([], now, [])
  expect(empty).not.toContain('<circle')
  expect(empty).toContain('x="452" y="2" width="218"')
  expect(empty.match(/height="64"/g)?.length).toBe(3)
})
