import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App, { OverviewPage } from './App';
import { SessionView } from './SessionView';
import { ConversationGroups } from './components';
import { attention, live } from './model';
import { duration, stateLabel } from './humanize';
import { api } from './api';
import raw from '../fixtures/overview.json';
import detail from '../fixtures/session.json';
import type { Overview, Session, SessionRow } from './types';
const data = raw as Overview, session = detail as Session, now = data.now;
afterEach(() => { vi.restoreAllMocks(); location.hash = ''; });
it.each(['launching', 'running', 'done', 'failed', 'stopped', 'interrupted', 'unknown'] as const)
('classifies %s with independent silence, denial and command evidence', state => {
  for (const denied of [false, true]) for (const silent of [false, true]) for (const failures of [0, 2]) {
    const row: SessionRow = { ...session, state, answered: false, stop_requested: false, last_activity_at: now - (silent ? 180 : 1),
      commands: { total: 6, failed: failures } };
    const issues = denied ? [{ session: row.session_id, kind: 'denied' as const, text: 'denied' }] : [];
    expect(attention(row, now, issues).review).toBe(['failed', 'unknown'].includes(state) && !row.answered
      || state === 'interrupted' || live(row) && silent);
  }
  expect(attention({ ...session, state, last_activity_at: null }, now).silence).toBe(0);
});
it.each(['failed', 'unknown', 'interrupted', 'stopped', 'done'] as const)
('%s needs the person only without an answer or a recorded stop, and never for denials alone', state => {
  const row: SessionRow = { ...session, state, ended_at: now - 1, answered: false, stop_requested: false };
  const denial = [{ session: row.session_id, kind: 'denied' as const, text: 'denied' }];
  const needs = state === 'failed' || state === 'unknown' || state === 'interrupted';
  expect(attention(row, now).review).toBe(needs);
  expect(attention(row, now, denial).review).toBe(needs);
  expect(attention({ ...row, answered: true }, now).review).toBe(state === 'interrupted');
  expect(attention({ ...row, stop_requested: true }, now).review).toBe(state === 'failed' || state === 'unknown');
  expect(attention({ ...row, answered: true, stop_requested: true }, now).review).toBe(false);
  expect(attention({ ...row, state: 'done', answered: true }, now, denial).problem).toBe(true);
});
it.each([
  ['running', true, true, 'Stuck'], ['running', false, false, 'Working'], ['done', true, false, 'Finished'],
] as const)('stuck=%s on %s session: attention %s, label %s', (state, stuck, review, label) => {
  const row: SessionRow = { ...session, state, stuck, last_activity_at: now - 1, commands: { total: 0, failed: 0 }, problems: [] };
  expect(attention(row, now, [], [row.session_id]).review).toBe(review);
  expect(stateLabel(row)).toBe(label);
});
it('counts overlapping attention once and preserves stable tiers through polls', () => {
  const rows = data.rows.slice(0, 7), running = rows.filter(live);
  const { container, rerender } = render(<OverviewPage data={data} running={running} now={now} opened={[]}/>);
  expect(screen.getAllByText('4 need you')[0]).toBeVisible();
  expect(container.querySelectorAll('[data-worker]')).toHaveLength(data.rows.length);
  const order = () => [...container.querySelectorAll('[data-worker]')].map(row => row.getAttribute('data-worker'));
  const before = order();
  expect(new Set(before).size).toBe(before.length);
  rerender(<OverviewPage data={{ ...data, rows: [...data.rows].reverse() }} running={running} now={now + 1} opened={[]}/>);
  expect(order()).toEqual(before);
});
it('shows every completion unread until opened without duplicating the lane', () => {
  const { container, rerender } = render(<OverviewPage data={data} running={data.rows.filter(live)} now={now} opened={[]}/>);
  expect(container.querySelectorAll('.unread-dot')).toHaveLength(data.rows.filter(row => !live(row)).length);
  rerender(<OverviewPage data={data} running={data.rows.filter(live)} now={now}
    opened={data.rows.map(row => row.session_id)}/>);
  expect(container.querySelectorAll('.unread-dot')).toHaveLength(0);
});
it.each(['denied', 'failed', 'latest', 'error'])('resolves %s evidence without repeating a terminal heading', async target => {
  const s = { ...session, state: 'failed' as const };
  const { container } = render(<SessionView session={s} overview={data} now={now} disconnected={false} commandTarget={target}/>);
  if (target === 'error') expect(document.getElementById('terminal-error')).toHaveFocus();
  else if (target === 'latest') {
    expect(document.activeElement).toHaveClass('message');
  } else {
    await waitFor(() => expect(container.querySelector('[data-selected]')).toBeInTheDocument());
    const selected = container.querySelector('[data-selected]')!;
    expect(selected).toHaveAttribute('open');
    expect(selected.querySelector('summary')).toHaveFocus();
    if (target === 'denied') expect(selected.textContent).toContain('Network access denied by sandbox');
    if (target === 'failed') {
      fireEvent.keyDown(window, { key: 'f' });
      expect(container.querySelector('[data-selected]')).not.toBe(selected);
    }
  }
  expect(screen.queryByRole('heading', { name: /^Failed ·/ })).toBeNull();
});
it('keeps both quota meters visible with resets attached to their own window', async () => {
  vi.spyOn(api, 'overview').mockResolvedValue(data);
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  render(<App/>);
  const quota = await screen.findByRole('button', { name: 'Quota' });
  expect(quota.querySelectorAll('progress')).toHaveLength(2);
  expect(quota).toHaveTextContent('5 h · 62% left'); expect(quota).toHaveTextContent('weekly · 16% left');
  fireEvent.click(quota);
  expect(screen.getByText(/resets in 2h/)).toBeInTheDocument();
  expect(screen.getByText(new RegExp(`resets in ${duration(data.quota!.codex!.windows[1]!.resets_at! - data.now)}`)))
    .toBeInTheDocument();
});
it('shows each window the API returns under its own label, for any provider', async () => {
  vi.spyOn(api, 'overview').mockResolvedValue({ ...data, quota: { acme: { at: data.now, reached: null, windows: [
    { window_minutes: 10080, label: '15 min', used: 30, resets_at: data.now + 900 },
    { window_minutes: 10080, label: '5 h', used: 10, resets_at: null }] } } });
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  render(<App/>);
  const quota = await screen.findByRole('button', { name: 'Quota' });
  expect(quota).toHaveTextContent('Acme · 15 min · 70% left'); expect(quota).toHaveTextContent('Acme · 5 h · 90% left');
  expect(quota.querySelectorAll('progress')[0]).toHaveValue(70);
});
it('shares the row grid across groups, with no row notes, rules or disclosures', () => {
  const { container } = render(<ConversationGroups rows={data.rows} issues={data.issues} now={now} opened={[]}/>);
  expect(container.querySelectorAll('.worker-columns')).toHaveLength(1);
  for (const row of container.querySelectorAll('[data-worker]')) {
    expect(row.querySelector('details, hr, small')).toBeNull();
    expect(row.className).not.toMatch(/border|divide/);
    expect(row.textContent).not.toMatch(/Finished|Working|Starting|High input|commands did not/);
  }
  expect(container.querySelector('.divide-y')).toBeNull();
});
