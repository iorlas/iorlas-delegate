import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import overviewFixture from '../fixtures/overview.json';
import sessionFixture from '../fixtures/session.json';
import { ApiError, api } from './api';
import { startPolling, useClock, useConsoleData } from './polling';
import type { Overview, Session } from './types';
import { defined } from './value';

const overview = overviewFixture as Overview,
  session = sessionFixture as Session;
const flush = async () => {
  await act(async () => {
    for (let i = 0; i < 12; i++) await Promise.resolve();
  });
};
function hidden(value: boolean) {
  Object.defineProperty(document, 'hidden', { configurable: true, value });
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: value ? 'hidden' : 'visible' });
  document.dispatchEvent(new Event('visibilitychange'));
}
beforeEach(() => {
  vi.useFakeTimers();
  hidden(false);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
describe('visibility polling', () => {
  it('polls at 2s visible, pauses hidden, refreshes once on return, and cleans up', async () => {
    const task = vi.fn().mockResolvedValue(undefined);
    const stop = startPolling(task);
    await flush();
    expect(task).toHaveBeenCalledTimes(1);
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(task).toHaveBeenCalledTimes(2);
    hidden(true);
    await act(() => vi.advanceTimersByTimeAsync(9999));
    expect(task).toHaveBeenCalledTimes(2);
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(task).toHaveBeenCalledTimes(2);
    hidden(false);
    await flush();
    expect(task).toHaveBeenCalledTimes(3);
    stop();
    await act(() => vi.advanceTimersByTimeAsync(20000));
    expect(task).toHaveBeenCalledTimes(3);
  });
  it('aborts an obsolete in-flight request on visibility changes', async () => {
    const signals: AbortSignal[] = [];
    const stop = startPolling(async (signal) => {
      signals.push(signal);
      await new Promise(() => {});
    });
    hidden(true);
    expect(defined(signals[0]).aborted).toBe(true);
    hidden(false);
    expect(signals).toHaveLength(2);
    stop();
    expect(defined(signals[1]).aborted).toBe(true);
  });
});
describe('console data hook', () => {
  it('loads, appends incremental activity using next, and ignores older or equal now snapshots', async () => {
    const list = vi
      .spyOn(api, 'overview')
      .mockResolvedValueOnce({ ...overview, now: 100 })
      .mockResolvedValueOnce({ ...overview, now: 102 })
      .mockResolvedValueOnce({ ...overview, now: 101, rows: [] })
      .mockResolvedValueOnce({ ...overview, now: 102, rows: [] });
    const detail = vi
      .spyOn(api, 'session')
      .mockResolvedValueOnce({ ...session, activity: session.activity.slice(0, 2), next: 2 })
      .mockResolvedValueOnce({ ...session, activity: session.activity.slice(2, 4), next: 4 });
    const { result } = renderHook(() => useConsoleData(session.session_id));
    expect(result.current.loading).toBe(true);
    await flush();
    expect(result.current.session?.activity).toHaveLength(2);
    expect(result.current.loading).toBe(false);
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(defined(detail.mock.calls[1])[1]).toBe(2);
    expect(result.current.session?.activity).toHaveLength(4);
    await act(() => vi.advanceTimersByTimeAsync(4000));
    expect(list).toHaveBeenCalledTimes(4);
    expect(detail).toHaveBeenCalledTimes(2);
    expect(result.current.overview?.now).toBe(102);
    expect(result.current.overview?.rows.length).toBe(12);
  });
  it('retains data when disconnected, clears notice after success, skips detail while hidden', async () => {
    vi.spyOn(api, 'overview')
      .mockResolvedValueOnce({ ...overview, now: 100 })
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValue({ ...overview, now: 103 });
    const detail = vi.spyOn(api, 'session').mockResolvedValue(session);
    const { result } = renderHook(() => useConsoleData(session.session_id));
    await flush();
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(result.current.disconnected).toBe(true);
    expect(result.current.session?.answer).toBe(session.answer);
    act(() => hidden(true));
    await act(() => vi.advanceTimersByTimeAsync(10000));
    expect(detail).toHaveBeenCalledTimes(1);
    expect(result.current.disconnected).toBe(true);
    act(() => hidden(false));
    await flush();
    expect(detail).toHaveBeenCalledTimes(2);
  });
  it('represents unknown and invalid sessions distinctly without requesting malformed IDs', async () => {
    vi.spyOn(api, 'overview').mockResolvedValue(overview);
    const detail = vi.spyOn(api, 'session').mockRejectedValue(new ApiError(404, 'unknown session'));
    const { result, rerender } = renderHook(({ id }) => useConsoleData(id), {
      initialProps: { id: session.session_id },
    });
    await flush();
    expect(result.current.unknown).toBe(true);
    expect(result.current.disconnected).toBe(false);
    rerender({ id: '<script>' });
    await flush();
    expect(result.current.invalid).toBe(true);
    expect(detail).toHaveBeenCalledTimes(1);
  });
  it('never applies an abandoned session response to the newly selected session', async () => {
    vi.spyOn(api, 'overview').mockResolvedValue(overview);
    let resolve!: (s: Session) => void;
    vi.spyOn(api, 'session')
      .mockImplementationOnce(
        () =>
          new Promise<Session>((r) => {
            resolve = r;
          }),
      )
      .mockResolvedValue({ ...session, session_id: defined(overview.rows[0]).session_id });
    const { result, rerender } = renderHook(({ id }) => useConsoleData(id), {
      initialProps: { id: session.session_id },
    });
    await flush();
    rerender({ id: defined(overview.rows[0]).session_id });
    await flush();
    await act(async () => resolve(session));
    expect(result.current.session?.session_id).toBe(defined(overview.rows[0]).session_id);
  });
});

it('keeps data after a stalled GET deadline and recovers on the next poll', async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response(JSON.stringify(overview)))
    .mockImplementationOnce(() => new Promise(() => {}))
    .mockResolvedValue(new Response(JSON.stringify({ ...overview, now: overview.now + 12 })));
  vi.stubGlobal('fetch', fetch);
  const { result, unmount } = renderHook(() => useConsoleData());
  await flush();
  const lastResponse = result.current.lastResponseAt;
  await act(() => vi.advanceTimersByTimeAsync(12000));
  expect(result.current.disconnected).toBe(true);
  expect(result.current.overview?.rows).toEqual(overview.rows);
  expect(result.current.lastResponseAt).toBe(lastResponse);
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(result.current.disconnected).toBe(false);
  expect(result.current.lastResponseAt).toBeGreaterThan(lastResponse);
  expect(fetch).toHaveBeenCalledTimes(3);
  unmount();
});

it('freezes clock renders while hidden and refreshes once on return', async () => {
  const renders = vi.fn();
  const { result, unmount } = renderHook(() => {
    renders();
    return useClock(100);
  });
  await act(() => vi.advanceTimersByTimeAsync(1000));
  const before = result.current;
  act(() => hidden(true));
  const count = renders.mock.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(10000));
  expect(renders).toHaveBeenCalledTimes(count);
  act(() => hidden(false));
  expect(renders).toHaveBeenCalledTimes(count + 1);
  expect(result.current).toBeGreaterThan(before);
  unmount();
});
it('does no initial work when mounted hidden', async () => {
  hidden(true);
  const task = vi.fn().mockResolvedValue(undefined);
  const stop = startPolling(task);
  await act(() => vi.advanceTimersByTimeAsync(20000));
  expect(task).not.toHaveBeenCalled();
  hidden(false);
  await flush();
  expect(task).toHaveBeenCalledTimes(1);
  stop();
});
