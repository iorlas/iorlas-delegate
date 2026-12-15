import { act, fireEvent, render, renderHook, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { OverviewPage } from './App';
import { History } from './components';
import { attention, recent } from './model';
import { readOpened, useOpened } from './storage';
import raw from '../fixtures/overview.json';
import type { Overview, SessionRow } from './types';
const data = raw as Overview, now = data.now;
const terminal = { ...data.rows[0]!, state: 'failed', answered: false, stop_requested: false, ended_at: now - 1 } as SessionRow;
it.each(['failed', 'interrupted', 'unknown'] as const)
('limits terminal %s attention to unopened results ending in the last 24 hours', state => {
  const row = { ...terminal, state }, issues = [{ session: row.session_id, kind: 'denied' as const, text: 'denied' }];
  expect(attention(row, now, issues).review).toBe(true);
  expect(attention(row, now, issues, [row.session_id]).review).toBe(false);
  expect(attention({ ...row, ended_at: now - 86400 }, now, issues).review).toBe(true);
  expect(attention({ ...row, ended_at: now - 86400 - .001 }, now, issues).review).toBe(false);
  expect(attention({ ...row, ended_at: now + 1 }, now, issues).review).toBe(false);
  expect(attention({ ...row, ended_at: null, last_activity_at: now - 90000 }, now, issues).review).toBe(false);
});
it('keeps live silence and stuck actionable regardless of age or acknowledgment; a denial alone is quiet', () => {
  for (const state of ['running', 'launching'] as const) {
    const row = { ...terminal, state, ended_at: null, created_at: now - 90000, last_activity_at: now - 90000 };
    expect(attention(row, now, [], [row.session_id]).review).toBe(true);
    expect(attention({ ...row, last_activity_at: now }, now,
      [{ session: row.session_id, kind: 'denied', text: 'denied' }], [row.session_id]).review).toBe(false);
    expect(attention({ ...row, last_activity_at: now, stuck: true }, now, [], [row.session_id]).review).toBe(true);
    expect(recent(row, now)).toBe(false);
  }
});
it('baselines a fresh profile once, preserves post-baseline unread results and persists bulk opens', () => {
  vi.spyOn(Date, 'now').mockReturnValue(now * 1000);
  try {
    const old = { ...terminal, session_id: 'old', created_at: now - 8 * 86400, ended_at: now - 1 };
    const next = { ...terminal, session_id: 'new', ended_at: now + 1 };
    const first = renderHook(({ rows }) => useOpened(rows), { initialProps: { rows: [old] } });
    expect(first.result.current.opened).toEqual([old.session_id]);
    expect(localStorage.getItem('delegate.baseline')).toBe(String(now));
    expect(readOpened()).toEqual([]);
    first.rerender({ rows: [old, next] });
    expect(first.result.current.opened).not.toContain('new');
    act(() => first.result.current.mark(['new', 'other']));
    expect(readOpened()).toEqual(['new', 'other']); first.unmount();
    vi.mocked(Date.now).mockReturnValue((now + 100) * 1000);
    const again = renderHook(() => useOpened([old, next, { ...next, session_id: 'unopened' }]));
    expect(again.result.current.opened).toContain('new');
    expect(again.result.current.opened).not.toContain('unopened');
    expect(localStorage.getItem('delegate.baseline')).toBe(String(now));
  } finally { vi.restoreAllMocks(); }
});
it('retains the baseline and opens in memory when storage is unavailable', () => {
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked'); });
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked'); });
  try {
    const { result } = renderHook(() => useOpened([{ ...terminal, ended_at: Date.now() / 1000 - 1 }]));
    expect(result.current.opened).toContain(terminal.session_id);
    act(() => result.current.mark('read')); expect(result.current.opened).toContain('read');
  } finally { vi.restoreAllMocks(); }
});
it('caps attention at five, expands in place, and clears terminal rows while keeping live evidence', () => {
  localStorage.setItem('delegate.baseline', '0');
  const rows = Array.from({ length: 8 }, (_, i) => ({ ...terminal, session_id: String(i), title: `Result ${i}` }));
  rows.push({ ...terminal, session_id: 'live', title: 'Live worker', state: 'running', last_activity_at: now - 80 });
  const snapshot = { ...data, rows, issues: [] };
  // biome-ignore lint/correctness/noComponentHookFactories: Test-local stateful fixture.
  function Fleet() {
    const { opened, mark } = useOpened(rows);
    return <OverviewPage data={snapshot} running={[rows.at(-1)!]} now={now} opened={opened} clear={mark}/>;
  }
  const { container } = render(<Fleet/>), lane = screen.getByRole('region', { name: 'Need you' });
  expect(lane.querySelectorAll('[data-worker]')).toHaveLength(5);
  expect(lane.querySelectorAll('.lane-owner')).toHaveLength(5);
  const hash = location.hash;
  fireEvent.click(within(lane).getByRole('button', { name: '+4 more' }));
  expect(lane.querySelectorAll('[data-worker]')).toHaveLength(9); expect(location.hash).toBe(hash);
  fireEvent.click(within(lane).getByRole('button', { name: 'Show less' }));
  expect(lane.querySelectorAll('[data-worker]')).toHaveLength(5);
  fireEvent.click(within(lane).getByRole('button', { name: 'Clear' }));
  expect(lane.querySelectorAll('[data-worker]')).toHaveLength(1);
  expect(readOpened()).toHaveLength(9); expect(screen.getByText('0 new')).toBeVisible();
  expect(within(lane).queryByRole('button', { name: 'Clear' })).toBeNull();
  expect(container.querySelectorAll('[data-worker]')).toHaveLength(9);
});
it('moves expired results out of Overview while preserving searchable historical problems', () => {
  const old = { ...terminal, session_id: 'old', created_at: now - 8 * 86400, ended_at: now - 86401, title: 'Yesterday failure' };
  const { rerender } = render(<OverviewPage data={{ ...data, rows: [old, terminal] }} running={[]} now={now} opened={[]}/>);
  expect(screen.queryByText(old.title)).toBeNull(); expect(screen.getByText('1 new')).toBeVisible();
  rerender(<History rows={[old]} now={now} opened={[old.session_id]}/>);
  fireEvent.click(screen.getByRole('button', { name: 'Problems' }));
  expect(screen.getByRole('link', { name: old.title })).toBeVisible();
});
it('shows no new results or terminal attention on a fresh profile', () => {
  const rows = [terminal, { ...terminal, session_id: 'done', state: 'done' as const }];
  // biome-ignore lint/correctness/noComponentHookFactories: Test-local stateful fixture.
  function Fresh() {
    const { opened, mark } = useOpened(rows);
    return <OverviewPage data={{ ...data, rows, issues: [] }} running={[]} now={now} opened={opened} clear={mark}/>;
  }
  render(<Fresh/>);
  expect(screen.getByText('0 new')).toBeVisible(); expect(screen.getByText('0 need you')).toBeVisible();
  expect(screen.queryByRole('region', { name: 'Need you' })).toBeNull();
});
it('keeps running and recent results in exactly one launcher group, ordered by live start then result end', () => {
  const row = (id: string, parent: string, state: SessionRow['state'], at: number): SessionRow => ({
    ...terminal, session_id: id, parent_id: parent, owner: parent, title: id, state,
    created_at: now - 200, started_at: at, ended_at: state === 'running' ? null : at, last_activity_at: now,
  });
  const rows = [row('a-live', 'A', 'running', now - 100), row('a-read', 'A', 'done', now - 1),
    row('a-new', 'A', 'done', now - 50), row('b-live', 'B', 'running', now - 10),
    row('c-result', 'C', 'done', now - 3), row('d-result', 'D', 'done', now - 2)];
  const { container } = render(<OverviewPage data={{ ...data, rows, issues: [] }} running={rows.filter(r => r.state === 'running')}
    now={now} opened={['a-read']}/>);
  const groups = [...container.querySelectorAll('.conversation-group')];
  expect(groups).toHaveLength(4);
  expect(groups.map(group => group.querySelector('strong')?.textContent)).toEqual(['B', 'A', 'D', 'C']);
  expect(screen.getAllByRole('group', { name: 'Conversation A A' })).toHaveLength(1);
  expect([...groups[1]!.querySelectorAll('[data-worker]')].map(el => el.getAttribute('data-worker')))
    .toEqual(['a-live', 'a-new', 'a-read']);
  const copy = groups[1]!.querySelector('button')!;
  expect(copy).toHaveAccessibleName('Copy launcher ID'); expect(copy).not.toHaveAttribute('tabindex', '-1');
});
