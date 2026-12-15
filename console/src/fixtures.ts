import overviewFixture from '../fixtures/overview.json';
import fleetFixture from '../fixtures/fleet.json';
import sessionFixture from '../fixtures/session.json';
import spendFixture from '../fixtures/spend.json';
import { add, calendarDays } from './spendModel';
import type { Overview, Session, SpendData } from './types';
import { live, start } from './model';
// Opt-in development only. All timestamps move together so the sample remains useful.
export function installFixtures() {
  const original = window.fetch.bind(window);
  const params = new URLSearchParams(location.search);
  const data = structuredClone(params.get('fixture') === 'fleet' ? fleetFixture : overviewFixture) as Overview;
  let snapshots = 0;
  const delta = Date.now() / 1000 - data.now;
  data.now += delta;
  for (const row of data.rows) for (const field of ['created_at', 'started_at', 'ended_at', 'last_activity_at'] as const) {
    if (row[field]! != null) row[field] += delta;
  }
  for (const q of Object.values(data.quota ?? {})) {
    q.at += delta;
    for (const w of q.windows) if (w.resets_at != null) w.resets_at += delta;
  }
  const details = new Map<string, Session>();
  for (const row of data.rows) {
    const template = structuredClone(sessionFixture) as Session;
    const shift = start(row) - start(template);
    const session = { ...template, ...row, host_session_id: row.host === 'Claude' ? template.host_session_id : null,
      answer: live(row) ? '' : template.answer,
      activity: row.state === 'launching' ? [] : template.activity.map(item => ({ ...item, at: item.at + shift })),
      turns: row.state === 'launching' ? [] : template.turns.map(turn => ({ ...turn, at: turn.at + shift })),
    };
    if (live(row) && row.state !== 'launching') session.activity.push({
      n: 10, id: 'current', k: 'command', s: 'running', t: 'pnpm exec vitest run', at: row.last_activity_at ?? start(row),
    });
    session.next = session.activity.length;
    details.set(row.session_id, session);
  }
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
    status, headers: { 'Content-Type': 'application/json' },
  });
  window.fetch = async (input, init) => {
    const url = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url, location.origin);
    if (init?.signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    if (url.pathname === '/api/ping') return json({ root: data.root, version: 'fixture' });
    if (url.pathname === '/api/overview') {
      if (params.has('disconnected') && snapshots++ > 0) throw new Error('Fixture disconnected');
      const visible = data.rows.filter(live).concat(data.rows.filter(row => !live(row) && data.now - row.created_at <= 604800)
        .slice(0, 10));
      const rows = data.rows.filter(row => visible.includes(row));
      return json({ ...data, rows, history_omitted: data.rows.length - rows.length, now: Date.now() / 1000 });
    }
    if (url.pathname === '/api/history') {
      const rows = data.rows.filter(row => !live(row)), offset = Number(url.searchParams.get('offset') ?? 0);
      return json({ rows: rows.slice(offset, offset + 50), issues: data.issues, next: Math.min(rows.length, offset + 50),
        remaining: Math.max(0, rows.length - offset - 50) });
    }
    if (url.pathname === '/api/spend') {
      const days = Math.max(1, Math.min(30, Number(url.searchParams.get('days') ?? 30)));
      const dates = calendarDays(Date.now() / 1000, days);
      const rows = spendFixture.rows.map(row => ({ ...row,
        day: calendarDays(Date.now() / 1000, 2)[row.day === '2026-12-12' ? 1 : 0]!,
      })).filter(row => dates.includes(row.day));
      const totals: SpendData["totals"] = {
        in: null, cached: null, out: null, sessions: 0, unknown_sessions: 0, top_session_tokens: [],
      };
      for (const row of rows) {
        totals.sessions += row.sessions;
        totals.unknown_sessions += row.unknown_sessions;
        for (const key of ['in', 'cached', 'out'] as const) totals[key] = add(totals[key]!, row[key]!);
      }
      // These illustrative sessions belong to the fixture's two most recent calendar days.
      totals.top_session_tokens = dates.length > 1 ? [700, 500, 500] : [700, 500];
      totals.usage_incomplete = rows.some(row => row.usage_incomplete === true) ? true : null;
      return json({ now: Date.now() / 1000, days, speed: spendFixture.speed, calendar_days: dates,
        period_start: new Date(`${dates[0]!}T00:00:00`).getTime() / 1000, rows, totals });
    }
    if (url.pathname === '/api/session') {
      const session = details.get(url.searchParams.get('id') ?? '');
      return session ? json({
        ...session, activity: session.activity.filter(item => item.n >= Number(url.searchParams.get('after') ?? 0)),
      }) : json({ error: 'unknown session' }, 404);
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
