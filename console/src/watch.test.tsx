import { act, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import App from './App';
import { api } from './api';
import { WatchView } from './WatchView';
import { favicon, notifyAttention, useFleetNotifications, useTabState } from './watchSignals';
import sessionFixture from '../fixtures/session.json';
import overviewFixture from '../fixtures/overview.json';
import type { Overview, Session } from './types';
const session = { ...sessionFixture, state: 'running' } as Session;
const overview = overviewFixture as Overview;
beforeEach(() => localStorage.setItem('delegate.baseline', '0'));
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); location.hash = ''; });
it('opens watch without navigation and Escape returns to the session', async () => {
  location.hash = `#/watch/${session.session_id}`;
  vi.spyOn(api, 'overview').mockResolvedValue(overview);
  vi.spyOn(api, 'session').mockResolvedValue(session);
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  render(<App/>);
  expect(await screen.findByRole('heading', { level: 1, name: session.title })).toBeVisible();
  expect(screen.queryByRole('navigation')).toBeNull();
  expect(screen.getByRole('link', { name: /Exit watch/ })).toHaveAttribute('href', `#/session/${session.session_id}`);
  expect(screen.getByLabelText('Keyboard shortcuts')).toBeVisible();
  await waitFor(() => expect(document.title).toBe('(5) Delegate'));
  fireEvent.keyDown(window, { key: 'Escape' });
  expect(location.hash).toBe(`#/session/${session.session_id}`);
});
it('pushes the fleet attention count into the tab title and favicon', () => {
  const icon = document.createElement('link'); icon.id = 'favicon'; document.head.append(icon);
  // biome-ignore lint/correctness/noComponentHookFactories: Test-local hook fixture.
  function Tab({ count }: { count: number }) { useTabState(count); return null; }
  const { rerender } = render(<Tab count={0}/>);
  expect(icon.href).toBe(favicon('idle')); expect(document.title).toBe('Delegate');
  rerender(<Tab count={3}/>); expect(icon.href).toBe(favicon('notes')); expect(document.title).toBe('(3) Delegate');
  icon.remove();
});
it('pulses only for appended activity, stops in silence and on finish, and respects reduced motion', () => {
  vi.useFakeTimers();
  let reduced = false;
  const listeners: (() => void)[] = [];
  vi.stubGlobal('matchMedia', () => ({ get matches() { return reduced; },
    addEventListener: (_: string, listener: () => void) => listeners.push(listener), removeEventListener: vi.fn() }));
  const { container, rerender, unmount } = render(<WatchView session={session} now={overview.now} disconnected={false}/>);
  const pulse = () => container.querySelector('.watch-arrived');
  const next = (n: number) => ({ ...session, next: session.next + n, activity: [...session.activity,
    { n: session.next + n - 1, k: 'message' as const, s: 'finished' as const, t: 'New evidence', at: overview.now }] });
  try {
    expect(pulse()).toBeNull();
    rerender(<WatchView session={{ ...session, next: session.next + 1 }} now={overview.now} disconnected={false}/>);
    expect(pulse()).toBeNull();
    rerender(<WatchView session={session} now={overview.now} disconnected={false}/>);
    rerender(<WatchView session={next(1)} now={overview.now} disconnected={false}/>);
    expect(pulse()).toBeInTheDocument(); expect(container.querySelector('.watch-arrived')).toBeInTheDocument();
    expect(screen.getByLabelText('Latest activity').children).toHaveLength(2);
    act(() => vi.advanceTimersByTime(1000)); expect(pulse()).toBeNull();
    rerender(<WatchView session={next(2)} now={overview.now} disconnected={false}/>); expect(pulse()).not.toBeNull();
    rerender(<WatchView session={{ ...next(2), state: 'done' }} now={overview.now} disconnected={false}/>);
    expect(pulse()).toBeNull(); expect(screen.getByLabelText('Terminal outcome')).toBeVisible();
// biome-ignore lint/suspicious/useIterableCallbackReturn: forEach ignores the return value.
    reduced = true; act(() => listeners.forEach(listener => listener()));
    rerender(<WatchView session={next(3)} now={overview.now} disconnected={false}/>); expect(pulse()).toBeNull();
    expect(container.querySelector('.watch-arrived')).toBeNull();
// biome-ignore lint/suspicious/useIterableCallbackReturn: forEach ignores the return value.
    reduced = false; act(() => listeners.forEach(listener => listener()));
    rerender(<WatchView session={next(4)} now={overview.now} disconnected/>); expect(pulse()).toBeNull();
  } finally { unmount(); vi.useRealTimers(); }
});
it('opts in once and notifies fleet transitions without a Watch screen', async () => {
  const requestPermission = vi.fn().mockResolvedValue('granted'), delivered = vi.fn();
  class BrowserNotification {
    static permission = 'granted'; static requestPermission = requestPermission;
    constructor(title: string) { delivered(title); }
  }
  vi.stubGlobal('Notification', BrowserNotification);
  const fleet = renderHook(({ row, now }) => useFleetNotifications({ ...overview, now, rows: [row], issues: [] }),
    { initialProps: { row: { ...session, last_activity_at: overview.now }, now: overview.now } });
  expect(requestPermission).not.toHaveBeenCalled(); expect(delivered).not.toHaveBeenCalled();
  await act(() => fleet.result.current.toggle());
  expect(fleet.result.current.enabled).toBe(true); expect(requestPermission).toHaveBeenCalledOnce();
  fleet.rerender({ row: { ...session, last_activity_at: overview.now }, now: overview.now + 61 });
  await waitFor(() => expect(delivered).toHaveBeenCalledOnce());
  fleet.rerender({ row: { ...session, last_activity_at: overview.now }, now: overview.now + 62 });
  expect(delivered).toHaveBeenCalledOnce();
  expect(delivered).toHaveBeenLastCalledWith(expect.stringContaining('Run stuck'));
  const done = { ...session, delivered: true, last_activity_at: overview.now, ended_at: overview.now, state: 'done' as const };
  fleet.rerender({ row: done, now: overview.now + 601 });
  expect(delivered).toHaveBeenCalledOnce();
  const unclaimed = { ...done, delivered: false };
  fleet.rerender({ row: unclaimed, now: overview.now + 601 });
  expect(delivered).toHaveBeenCalledOnce();
  fleet.rerender({ row: { ...unclaimed, state: 'failed' }, now: overview.now + 601 });
  await waitFor(() => expect(delivered).toHaveBeenCalledTimes(2));
  expect(delivered).toHaveBeenLastCalledWith(expect.stringContaining('Worker needs attention'));
  await notifyAttention({ ...unclaimed, state: 'failed' }, `attention-failed-${unclaimed.last_activity_at ?? unclaimed.created_at}`);
  expect(delivered).toHaveBeenCalledTimes(2);
  fleet.unmount();
  const again = renderHook(() => useFleetNotifications({ ...overview, rows: [unclaimed] }));
  expect(again.result.current.enabled).toBe(true); expect(delivered).toHaveBeenCalledTimes(2);
});
it('handles notification permission denial without enabling delivery', async () => {
  vi.stubGlobal('Notification', { requestPermission: vi.fn().mockResolvedValue('denied') });
  const { result } = renderHook(() => useFleetNotifications(overview));
  await act(() => result.current.toggle());
  expect(result.current.enabled).toBe(false); expect(result.current.notice).toContain('permission was denied');
});

