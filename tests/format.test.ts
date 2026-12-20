import fixture from './fixtures/pane'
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
  counts,
  bySection,
  pressingLimit,
  timeline
} from '../hooks/format'

test('compact observed tokens, money and unknowns', () => {
  expect([null, 0, 999, 12300, 84000, 3100000].map(compact)).toEqual(['—', '0', '999', '12.3k', '84k', '3.1M'])
  expect([null, 0, 0.04].map(cost)).toEqual(['—', '$0.00', '$0.04'])
  expect(tokens({ in: 84000, cached: 80000, out: 6600, fresh: 4000, new: 10600, reasoning: null }))
    .toBe('10.6k new · fresh 4k · out 6.6k · cached 80k (hit 95%)')
  expect(shownTokens([])).toBe('—')
  expect(shownTokens([{ tokens: { in: null, out: null } }] as import('../types').Row[])).toBe('—')
  expect(shownTokens([{ tokens: { in: 100, out: null, new: 100 } }] as import('../types').Row[])).toBe('100')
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
    harness: 'codex', requested: 'sol', tokens: { in: null, cached: 123, out: null }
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
    expect(rowDetail({ ...r, state }, 1000).metadata).toBe('codex · sol · — new')
  for (const tokens of [{ in: 0, out: null }, { in: null, out: 0 }, { in: 100, out: 20 }])
    expect(rowDetail({ ...r, tokens: { cached: null, reasoning: null,
      new: tokens.in === null ? null : (tokens.in ?? 0) + (tokens.out ?? 0), ...tokens } }, 1000).metadata)
      .toBe(tokens.in === null ? 'codex · sol' : `codex · sol · ${tokens.in === 100 ? '120' : '0'} new`)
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
    tokens: { in: 2800000, out: 0, new: 2800000 },
    problems: ['6 of 48 commands failed']
  } as import('../types').Row
  expect(rowDetail(r, 900)).toEqual({ activity: 'took 12m', metadata: 'codex · gpt-6.1-sol · 2.8M new' })
  expect(rowDetail({ ...r, started_at: null, issues: false, problems: [] }, 900)).toEqual({
    activity: '',
    metadata: 'codex · gpt-6.1-sol · 2.8M new'
  })
  expect(rowDetail({ ...r, state: 'failed', failed: true }, 900)).toEqual({
    activity: 'failed · took 12m',
    metadata: 'codex · gpt-6.1-sol · 2.8M new'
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
  expect(source).toContain('12m · 2.8M new')
  expect(source.match(/<line /g)?.length).toBe(4)
  expect(source).toContain('>now</text>')
  expect(source).toContain('>-')
  const empty = dashboard([], 900)
  expect(empty).toContain('fill="#3f8f5b" opacity=".65">0')
  const active = dashboard([{ ...r, state: 'running', section: 'NEEDS ATTENTION', usage_incomplete: true }], 900)
  expect(active).not.toContain('fill="#c96442" opacity="1">1')
  expect(active).toContain('fill="#b77b16" opacity="1">1')
  expect(active).toContain('New tokens · shown · total in + out 2.8M · cache hit 0% · incomplete</title>')
  expect(active).not.toContain('2.8M+')
})

test('limit ring geometry, pressure, health, stale and missing projection', () => {
  const now = 1800000000
  const limit: import('../types').Limit = {
    name: 'primary', source: 'codex', used_pct: 62, window_minutes: 300, resets_at: now + 11400,
    at: now, pace: 'watch', projected_pct: 91, fresh: true, age: 0
  }
  const source = dashboard([], now, [limit])
  expect(source).toContain('viewBox="0 0 680 130"')
  expect(source).toContain('r="25"')
  expect(source).toContain('pathLength="100" stroke-dasharray="62 100"')
  expect(source).toContain('>62%</text>')
  expect(source).toContain('codex · 5h')
  expect(source).toContain('used 62% · resets in 3h 10m · projected 91% at reset')
  expect(source.match(/height="64"/g)?.length).toBe(4)
  for (const [pace, color] of [['healthy', '#3f8f5b'], ['watch', '#b77b16'], ['will-run-out', '#c4453c'],
    ['exhausted now', '#c4453c'], ['unknown', '#888888']] as const) {
    expect(dashboard([], now, [{ ...limit, pace }])).toContain(`stroke="${color}"`)
  }
  const stale = { ...limit, at: now - 600, fresh: false, age: 600 }
  const old = dashboard([], now, [stale])
  expect(old).toContain('stroke="#b77b16"')
  expect(old).not.toContain('opacity=".5"')
  expect(old).toContain('10m old')
  expect(old).toContain('projected 91%')
  const weekly = { ...limit, name: 'secondary', used_pct: 25, window_minutes: 10080, projected_pct: 101 }
  const multiple = dashboard([], now, [limit, weekly])
  expect(multiple).toContain('>25%</text>')
  expect(multiple).toContain('codex · weekly')
  expect(multiple).toContain('\ncodex · 5h · used 62%')
  expect(dashboard([], now, [{ ...weekly, fresh: false }, limit])).toContain('>62%</text>')
  expect(dashboard([], now, [stale, { ...weekly, fresh: false }])).toContain('>25%</text>')
  expect(dashboard([], now, [{ ...limit, resets_at: null, projected_pct: null }])).toContain('reset unknown')
  const empty = dashboard([], now, [])
  expect(empty).not.toContain('<circle')
  expect(empty).toContain('x="452" y="2" width="218"')
  expect(empty.match(/height="64"/g)?.length).toBe(3)
})

test('real snapshot shows new work and red old Codex pace; stuck counts once as needs you', () => {
  const { rows, limits, now } = fixture as import('../types').Snapshot
  const target = rows.find((r) => r.session_id.startsWith('fc22958d'))!
  expect(rowDetail(target, now).metadata).toContain('171.7k new')
  expect(tokens(target.tokens)).toContain('171.7k new · fresh 143k')
  const source = dashboard(rows, now, limits)
  expect(source).toContain('stroke="#c4453c"')
  expect(source).toContain('>76%</text>')
  expect(source).toContain('10h old')
  expect(source).not.toContain('stale ')
  expect(counts(rows)).toBe('4 need you · 0 working · 65 earlier')
  const stuck = { ...target, state: 'running', stuck: true, section: 'NEEDS ATTENTION' as const }
  const active = { ...target, state: 'running', section: 'ACTIVE' as const }
  const groups = bySection([stuck, active])
  expect(groups.ACTIVE.length).toBe(1)
  expect(groups['NEEDS ATTENTION'].length).toBe(1)
  expect(counts([stuck, active])).toBe('1 need you · 1 working · 0 earlier')
  expect(attentionKey(stuck)).not.toBe(attentionKey({ ...stuck, stuck: false }))
  expect(pressingLimit([{ ...limits[0], source: 'first', projected_pct: 81 }, limits[0]])?.source).toBe('codex')
  expect(rowDetail({ ...target, actual_model: null, model: 'default', requested: 'grok' }, now).metadata).toContain('grok')
  expect(rowDetail({ ...target, state: 'failed', reason: 'launch refused' }, now).activity).toContain('failed · launch refused')
  expect(rowDetail({ ...target, problems: ['6 of 24 commands failed'] }, now).metadata).toContain('6 failed cmds')
  expect(rowDetail({ ...target, problems: ['6 of 25 commands failed'] }, now).metadata).not.toContain('failed cmds')
  expect(rowDetail({ ...target, actual_model: 'default', model: 'default', requested: null }, now).metadata).not.toContain('default')
  expect(elapsed(4321)).toBe('1h 12m')
  expect(elapsed(125)).toBe('2m 5s')
})
