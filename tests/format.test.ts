import fixture from './fixtures/pane'
import { expect, test } from 'claude-code/testing'
import type { Row, Snapshot } from '../types'
import { appearance, elapsed, rowDetail, licencePills, licenceColor, tokenChip, groups, tailIcon, plainPill,
  dimensions, ownerName, tabFor, working, strip, spendColor, relative, age, tailSvg } from '../hooks/format'

test('real fixture has neutral unverified ticks, alert text and the licences line', () => {
  const { rows, licences, now } = fixture as Snapshot
  expect(rows.filter((r) => r.verification_text.startsWith('✓ accepted')).length).toBe(0)
  for (const r of rows.filter((r) => r.state === 'done')) {
    expect(['🏁', '✉']).toContain(appearance(r, true).glyph)
    expect(appearance(r, true).color).not.toBe('success')
  }
  const r = rows.find((r) => r.state === 'done' && r.alert.level === 'good')!
  expect(appearance({ ...r, verification_text: '✓ accepted · gate' }, true).glyph).toBe('✅')
  expect(appearance({ ...r, verification_text: '✓ accepted · gate' }).color).toBe('success')
  const open = rows.find((r) => r.alert.why === 'result not read yet')!
  expect(rowDetail(open, now).activity).toBe('✉ result not read yet')
  const codex = licences.find((p) => p.source === 'codex')!
  expect(licences[0].source).toBe('codex')
  expect(licences[1].text).toBe('🔴 Grok ✕3')
  expect(licenceColor(licences[1])).toBe('error')
  expect(licenceColor({ ...codex, level: 1 })).toBe('warning')
  expect(licenceColor(licences.find((p) => p.source === 'claude')!)).toBe('success')
  expect(licenceColor(licences.find((p) => p.source === 'glm')!)).toBe('muted')
  expect(licences.find((p) => p.source === 'glm')!.text).toBe('○ GLM')
  expect(licences.find((p) => p.source === 'claude')!.text).toBe('🟢 Claude 20%')
  const all = licences
  expect(licencePills(all).visible.length).toBe(4)
  expect(licencePills(all).hidden).toBe(1)
  expect(licencePills([...licences.slice(0, 4), { ...codex, level: 0, hollow: true }]).hidden).toBe(0)
  expect(licencePills([...licences.slice(0, 4), codex]).visible.length).toBe(5)
  expect(ownerName(r, r.parent_id!)).toBe('This session')
  expect(ownerName(r, 'fresh')).not.toBe('This session')
})

test('the pane uses feed severity, without local wait thresholds', () => {
  const base = fixture.rows[0] as Row
  const running = { ...base, state: 'running', stuck: false, current_since: 1,
    waiting_on: 'model' as const, ended_at: null, alert: { level: 'good' as const, why: null } }
  expect(appearance(running).color).toBe('claude')
  expect(appearance({ ...running, alert: { level: 'watch', why: 'quiet 4m' } }).color).toBe('warning')
  expect(rowDetail({ ...running, alert: { level: 'problem', why: 'running 1h' } }, 9000).activity).toBe('running 1h')
  expect(elapsed(4321)).toBe('1h 12m')
  expect(elapsed(125)).toBe('2m 5s')
  expect(rowDetail({ ...running, harness: 'codex', actual_model: 'gpt-5', started_at: 8880 }, 9000).metadata).toBe('took 2m')
})

