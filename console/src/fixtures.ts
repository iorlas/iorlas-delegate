import overviewFixture from '../fixtures/overview.json';
import sessionFixture from '../fixtures/session.json';
import type { Overview, Session } from './types';
import { live, start } from './model';
// Opt-in development only. All timestamps move together so the sample remains useful.
export function installFixtures() {
  const original = window.fetch.bind(window);
  const data = structuredClone(overviewFixture) as Overview;
  const delta = Date.now() / 1000 - data.now;
  data.now += delta;
  for (const row of data.rows) for (const field of ['created_at', 'started_at', 'ended_at', 'last_activity_at'] as const) if (row[field] != null) row[field] += delta;
  for (const q of Object.values(data.quota ?? {})) { q.at += delta; for (const w of q.windows) if (w.resets_at != null) w.resets_at += delta; }
  const details = new Map<string, Session>();
  for (const row of data.rows) {
    const template = structuredClone(sessionFixture) as Session;
    const shift = start(row) - start(template);
    const session = { ...template, ...row, answer: live(row) ? '' : template.answer,
      activity: row.state === 'launching' ? [] : template.activity.map(item => ({ ...item, at: item.at + shift })),
      turns: row.state === 'launching' ? [] : template.turns.map(turn => ({ ...turn, at: turn.at + shift })),
    };
    if (live(row) && row.state !== 'launching') session.activity.push({ n: 10, id: 'current', k: 'command', s: 'running', t: 'pnpm exec vitest run', at: row.last_activity_at ?? start(row) });
    session.next = session.activity.length;
    details.set(row.session_id, session);
  }
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  window.fetch = async (input, init) => {
    const url = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url, location.origin);
    if (init?.signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    if (url.pathname === '/api/overview') return json({ ...data, now: Date.now() / 1000 });
    if (url.pathname === '/api/session') {
      const session = details.get(url.searchParams.get('id') ?? '');
      return session ? json({ ...session, activity: session.activity.filter(item => item.n >= Number(url.searchParams.get('after') ?? 0)) }) : json({ error: 'unknown session' }, 404);
    }
    if (url.pathname === '/api/stop' && init?.method === 'POST') {
      const { session: id } = JSON.parse(String(init.body));
      const detail = details.get(id), row = data.rows.find(r => r.session_id === id);
      if (!detail || !row) return json({ error: 'unknown session' }, 404);
      for (const value of [detail, row]) { value.state = 'stopped'; value.ended_at = Date.now() / 1000; value.stop_requested = true; }
      return json({ survivors: [], uncertain: false });
    }
    return original(input, init);
  };
}
