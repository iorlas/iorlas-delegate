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
it.each(['launching', 'running', 'queued', 'verifying', 'done', 'failed', 'stopped', 'interrupted', 'unknown'] as const)
('classifies %s by delivery and operational evidence, independently of outcome', state => {
  for (const delivered of [false, true]) for (const age of [-1, 0, 59, 60, 600, 601, 90000]) {
    const row: SessionRow = { ...session, state, delivered, ended_at: now - age, stuck: false,
      last_activity_at: now - age, answered: false, stop_requested: false };
    const issues = [{ session: row.session_id, kind: 'denied' as const, text: 'denied' }];
    const expected = live(row) ? age >= 60 : age >= 0;
    expect(attention(row, now, issues).review).toBe(expected);
    expect(attention({ ...row, answered: true, stop_requested: true }, now, issues).review).toBe(expected);
    expect(attention(row, now, issues, [row.session_id]).review).toBe(live(row) && age >= 60);
  }
  expect(attention({ ...session, state, last_activity_at: null }, now).silence).toBe(0);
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
  expect(screen.getAllByText('5 attention')[0]).toBeVisible();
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
    { window_minutes: 15, name: 'primary', used: 30, resets_at: data.now + 900 },
    { window_minutes: 300, name: 'secondary', used: 10, resets_at: null }] } } });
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

it('successful undelivered results do not ask the owner to collect agent output', () => {
  const row = { ...session, state: 'done' as const, delivered: false, ended_at: now - 90000, stuck: false };
  expect(attention(row, now).review).toBe(false);
  render(<OverviewPage data={{ ...data, rows: [row], issues: [] }} running={[]} now={now} opened={[]}/>);
  expect(screen.queryByRole('region', { name: 'Attention' })).toBeNull();
  expect(screen.getByText('0 attention')).toBeVisible();
});