test('activity strip has a fixed window, bounded minimum bars, escaping and only new-token labels', () => {
  const { activity, spend, now } = fixture as Snapshot
  const rows = fixture.rows.map((r) => ({ ...r, title: '<& unsafe' })) as Row[]
  const source = strip(rows, activity, spend, now)
  expect(source).toContain('&lt;&amp; unsafe')
  expect(source).toContain('2.1M new')
  expect(source).not.toContain('tok')
  expect(dimensions(source).width).toBeLessThanOrEqual(680)
  expect(dimensions(source).height).toBeLessThanOrEqual(130)
  expect(source).toContain('-1d')
  const bars = [...source.matchAll(/<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)"/g)]
  expect(bars.length).toBe(activity.lanes.reduce((n, lane) => n + lane.session_ids.length, 0))
  for (const bar of bars) {
    expect(Number(bar[1])).toBeGreaterThanOrEqual(3)
    expect(Number(bar[3])).toBeGreaterThanOrEqual(3)
    expect(Number(bar[1]) + Number(bar[3])).toBeLessThanOrEqual(590)
  }
  expect(spendColor(spend)).toBe('warning')
  expect(spendColor({ ...spend, level: 1 })).toBe('warning')
  expect(spendColor({ ...spend, level: 2 })).toBe('error')
  expect(spendColor({ ...spend, level: 0, day: { ...spend.day, hit: null } })).toBe('muted')
})

test('activity scale starts at window edge, includes short and active states, and pulses to now', () => {
  const now = fixture.now
  const rows = ['launching', 'queued', 'verifying', 'running', 'done'].map((state, i) => ({
    ...fixture.rows[0], session_id: String(i), title: state, state, started_at: null,
    created_at: now - 1, ended_at: state === 'done' ? now - 0.5 : null,
    alert: { level: 'good', why: null }
  })) as Row[]
  const activity = { start: now - 21600, end: now, lanes: [
    { harness: 'claude', session_ids: rows.map((r) => r.session_id), text: 'Claude · 5 runs' }
  ] }
  const source = strip(rows, activity, fixture.spend, now)
  expect(source).toContain('-6h')
  expect([...source.matchAll(/<rect /g)].length).toBe(5)
  expect([...source.matchAll(/width="3"/g)].length).toBe(5)
  expect([...source.matchAll(/<animate /g)].length).toBe(4)
  const five = strip(rows, { ...activity, lanes: Array(5).fill(activity.lanes[0]) }, fixture.spend, now)
  expect(dimensions(five).height).toBe(130)
})

test('token chips are plain text and operation icons stay unchanged', () => {
  expect(tokenChip(171000)).toBe(' · 171k new')
  expect(tokenChip(0)).toBe('')
  expect(tokenChip(null)).toBe('')
  expect(tokenChip(1000)).toBe(' · 1k new')
  expect(plainPill('🔴 Grok ✕3')).toBe('● Grok ✕3')
  const kinds = ['message', 'command', 'read', 'edit', 'search', 'test', 'error', 'final']
  expect(kinds.map((k) => tailIcon(k, true))).toEqual(['💬', '⚡', '📖', '✏️', '🔍', '🧪', '❌', '🏁'])
  expect(kinds.map((k) => tailIcon(k, false))).toEqual(['"', '$', 'r', '+', '/', '?', '✕', '✓'])
  const base = fixture.rows[0] as Row
  const rows = [{ ...base, parent_id: 'earlier', section: 'Earlier' },
    { ...base, parent_id: 'busy', state: 'running' }, { ...base, parent_id: 'own' }] as Row[]
  expect(groups(rows, 'own').map((g) => g.id)).toEqual(['own', 'busy', 'earlier'])
})

test('ages stay relative through fourteen days; metadata names each model once', () => {
  const now = new Date(2026, 11, 22, 12).getTime() / 1000
  expect(relative(null, now)).toBe('—')
  expect(relative(now - 60, now)).toBe('1m ago')
  expect(relative(now - 86400, now)).toBe('yesterday')
  for (const days of [2, 4, 14]) expect(relative(now - days * 86400, now)).toBe(`${days}d ago`)
  expect(relative(now - 15 * 86400, now)).toBe('Dec 7')
  for (const [harness, model] of [['grok', 'grok'], ['claude', 'claude-haiku-5-5'], ['codex', 'gpt-5']]) {
    const row = { ...fixture.rows[0], harness, actual_model: model, started_at: null } as Row
    expect(rowDetail(row, now).metadata).toBe(harness === 'codex' ? 'codex · gpt-5' : model)
  }
})

test('finished ages stay narrow and tails keep icons without decorative bars', () => {
  expect(age(null, 100)).toBe('—')
  for (const [seconds, expected] of [[12, '12s'], [60, '1m'], [1966, '33m'], [4321, '1h'], [259200, '3d']] as const)
    expect(age(1000000 - seconds, 1000000)).toBe(expected)
  const source = tailSvg([{ kind: 'command', at: 88, text: 'echo hi' }], 100)
  expect(source).toContain('⚡ echo hi')
  expect(source).not.toContain('│')
})

test('Now keeps working and finished rows together while only working rows count', () => {
  const rows = ['running', 'launching', 'queued', 'verifying', 'done'].map((state) => ({
    ...fixture.rows[0], state, section: state === 'done' ? 'Since you left' : 'Working'
  })) as Row[]
  expect(rows.map(tabFor)).toEqual(['Live', 'Live', 'Live', 'Live', 'Live'])
  expect(rows.filter(working).length).toBe(4)
  expect(tabFor({ ...rows[0], section: 'Needs you' })).toBe('Needs you')
  expect(tabFor({ ...rows[0], section: 'Earlier' })).toBe('Earlier')
})
