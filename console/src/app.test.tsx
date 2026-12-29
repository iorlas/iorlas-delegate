import { within, act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import App, { OverviewPage } from './App';
import { api } from './api';
import { installFixtures } from './fixtures';
import overviewFixture from '../fixtures/overview.json';
import sessionFixture from '../fixtures/session.json';
import type { Overview, Session } from './types';
const overview = overviewFixture as Overview, session = sessionFixture as Session;
beforeEach(() => localStorage.setItem('delegate.baseline', '0'));
afterEach(() => { vi.restoreAllMocks(); location.hash = ''; });
it('opens session deep links, remembers only the viewed session, and updates title and current links', async () => {
  location.hash = `#/session/${session.session_id}`;
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: '9.8.7-test' });
  vi.spyOn(api, 'overview').mockResolvedValue(overview);
  vi.spyOn(api, 'session').mockResolvedValue({ ...session, harness_version: '0.1.0',
    harness_update: { installed: '0.1.0', latest: '0.2.0', pinned: null, behind: true, upgrade: 'codex update' } });
  render(<App/>);
  expect(await screen.findByRole('heading', { level: 1, name: session.title })).toBeInTheDocument();
  expect(await screen.findByText(`${session.harness} 0.1.0 · behind`)).toHaveAttribute('title', 'codex update');
  await waitFor(() => expect(JSON.parse(localStorage.getItem('delegate.opened')!)).toEqual([session.session_id]));
  expect(document.title).toBe('(4) Delegate');
  fireEvent.click(screen.getByRole('link', { name: 'Skip to content' }));
  expect(screen.getByRole('main')).toHaveFocus();
  expect(await screen.findAllByText('v9.8.7-test')).toHaveLength(1);
  act(() => { location.hash = '#/'; fireEvent(window, new HashChangeEvent('hashchange')); });
  expect(await screen.findByText('4 running')).toBeInTheDocument();
  expect(screen.getAllByText('4 attention')[0]).toBeVisible();
  expect(screen.getByRole('region', { name: 'Attention' }).querySelector(`[data-worker="${session.session_id}"]`)).toBeNull();
  expect(screen.getAllByRole('link', { name: 'Overview' })[0]!).toHaveAttribute('aria-current', 'page');
});
it('uses hash routes for unknown sessions and rejects malformed IDs without detail fetches', async () => {
  location.hash = '#/session/not-a-session';
  vi.spyOn(api, 'overview').mockResolvedValue(overview);
  const detail = vi.spyOn(api, 'session');
  render(<App/>);
  expect(await screen.findByRole('heading', { name: 'Invalid session link' })).toBeInTheDocument();
  expect(detail).not.toHaveBeenCalled();
});
it('serves rebased fixture data, cursor slices, unknown IDs, and Stop without network', async () => {
  const original = window.fetch;
  try {
    installFixtures();
    const data = await api.overview();
    expect(data.rows).toHaveLength(12); expect(Math.abs(data.now - Date.now() / 1000)).toBeLessThan(1);
    const detail = await api.session(session.session_id);
    expect(detail.activity).toHaveLength(10); expect(detail.next).toBe(10);
    expect((await api.session(session.session_id, 8)).activity.map(i => i.n)).toEqual([8, 9]);
    expect(detail.activity[0]!.at - detail.started_at!).toBe(2);
    await expect(api.session('f'.repeat(32))).rejects.toMatchObject({ status: 404 });
    expect(await api.stop(data.rows[0]!.session_id)).toEqual({ survivors: [], uncertain: false });
    expect((await api.overview()).rows[0]!.state).toBe('stopped');
  } finally { window.fetch = original; }
});

it('serves Spend fixtures locally', async () => {
  const original = window.fetch;
  try {
    installFixtures();
    location.hash = '#/spend';
    render(<App/>);
    expect(await screen.findByRole('heading', { name: 'Spend' })).toBeInTheDocument();
    await waitFor(() => expect(location.hash).toBe('#/spend'));
    const spend = await api.spend(7);
    expect(spend.days).toBe(7); expect(spend.totals.in).toBe(1400);
  } finally { window.fetch = original; }
});