it('folds command starts and finishes into one wrapping preview with an outcome and original link', () => {
  const text = 'a very long command '.repeat(40);
  const data: Session = { ...session, activity: [
    { n: 0, k: 'command', s: 'running', id: 'attempt:one', t: text, at: 1 },
    { n: 1, k: 'message', s: 'finished', t: 'Progress', at: 2 },
    { n: 2, k: 'command', s: 'finished', id: 'attempt:one', t: text, at: 1, reason: 'ok' },
    { n: 3, k: 'command', s: 'finished', id: 'attempt:two', t: 'Other command', at: 3, reason: 'failed' },
  ] };
  render(<WatchView session={data} now={overview.now} disconnected={false}/>);
  const latest = screen.getByLabelText('Latest activity');
  expect(latest.children).toHaveLength(2);
  expect(latest.querySelectorAll('[title]')).toHaveLength(2);
  const link = latest.querySelector('a[href$="?cmd=0"]')!;
  expect(link).toHaveAttribute('title', text);
  expect(link).toHaveAttribute('href', `#/session/${session.session_id}?cmd=0`);
  expect(link).toHaveTextContent(text.trim());
  expect(latest.querySelector('[aria-label="ok"]')).toHaveTextContent('✓');
  expect(screen.getByTitle('Other command')).toBeVisible();
});

