import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App from './App';
import { api } from './api';
import { WatchView } from './WatchView';
import { favicon, notifyCompletion, useTabState } from './watchSignals';
import sessionFixture from '../fixtures/session.json';
import overviewFixture from '../fixtures/overview.json';
import type { Overview, Session } from './types';
const session = { ...sessionFixture, state: 'running' } as Session;
const overview = overviewFixture as Overview;
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); location.hash = ''; });
it('opens watch without navigation and Escape returns to the session', async () => {
  location.hash = `#/watch/${session.session_id}`;
  vi.spyOn(api, 'overview').mockResolvedValue(overview);
  vi.spyOn(api, 'session').mockResolvedValue(session);
  vi.spyOn(api, 'ping').mockResolvedValue({ root: '/fixture', version: 'test' });
  render(<App/>);
  expect(await screen.findByRole('heading', { level: 1, name: session.title })).toBeVisible();
  expect(screen.queryByRole('navigation')).toBeNull();
  expect(screen.getByRole('link', { name: 'Exit watch' })).toHaveAttribute('href', `#/session/${session.session_id}`);
  expect(screen.getByLabelText('Keyboard shortcuts')).toBeVisible();
  await waitFor(() => expect(document.title).toBe(`Working · ${session.title}`));
  fireEvent.keyDown(window, { key: 'Escape' });
  expect(location.hash).toBe(`#/session/${session.session_id}`);
});
it('updates selected tab title and all inline favicon states, including disconnect', () => {
  const icon = document.createElement('link'); icon.id = 'favicon'; document.head.append(icon);
  function Tab({ data, disconnected = false }: { data?: Session; disconnected?: boolean }) {
    useTabState(0, data, disconnected); return null;
  }
  const { rerender } = render(<Tab/>);
  expect(icon.href).toBe(favicon('idle'));
  rerender(<Tab data={session}/>); expect(icon.href).toBe(favicon('working'));
  rerender(<Tab data={{ ...session, state: 'done' }}/>);
  expect(icon.href).toBe(favicon('done')); expect(document.title).toBe(`Finished · ${session.title}`);
  rerender(<Tab data={{ ...session, state: 'failed' }}/>); expect(icon.href).toBe(favicon('failed'));
  rerender(<Tab data={session} disconnected/>);
  expect(icon.href).toBe(favicon('idle')); expect(document.title).toContain('Disconnected');
  icon.remove();
});
it('pulses only for appended activity, stops in silence and on finish, and respects reduced motion', () => {
  vi.useFakeTimers();
  let reduced = false;
  const listeners: (() => void)[] = [];
  vi.stubGlobal('matchMedia', () => ({ get matches() { return reduced; },
    addEventListener: (_: string, listener: () => void) => listeners.push(listener), removeEventListener: vi.fn() }));
  const { container, rerender, unmount } = render(<WatchView session={session} now={overview.now} disconnected={false}/>);
  const pulse = () => container.querySelector('.watch-pulse');
  const next = (n: number) => ({ ...session, next: session.next + n, activity: [...session.activity,
    { n: session.next + n - 1, k: 'message' as const, s: 'finished' as const, t: 'New evidence', at: overview.now }] });
  try {
    expect(pulse()).toBeNull();
    rerender(<WatchView session={{ ...session, next: session.next + 1 }} now={overview.now} disconnected={false}/>);
    expect(pulse()).toBeNull();
    rerender(<WatchView session={session} now={overview.now} disconnected={false}/>);
    rerender(<WatchView session={next(1)} now={overview.now} disconnected={false}/>);
    expect(pulse()).toBeInTheDocument(); expect(container.querySelector('.watch-arrived')).toBeInTheDocument();
    expect(screen.getByLabelText('Latest activity').children).toHaveLength(3);
    act(() => vi.advanceTimersByTime(1000)); expect(pulse()).toBeNull();
    rerender(<WatchView session={next(2)} now={overview.now} disconnected={false}/>); expect(pulse()).not.toBeNull();
    rerender(<WatchView session={{ ...next(2), state: 'done' }} now={overview.now} disconnected={false}/>);
    expect(pulse()).toBeNull(); expect(screen.getByLabelText('Terminal outcome')).toBeVisible();
    reduced = true; act(() => listeners.forEach(listener => listener()));
    rerender(<WatchView session={next(3)} now={overview.now} disconnected={false}/>); expect(pulse()).toBeNull();
    expect(container.querySelector('.watch-arrived')).toBeNull();
    reduced = false; act(() => listeners.forEach(listener => listener()));
    rerender(<WatchView session={next(4)} now={overview.now} disconnected/>); expect(pulse()).toBeNull();
  } finally { unmount(); vi.useRealTimers(); }
});
it('requests notification permission only on opt-in and deduplicates completion across remounts', async () => {
  const requestPermission = vi.fn().mockResolvedValue('granted');
  const delivered = vi.fn();
  class BrowserNotification {
    static permission = 'granted'; static requestPermission = requestPermission;
    constructor(title: string) { delivered(title); }
  }
  vi.stubGlobal('Notification', BrowserNotification);
  const { rerender, unmount } = render(<WatchView session={session} now={overview.now} disconnected={false}/>);
  const toggle = screen.getByRole('checkbox');
  expect(toggle).not.toBeChecked(); expect(requestPermission).not.toHaveBeenCalled();
  fireEvent.click(toggle);
  await waitFor(() => expect(toggle).toBeChecked()); expect(requestPermission).toHaveBeenCalledOnce();
  expect(localStorage.getItem('delegate.watch.notify')).toBe('true');
  const done = { ...session, state: 'done' } as Session;
  rerender(<WatchView session={done} now={overview.now} disconnected={false}/>);
  await waitFor(() => expect(delivered).toHaveBeenCalledOnce());
  await notifyCompletion(done); expect(delivered).toHaveBeenCalledOnce();
  unmount(); render(<WatchView session={done} now={overview.now} disconnected={false}/>);
  expect(screen.getByRole('checkbox')).toBeChecked(); expect(delivered).toHaveBeenCalledOnce();
  const other = { ...done, session_id: 'b'.repeat(32) };
  localStorage.setItem(`delegate.watch.notified.${other.session_id}`, '1');
  await notifyCompletion(other); expect(delivered).toHaveBeenCalledOnce();
});
it('handles denied permission without enabling notifications', async () => {
  class Denied { static requestPermission = vi.fn().mockResolvedValue('denied'); }
  vi.stubGlobal('Notification', Denied);
  render(<WatchView session={session} now={overview.now} disconnected={false}/>);
  fireEvent.click(screen.getByRole('checkbox'));
  expect(await screen.findByText(/permission was denied/)).toBeVisible();
  expect(screen.getByRole('checkbox')).not.toBeChecked();
});
