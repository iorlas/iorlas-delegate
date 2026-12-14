import type { Overview, Session, SpendData, StopReport } from './types';
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
async function responseJson<T>(url: string, init: RequestInit): Promise<T> {
  const response = await fetch(url, { cache: 'no-store', ...init });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof body.error === 'string' ? body.error : `HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}
async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  if (init.method === 'POST') return responseJson<T>(url, init);
  const controller = new AbortController();
  const abort = () => controller.abort();
  init.signal?.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(abort, 10000);
  try {
    const cancelled = new Promise<never>((_, reject) => {
      controller.signal.addEventListener('abort', () => {
        reject(new DOMException('GET deadline or cancellation', 'AbortError'));
      }, { once: true });
    });
    if (init.signal?.aborted) abort();
    return await Promise.race([responseJson<T>(url, { ...init, signal: controller.signal }), cancelled]);
  } finally {
    clearTimeout(timer);
    init.signal?.removeEventListener('abort', abort);
  }
}
export const api = {
  ping: (signal?: AbortSignal) => request<{ root: string; version: string }>('/api/ping', { signal }),
  spend: (days = 30, signal?: AbortSignal) => request<SpendData>(`/api/spend?days=${days}`, { signal }),
  history: (offset = 0, signal?: AbortSignal) => request<{
    rows: Overview['rows']; issues: Overview['issues']; next: number; remaining: number }>(
    `/api/history?offset=${offset}`, { signal }),
  overview: (signal?: AbortSignal) => request<Overview>('/api/overview', { signal }),
  session: (id: string, after = 0, signal?: AbortSignal) => request<Session>(
    `/api/session?${new URLSearchParams({ id, after: String(after) })}`, { signal },
  ),
  stop: (session: string) => request<StopReport>('/api/stop', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ session }),
  }),
};