it('keeps a late completion among the latest entries even after intervening messages', () => {
  const data: Session = { ...session, activity: [
    { n: 0, k: 'command', s: 'running', id: 'one', t: 'Long command', at: 1 },
    ...[1, 2, 3, 4].map(n => ({ n, k: 'message' as const, s: 'finished' as const, t: `Message ${n}`, at: n })),
    { n: 5, k: 'command', s: 'finished', id: 'one', t: 'Long command', at: 1, reason: 'ok' },
  ] };
  render(<WatchView session={data} now={overview.now} disconnected={false}/>);
  const latest = screen.getByLabelText('Latest activity');
  expect(latest.children).toHaveLength(2);
  expect(screen.getByTitle('Long command')).toHaveAttribute('href', `#/session/${session.session_id}?cmd=0`);
  expect([...latest.children].map(item => item.textContent)).toEqual(['· Message 4', '· Message 3']);
});

it('prioritizes observed silence over a stale command and explains waiting without evidence', () => {
  const now = overview.now;
  const { rerender } = render(<WatchView session={{ ...session, last_activity_at: now - 180 }} now={now} disconnected={false}/>);
  expect(screen.getByRole('status')).toHaveTextContent('No activity for 3 min');
  expect(screen.queryByText(/Last activity/)).toBeNull();
  rerender(<WatchView session={{ ...session, state: 'launching', activity: [], last_activity_at: null }}
    now={now} disconnected={false}/>);
  expect(screen.getByText('Waiting for first activity.')).toBeVisible();
});
it.each(['done', 'failed', 'stopped', 'interrupted', 'unknown'] as const)
('summarizes %s once without embedding the recorded answer', state => {
  render(<WatchView session={{ ...session, state, answer: 'PRIVATE RECORDED ANSWER',
    problems: ['Recorded reason'], attempts: [] }} now={overview.now} disconnected={false}/>);
  expect(screen.getAllByText('Recorded reason')).toHaveLength(1);
  expect(screen.queryByText('PRIVATE RECORDED ANSWER')).toBeNull();
  expect(screen.getByRole('link', { name: /Read result/ })).toHaveAttribute('href', `#/session/${session.session_id}`);
  expect(screen.getByLabelText('Terminal outcome')).toHaveTextContent('tokens');
  expect(screen.queryByLabelText('Latest activity')).toBeNull();
});
it('freezes all evidence and clocks while disconnected and catches up on reconnect', () => {
  const { rerender } = render(<WatchView session={session} now={overview.now} disconnected={false}/>);
  const status = screen.getByRole('status').textContent;
  const changed: Session = { ...session, next: session.next + 1, activity: [...session.activity,
    { n: session.next, k: 'message', s: 'finished', t: 'New observation', at: overview.now + 60 }] };
  rerender(<WatchView session={changed} now={overview.now + 60} disconnected/>);
  expect(screen.getByText(/Disconnected · Last known state/)).toBeVisible();
  expect(screen.getByRole('status').textContent).toBe(status);
  expect(screen.queryByText('New observation')).toBeNull();
  rerender(<WatchView session={changed} now={overview.now + 60} disconnected={false}/>);
  expect(screen.getByText('New observation')).toBeVisible();
});
it('uses theme colors and distinct attention and disconnected favicons', () => {
  const root = document.documentElement;
  root.style.setProperty('--warn', '#895500'); root.style.setProperty('--dim', '#555f6d');
  expect(decodeURIComponent(favicon('idle'))).toContain('#555f6d');
  for (const state of ['notes', 'disconnected'] as const) {
    expect(decodeURIComponent(favicon(state))).toContain('#895500');
    expect(favicon(state)).not.toBe(favicon('idle'));
  }
  expect(favicon('notes')).not.toBe(favicon('disconnected'));
  root.removeAttribute('style');
});
