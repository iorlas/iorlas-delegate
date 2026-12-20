import fixture from './fixtures/pane'
import { expect, test } from 'claude-code/testing'
import type { Row, Snapshot } from '../types'
import { appearance, elapsed, rowDetail, limitTile, dimensions, ownerName, timeline, pressingLimit } from '../hooks/format'

test('real fixture has neutral unverified ticks, alert text and the retained red limit ring', () => {
  const { rows, limits, now } = fixture as Snapshot
  expect(rows.filter((r) => r.verification_text.startsWith('✓ accepted')).length).toBe(0)
  for (const r of rows.filter((r) => r.state === 'done')) {
    expect(appearance(r, true).glyph).toBe('✓')
    expect(appearance(r, true).color).not.toBe('success')
  }
  const r = rows.find((r) => r.state === 'done' && r.alert.level === 'good')!
  expect(appearance({ ...r, verification_text: '✓ accepted · gate' }, true).glyph).toBe('✅')
  expect(appearance({ ...r, verification_text: '✓ accepted · gate' }).color).toBe('success')
  const open = rows.find((r) => r.alert.why === 'result never collected')!
  expect(rowDetail(open, now).activity).toBe('result never collected')
  const source = limitTile(limits, now)
  expect(source).toContain('stroke="#c4453c"')
  expect(source).toContain('>76%</text>')
  expect(source).toContain('10h old')
  expect(source).not.toContain('Session starts')
  expect(source).not.toContain('New tokens')
  expect(dimensions(source)).toEqual({ width: 240, height: 68 })
  expect(pressingLimit(limits)?.source).toBe('codex')
  expect(ownerName(r, r.parent_id!)).toBe('This session')
  expect(ownerName(r, 'fresh')).not.toBe('This session')
})

test('the pane uses feed severity, without local wait thresholds', () => {
  const base = fixture.rows[0] as Row
  const running = { ...base, state: 'running', stuck: false, current_since: 1,
    waiting_on: 'model' as const, alert: { level: 'good' as const, why: null } }
  expect(appearance(running).color).toBe('claude')
  expect(appearance({ ...running, alert: { level: 'watch', why: 'quiet 4m' } }).color).toBe('warning')
  expect(rowDetail({ ...running, alert: { level: 'problem', why: 'running 1h' } }, 9000).activity).toBe('running 1h')
  expect(elapsed(4321)).toBe('1h 12m')
  expect(elapsed(125)).toBe('2m 5s')
})

test('retained timeline stays within native SVG bounds and escapes worker titles', () => {
  const rows = fixture.rows.slice(0, 10).map((r) => ({ ...r, title: '<& unsafe' })) as Row[]
  const source = timeline(rows, fixture.now)
  expect(source).toContain('&lt;&amp;')
  expect(dimensions(source).width).toBeLessThanOrEqual(680)
  expect(dimensions(source).height).toBeLessThanOrEqual(290)
})
