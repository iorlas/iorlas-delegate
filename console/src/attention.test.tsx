import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App, { OverviewPage } from './App';
import { SessionView } from './SessionView';
import { ConversationGroups } from './components';
import { attention, live } from './model';
import { api } from './api';
import raw from '../fixtures/overview.json';
import detail from '../fixtures/session.json';
import type { Overview, Session, SessionRow } from './types';
const data = raw as Overview, session = detail as Session, now = data.now;
afterEach(() => { vi.restoreAllMocks(); location.hash = ''; });
it.each(['launching', 'running', 'done', 'failed', 'stopped', 'interrupted', 'unknown'] as const)
('classifies %s with independent silence, denial and command evidence', state => {
  for (const denied of [false, true]) for (const silent of [false, true]) for (const failures of [0, 2]) {
    const row: SessionRow = { ...session, state, last_activity_at: now - (silent ? 180 : 1),
      commands: { total: 6, failed: failures } };
    const issues = denied ? [{ session: row.session_id, kind: 'denied' as const, text: 'denied' }] : [];
    expect(attention(row, now, issues).review).toBe(state === 'failed' || denied || live(row) && silent);
  }
  expect(attention({ ...session, state, last_activity_at: null }, now).silence).toBe(0);
});
it('counts overlapping attention once and preserves stable tiers through polls', () => {
  const rows = data.rows.slice(0, 7), running = rows.filter(live);
  const { container, rerender } = render(<OverviewPage data={data} running={running} now={now} opened={[]}/>);
  expect(screen.getByRole('button', { name: '3 to review' })).toHaveAttribute('href', '#/?attention=1');
  const order = () => [...container.querySelectorAll('[data-worker]')].map(row => row.getAttribute('data-worker'));
  const before = order();
  expect(before.slice(0, 3)).toEqual([rows[1]!.session_id, rows[6]!.session_id, rows[4]!.session_id]);
  rerender(<OverviewPage data={{ ...data, rows: [...data.rows].reverse() }} running={running} now={now + 1} opened={[]}/>);
  expect(order()).toEqual(before);
});
it('keeps the attention filter in the hash across navigation and reload', async () => {
  location.hash = '#/?attention=1';
  vi.spyOn(api, 'overview').mockResolvedValue(data);
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  const view = render(<App/>);
  const control = await screen.findByRole('button', { name: '3 to review' });
  expect(control).toHaveAttribute('aria-pressed', 'true');
  expect(view.container.querySelectorAll('[data-worker]')).toHaveLength(3);
  act(() => { location.hash = '#/history'; fireEvent(window, new HashChangeEvent('hashchange')); });
  await screen.findByRole('searchbox');
  act(() => { location.hash = '#/?attention=1'; fireEvent(window, new HashChangeEvent('hashchange')); });
  expect(await screen.findByRole('button', { name: '3 to review' })).toHaveAttribute('aria-pressed', 'true');
  view.unmount(); render(<App/>);
  expect(await screen.findByRole('button', { name: '3 to review' })).toHaveAttribute('aria-pressed', 'true');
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
it('keeps constrained quota and reset in the same window and omits unconstrained quota', () => {
  const running = data.rows.filter(live);
  const { rerender } = render(<OverviewPage data={data} running={running} now={now} opened={[]}/>);
  const quota = screen.getByRole('link', { name: /Weekly 16% left/ });
  expect(quota).toHaveAttribute('title', expect.stringContaining(new Date(data.quota!.codex!.windows[1]!.resets_at! * 1000)
    .toLocaleString()));
  expect(quota).not.toHaveAttribute('title', expect.stringContaining(new Date(data.quota!.codex!.windows[0]!.resets_at! * 1000)
    .toLocaleString()));
  rerender(<OverviewPage data={{ ...data, quota: { codex: { at: now, reached: null,
    windows: [{ label: 'weekly', used: 41, resets_at: now + 100 }] } } }} running={running} now={now} opened={[]}/>);
  expect(screen.queryByRole('progressbar')).toBeNull();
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
