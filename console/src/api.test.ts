import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api } from './api';
import { defined } from './value';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
describe('typed API client', () => {
  it('requests only same-origin overview JSON with no cache', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ now: 12 })));
    vi.stubGlobal('fetch', fetch);
    expect(await api.overview()).toEqual({ now: 12 });
    expect(fetch).toHaveBeenCalledWith('/api/overview', expect.objectContaining({ cache: 'no-store' }));
  });
  it('encodes session IDs and incremental after offset', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}'));
    vi.stubGlobal('fetch', fetch);
    const controller = new AbortController();
    await api.session('a&b', 42, controller.signal);
    expect(fetch).toHaveBeenCalledWith(
      '/api/session?id=a%26b&after=42',
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
  });
  it('posts the existing stop body and surfaces API errors', async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(new Response('{"survivors":[],"uncertain":false}'))
      .mockResolvedValueOnce(new Response('{"error":"unknown session"}', { status: 404 }))
      .mockResolvedValueOnce(new Response('unavailable', { status: 503 }));
    vi.stubGlobal('fetch', fetch);
    await expect(api.stop('abc')).resolves.toEqual({ survivors: [], uncertain: false });
    expect(fetch).toHaveBeenCalledWith(
      '/api/stop',
      expect.objectContaining({
        method: 'POST',
        body: '{"session":"abc"}',
        headers: { 'Content-Type': 'application/json' },
      }),
    );
    await expect(api.session('abc')).rejects.toEqual(new ApiError(404, 'unknown session'));
    await expect(api.overview()).rejects.toThrow('HTTP 503');
  });
});

it('requests spend for the chosen period without cache', async () => {
  const fetch = vi.fn().mockResolvedValue(new Response('{}'));
  vi.stubGlobal('fetch', fetch);
  await api.spend(7);
  expect(fetch).toHaveBeenCalledWith('/api/spend?days=7', expect.objectContaining({ cache: 'no-store' }));
});

it.each([() => api.ping(), () => api.overview(), () => api.spend(), () => api.session('abc')])(
  'bounds each GET to ten seconds',
  async (get) => {
    vi.useFakeTimers();
    const fetch = vi.fn(() => new Promise<Response>(() => {}));
    vi.stubGlobal('fetch', fetch);
    const pending = expect(get()).rejects.toMatchObject({ name: 'AbortError' });
    await vi.advanceTimersByTimeAsync(10000);
    await pending;
    expect((defined(fetch.mock.calls[0]) as unknown as [string, RequestInit])[1].signal?.aborted).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
  },
);
it('bounds stalled response bodies and forwards caller cancellation', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: () => new Promise(() => {}) }));
  const pending = expect(api.overview()).rejects.toMatchObject({ name: 'AbortError' });
  await vi.advanceTimersByTimeAsync(10000);
  await pending;
  const controller = new AbortController();
  const cancelled = expect(api.overview(controller.signal)).rejects.toMatchObject({ name: 'AbortError' });
  controller.abort();
  await cancelled;
  expect(vi.getTimerCount()).toBe(0);
});
it('sends stop only once when its response stalls', async () => {
  vi.useFakeTimers();
  const fetch = vi.fn(() => new Promise<Response>(() => {}));
  vi.stubGlobal('fetch', fetch);
  void api.stop('abc');
  await vi.advanceTimersByTimeAsync(60000);
  expect(fetch).toHaveBeenCalledTimes(1);
});
