import fixture from './fixtures/pane'
import { expect, test } from 'claude-code/testing'
import type { Row, Snapshot } from '../types'
import { rowColor, modelAlias, elapsed, rowStatus, licenceColor, tailIcon, working, age, statusText, plain, newTokens, limitCaption } from '../hooks/format'

test('real fixture retains done labels, feed alert text and licence severity', () => {
  const { rows, licences, now } = fixture as Snapshot
  expect(rows.filter((r) => r.verification_text.startsWith('✓ accepted')).length).toBe(0)
  for (const r of rows.filter((r) => r.state === 'done')) {
    expect(rowStatus(r)).toBe(r.section === 'Needs you' ? 'review' : 'done')
  }
  const r = rows.find((r) => r.state === 'done' && r.alert.level === 'good')!
  expect(rowColor(r)).toBe('success')
  const codex = licences.find((p) => p.source === 'codex')!
  expect(licences[0].source).toBe('codex')
  expect(licences[1].text).toBe('🔴 Grok ✕3')
  expect(licenceColor(licences[1])).toBe('error')
  expect(licenceColor({ ...codex, level: 1 })).toBe('warning')
  expect(licenceColor(licences.find((p) => p.source === 'claude')!)).toBe('success')
  expect(licenceColor(licences.find((p) => p.source === 'glm')!)).toBe('muted')
  expect(licences.find((p) => p.source === 'glm')!.text).toBe('○ GLM')
  expect(licences.find((p) => p.source === 'claude')!.text).toBe('🟢 Claude 20%')
})

test('the pane uses feed severity, without local wait thresholds', () => {
  const base = fixture.rows[0] as Row
  const running = { ...base, state: 'running', stuck: false, current_since: 1,
    waiting_on: 'model' as const, ended_at: null, alert: { level: 'good' as const, why: null } }
  expect(rowColor(running)).toBe('claude')
  expect(rowColor({ ...running, alert: { level: 'watch', why: 'quiet 4m' } })).toBe('warning')
  expect(elapsed(4321)).toBe('1h 12m')
  expect(elapsed(125)).toBe('2m 5s')
})

test('operation icons stay unchanged', () => {
  const kinds = ['message', 'command', 'read', 'edit', 'search', 'test', 'error', 'final']
  expect(kinds.map((k) => tailIcon(k, true))).toEqual(['💬', '⚡', '📖', '✏️', '🔍', '🧪', '❌', '🏁'])
  expect(kinds.map((k) => tailIcon(k, false))).toEqual(['"', '$', 'r', '+', '/', '?', '✕', '✓'])

})

test('finished ages stay narrow', () => {
  expect(age(null, 100)).toBe('—')
  for (const [seconds, expected] of [[12, '12s'], [60, '1m'], [1966, '33m'], [4321, '1h'], [259200, '3d']] as const)
    expect(age(1000000 - seconds, 1000000)).toBe(expected)

})

test('interruption, owner stops and attention retain their distinct row labels', () => {
  const base = { ...fixture.rows[0], stuck: false, failed: false, stop_requested: false } as Row
  expect(rowStatus({ ...base, state: 'interrupted' })).toBe('interrupted')
  expect(rowStatus({ ...base, state: 'owner-stopped' })).toBe('stopped')
  expect(rowStatus({ ...base, state: 'needs-attention' })).toBe('review')
  expect(rowColor({ ...base, state: 'failed', failed: true, stop_requested: true })).toBe('subtle')
  expect(rowStatus({ ...base, state: 'needs-attention' })).toBe('review')
})


test('model cells prefer short aliases and shorten vendor model names when no alias was recorded', () => {
  const base = fixture.rows[0] as Row
  expect(modelAlias({ ...base, requested: 'sol', actual_model: 'gpt-6.1-sol' })).toBe('sol')
  expect(modelAlias({ ...base, requested: null, actual_model: 'gpt-6.1-sol' })).toBe('sol')
  expect(modelAlias({ ...base, requested: 'claude-haiku-5-5' })).toBe('haiku')
  expect(modelAlias({ ...base, requested: null, actual_model: 'claude-fable-5-5' })).toBe('fable')
})


test('done is a dot and timeline text removes markdown and preserves emoji', () => {
  expect(statusText({ ...fixture.rows[0], state: 'done', section: 'Since you left' } as Row)).toBe('●')
  expect(plain('**Plan**\n* first item\n✅ `done`')).toBe('Plan\nfirst item\n✅ done')
  expect(plain('🇹🇷 **Ready**')).toBe('🇹🇷 Ready')
})


test('pane counts only fresh input plus output and keeps incomplete counts unknown', () => {
  const row = fixture.rows[0] as Row
  expect(newTokens({ ...row, tokens: { ...row.tokens, in: 5000000, cached: 4999600, fresh: 400, out: 100 } })).toBe(500)
  expect(newTokens({ ...row, tokens: { ...row.tokens, fresh: 0, out: 0 } })).toBe(0)
  expect(newTokens({ ...row, tokens: { ...row.tokens, fresh: null, out: 100 } })).toBeNull()
  expect(newTokens({ ...row, tokens: { ...row.tokens, fresh: 400, out: null } })).toBeNull()
  const limit = { ...fixture.limits[0], used_pct: 20, projected_pct: 30, resets_at: 259200 }
  expect(limitCaption(limit, 0)).toBe('resets 3d')
  expect(limitCaption({ ...limit, projected_pct: 101 }, 0)).toBe('runs out')
  expect(limitCaption(undefined, 0)).toBe('no data')
})