it('shows elapsed stale time in the Disconnected notice and clears it after recovery', async () => {
  vi.useFakeTimers();
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  vi.spyOn(api, 'overview').mockResolvedValueOnce(overview).mockRejectedValueOnce(new Error('timeout'))
    .mockResolvedValue({ ...overview, now: overview.now + 4 });
  const { unmount } = render(<App/>);
  try {
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByRole('main').querySelector('[role=status]')).toHaveTextContent('Connection lost. Last response 2 secs ago');
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(screen.getByRole('main').querySelector('[role=status]')).toHaveTextContent('Last response 3 secs ago');
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(screen.getByRole('main').querySelector('[role=status]')).toBeEmptyDOMElement();
  } finally { unmount(); vi.useRealTimers(); }
});

it('keeps recent outcomes in their conversations with clear worker counts', () => {
  const running = overview.rows.filter(row => ['running', 'launching'].includes(row.state));
  const { rerender } = render(<OverviewPage data={overview} running={running} now={overview.now + 3} opened={[]}/>);
  expect(screen.getByText('4 running')).toBeInTheDocument();
  expect(screen.getAllByText('5 attention')[0]).toBeInTheDocument();
  const workers = screen.getByRole('region', { name: 'Current workers' });
  expect(within(workers).getAllByLabelText('Elapsed')).toHaveLength(7);
  expect(workers.querySelectorAll('[data-worker]')).toHaveLength(7);
  const group = screen.getByRole('group', { name: /Conversation Console release 5807c46f-1/ });
  const links = [...group.querySelectorAll('.worker-title')];
  expect(links.slice(0, 3).map(a => a.textContent)).toEqual(
    ['Inspect slow startup', 'Measure command coverage', 'Build the delegate console']);
  expect(links).toHaveLength(4);
  expect(screen.queryByRole('region', { name: 'Recently ended' })).toBeNull();
  rerender(<OverviewPage data={{ ...overview, rows: [], issues: [] }} running={[]} now={overview.now} opened={[]}/>);
  expect(screen.getByText('0 running')).toBeInTheDocument();
  expect(screen.getByText('Ask your agent to delegate a task.')).toBeInTheDocument();
});

it('parses durable command routes independently of the session ID', async () => {
  const command = session.activity.find(item => item.k === 'command')!;
  location.hash = `#/session/${session.session_id}?cmd=${command.n}`;
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  vi.spyOn(api, 'overview').mockResolvedValue(overview);
  const detail = vi.spyOn(api, 'session').mockResolvedValue(session);
  const { container } = render(<App/>);
  await waitFor(() => expect(container.querySelector('[data-selected="true"]')).toBeInTheDocument());
  expect(detail).toHaveBeenCalledWith(session.session_id, 0, expect.any(AbortSignal));
});


it('resolves system theme changes and preserves an explicit saved preference', async () => {
  const media = new EventTarget();
  const query = Object.assign(media, { matches: false });
  vi.stubGlobal('matchMedia', () => query);
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  vi.spyOn(api, 'overview').mockResolvedValue(overview);
  localStorage.setItem('delegate.theme', 'system');
  const { unmount } = render(<App/>);
  try {
    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
    act(() => { query.matches = true; query.dispatchEvent(new Event('change')); });
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
    fireEvent.change(screen.getByLabelText('Theme'), { target: { value: 'light' } });
    expect(localStorage.getItem('delegate.theme')).toBe('light');
    act(() => query.dispatchEvent(new Event('change')));
    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
    await screen.findByText('4 running');
  } finally { unmount(); vi.unstubAllGlobals(); localStorage.removeItem('delegate.theme'); }
});

it('shows a harness pin and install command without a behind mark', async () => {
  location.hash = `#/session/${session.session_id}`;
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  vi.spyOn(api, 'overview').mockResolvedValue(overview);
  const command = 'mise install --force npm:example@1.2.3';
  vi.spyOn(api, 'session').mockResolvedValue({ ...session, harness: 'pi', harness_version: '1.2.3',
    harness_update: { installed: '1.2.3', latest: '2.0.0', pinned: '1.2.3', behind: true, upgrade: command } });
  render(<App/>);
  expect(await screen.findByText('pi 1.2.3 · pinned 1.2.3')).toHaveAttribute('title', command);
  expect(screen.queryByText(/· behind/)).not.toBeInTheDocument();
});

