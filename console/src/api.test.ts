import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError } from './api';
afterEach(() => vi.unstubAllGlobals());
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
    expect(fetch).toHaveBeenCalledWith('/api/session?id=a%26b&after=42', expect.objectContaining({ signal: controller.signal }));
  });
  it('posts the existing stop body and surfaces API errors', async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(new Response('{"survivors":[],"uncertain":false}'))
      .mockResolvedValueOnce(new Response('{"error":"unknown session"}', { status: 404 }))
      .mockResolvedValueOnce(new Response('unavailable', { status: 503 }));
    vi.stubGlobal('fetch', fetch);
    await expect(api.stop('abc')).resolves.toEqual({ survivors: [], uncertain: false });
    expect(fetch).toHaveBeenCalledWith('/api/stop', expect.objectContaining({
      method: 'POST', body: '{"session":"abc"}', headers: { 'Content-Type': 'application/json' },
    }));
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
