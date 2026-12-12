import type { Overview, Session, SpendData, StopReport } from './types';
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(url, { cache: 'no-store', ...init });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof body.error === 'string' ? body.error : `HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}
export const api = {
  ping: (signal?: AbortSignal) => request<{ root: string; version: string }>('/api/ping', { signal }),
  spend: (days = 30, signal?: AbortSignal) => request<SpendData>(`/api/spend?days=${days}`, { signal }),
  overview: (signal?: AbortSignal) => request<Overview>('/api/overview', { signal }),
  session: (id: string, after = 0, signal?: AbortSignal) => request<Session>(
    `/api/session?${new URLSearchParams({ id, after: String(after) })}`, { signal },
  ),
  stop: (session: string) => request<StopReport>('/api/stop', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ session }),
  }),
};