it('returns to History with filters, scroll and the opened worker focus restored', async () => {
  location.hash = '#/history';
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  vi.spyOn(api, 'overview').mockResolvedValue(overview);
  const row = overview.rows[4]!;
  vi.spyOn(api, 'session').mockResolvedValue({ ...session, ...row });
  render(<App/>);
  const search = await screen.findByRole('searchbox');
  fireEvent.change(search, { target: { value: 'CSP' } });
  fireEvent.click(screen.getByRole('button', { name: 'Problems' }));
  const main = screen.getByRole('main'); main.scrollTop = 120;
  const link = screen.getByRole('link', { name: /Check CSP/ });
  fireEvent.click(link);
  await screen.findByRole('heading', { level: 1, name: row.title });
  expect(screen.getByRole('link', { name: 'Back to History' })).toHaveAttribute('href', '#/history');
  fireEvent.click(screen.getByRole('link', { name: 'Back to History' }));
  expect(await screen.findByRole('searchbox')).toHaveValue('CSP');
  expect(screen.getByRole('button', { name: 'Problems' })).toHaveAttribute('aria-pressed', 'true');
  await waitFor(() => expect(screen.getByRole('link', { name: /Check CSP/ })).toHaveFocus());
  expect(main.scrollTop).toBe(120);
  expect(screen.queryByLabelText('Unopened problem')).toBeNull();
});

it('excludes unidentified launchers from known conversation counts', () => {
  const running = overview.rows.filter(row => ['running', 'launching'].includes(row.state))
    .map(row => ({ ...row, parent_id: 'unscoped' }));
  render(<OverviewPage data={{ ...overview, rows: running }} running={running} now={overview.now} opened={[]}/>);
  expect(screen.getByText('4 running')).toBeInTheDocument();
  expect(screen.getByRole('group', { name: /Conversation Unidentified launcher/ })).toBeInTheDocument();
});

it('serves forty fixture workers in five conversations and freezes after the disconnected snapshot', async () => {
  const original = window.fetch;
  history.replaceState(null, '', '/?fixture=fleet&disconnected=1');
  try {
    installFixtures(); const data = await api.overview();
    expect(data.rows).toHaveLength(36); expect(data.history_omitted).toBe(4);
    expect((await api.history()).rows).toHaveLength(20); expect(new Set(data.rows.map(row => row.parent_id)).size).toBe(5);
    await expect(api.overview()).rejects.toThrow('Fixture disconnected');
  } finally { window.fetch = original; history.replaceState(null, '', '/'); }
});
it('distinguishes healthy, unavailable and stale quota without inventing headroom', async () => {
  vi.useFakeTimers();
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  vi.spyOn(api, 'overview').mockResolvedValueOnce({ ...overview, quota: {} })
    .mockResolvedValueOnce({ ...overview, now: overview.now + 2, quota: { codex: { at: overview.now + 2, reached: null,
      windows: [{ window_minutes: 10080, name: 'primary', used: 41, resets_at: overview.now + 86400 }] } } })
    .mockResolvedValue({ ...overview, now: overview.now + 4, quota: { codex: { at: overview.now - 500, reached: null,
      windows: [{ window_minutes: 10080, name: 'primary', used: 41, resets_at: overview.now + 86400 }] } } });
  const { container, unmount } = render(<App/>);
  try {
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByRole('button', { name: 'Quota' })).toHaveTextContent('Quota unavailable');
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByRole('button', { name: 'Quota' })).not.toHaveTextContent('Quota unavailable');
    expect(container.querySelector('.quota-bar')).toHaveTextContent('Codex · weekly · 59% left');
    expect(container.querySelector('.quota-bar small')).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(2000)); expect(container.querySelector('.quota-mini')).toHaveTextContent('stale');
  } finally { unmount(); vi.useRealTimers(); }
});
it('opens a remote session and shows machine availability', async () => {
  const id = `pix~${session.session_id}`;
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  const detail = vi.spyOn(api, 'session').mockResolvedValue({ ...session, session_id: id, read_only: true });
  vi.spyOn(api, 'overview').mockResolvedValue({ ...overview, machine_status: 'pix 0.190.0: no answer (off or idle)' });
  location.hash = `#/session/${id}`;
  render(<App/>);
  expect(await screen.findByRole('heading', { level: 1, name: session.title })).toBeInTheDocument();
  expect(detail).toHaveBeenCalledWith(id, 0, expect.any(AbortSignal));
  act(() => { location.hash = '#/'; fireEvent(window, new HashChangeEvent('hashchange')); });
  await waitFor(() => expect(screen.getByRole('main')).toHaveTextContent('pix 0.190.0: no answer (off or idle)'));
});
