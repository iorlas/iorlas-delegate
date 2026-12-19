import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { Spend } from './Spend';
import { api } from './api';
import { aggregateVolume, calendarDays, groupSpend, laneSpend, percent, volume } from './spendModel';
import { exactTime } from './humanize';
import rawFixture from '../fixtures/spend.json';
const fixture = { ...rawFixture, days: 7 };
import overview from '../fixtures/overview.json';
import type { LaneSpend, Overview, SpendData } from './types';
afterEach(() => vi.restoreAllMocks());
const lane: LaneSpend = { name: 'project-api', kind: 'api_key', spent_usd: 2.5, budget_usd: 10, reserve_usd: 2,
  sessions: 3, unknown_costs: 1, exhausted_until: fixture.now + 3600,
  transitions: [{ route: 'project', reason: 'spent_usd', count: 2 }] };
it('models measured zero, unreported subscription spend and capped budget bars', () => {
  expect(laneSpend(lane)).toMatchObject({ used: 25, spent: '$2.50', ceiling: ' / $10.00' });
  expect(laneSpend({ ...lane, spent_usd: 0 }).used).toBe(0);
  expect(laneSpend({ ...lane, spent_usd: 20 }).used).toBe(100);
  expect(laneSpend({ ...lane, spent_usd: null, budget_usd: null }))
    .toMatchObject({ used: null, spent: 'Spend unreported', ceiling: '' });
});
it('renders lane accounting, accessible budget bars, cost blocks, resets and transitions', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, lanes: [lane] });
  render(<Spend overview={overview as Overview}/>);
  expect(await screen.findByText('project-api')).toBeInTheDocument();
  const block = screen.getByRole('region', { name: 'Lanes' });
  expect(block).toHaveTextContent('api_key');
  expect(block).toHaveTextContent('$2.50 / $10.00 · 3 sessions');
  expect(block).toHaveTextContent('Reserve: $2.00');
  expect(block).toHaveTextContent('1 unknown cost · Lane blocked; reconcile costs.');
  expect(block).toHaveTextContent(`Exhausted until ${exactTime(lane.exhausted_until!)}`);
  expect(block).toHaveTextContent('project · spent_usd × 2');
  expect(screen.getByRole('progressbar', { name: 'project-api budget used' })).toHaveValue(25);
});
it.each([null, 'Invalid lanes.json configuration.'])('renders empty lanes or a plain config line: %s', async error => {
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, lanes: [], lanes_error: error });
  render(<Spend overview={overview as Overview}/>);
  expect(await screen.findByText(error ?? 'No lanes in this period.')).toBeInTheDocument();
  expect(screen.queryByText(error ? 'No lanes in this period.' : 'Invalid lanes.json configuration.')).not.toBeInTheDocument();
});
it('renders subscription lanes without a dollar bar or a cost block', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, lanes: [{ ...lane, kind: 'subscription',
    spent_usd: null, budget_usd: null, reserve_usd: 0, unknown_costs: 0, exhausted_until: null, transitions: [] }] });
  render(<Spend overview={overview as Overview}/>);
  expect(await screen.findByText('subscription')).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'Lanes' })).toHaveTextContent('Spend unreported');
  expect(screen.queryByRole('progressbar', { name: 'project-api budget used' })).not.toBeInTheDocument();
  expect(screen.queryByText(/Lane blocked/)).not.toBeInTheDocument();
  expect(screen.queryByText(/Exhausted until/)).not.toBeInTheDocument();
});
it('groups provider tokens across models for quota shares without turning unknown into zero', () => {
  const groups = groupSpend(fixture.rows, 'harness');
  expect(groups.map(g => [g.label, volume(g)])).toEqual([['codex', 1700], ['claude', null]]);
});
it('groups reported usage and session memberships by model, role and owner', () => {
  const rows = [...fixture.rows, { ...fixture.rows[0]!, day: '2026-12-11' }];
  const models = groupSpend(rows, 'model');
  expect(models[0]!).toMatchObject({ label: 'codex / sol', in: 2000, cached: 1200, out: 400, sessions: 4 });
  expect(volume(models[0]!)).toBe(2400);
  expect(groupSpend(rows, 'role')[0]!.label).toBe('build');
  expect(groupSpend(rows, 'owner_label')[0]!.label).toBe('Console work · 5807c46f-1');
  expect(groupSpend([], 'model')).toEqual([]);
  expect(models[0]!.reasoning).toBe(100);
  expect(groupSpend(rows.map(({ reasoning: _, ...row }) => row), 'model')[0]).toMatchObject({ reasoning: null });
});
it('bounds percentages and enumerates local calendar days across month boundaries', () => {
  expect(percent(0, 0)).toBe(0); expect(percent(1, 4)).toBe(25);
  expect(percent(4, 1)).toBe(100); expect(percent(-1, 1)).toBe(0);
  expect(calendarDays(new Date(2026, 2, 1, 12).getTime() / 1000, 2)).toEqual(['2026-02-28', '2026-03-01']);
});
it('renders a labeled daily chart, cached percentages, quota and grouping controls', async () => {
  const spend = vi.spyOn(api, 'spend').mockImplementation(async days => ({
    ...fixture, days, calendar_days: calendarDays(fixture.now, days ?? 30) } as SpendData));
  render(<Spend overview={overview as Overview}/>);
  expect(await screen.findByRole('rowheader', { name: 'GPT-6.1 Sol · Codex' })).toBeInTheDocument();
  expect(screen.getByText((_, el) =>
    el?.tagName === 'TD' && el.textContent === '400 fresh + 600 cached in / 150 out + 50 reasoning')).toBeInTheDocument();
  expect(screen.getAllByText('unknown').length).toBeGreaterThan(0);
  expect(screen.getByText('≥ 1,700 tokens')).toBeInTheDocument();
  expect(screen.getByText('4 sessions · 1 session with unknown usage')).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'Quota' })).toBeInTheDocument();
  expect(screen.getAllByRole('progressbar')[0]!).toHaveAttribute('value', '38');
  expect(screen.getByText(/62% remaining/)).toBeInTheDocument();
  expect(screen.getAllByText(/observed 1 min ago/)[0]).toBeInTheDocument();
  expect(screen.getByText(/resets in 2h/)).toBeInTheDocument();
  expect(screen.getAllByRole('img')).toHaveLength(7);
  fireEvent.change(screen.getByLabelText('Group by'), { target: { value: 'role' } });
  expect(screen.getByRole('rowheader', { name: 'Build' })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Group by'), { target: { value: 'owner_label' } });
  expect(screen.getByRole('rowheader', { name: 'Console work · 5807c46f-1' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '30 days' }));
  await waitFor(() => expect(spend).toHaveBeenLastCalledWith(30, expect.any(AbortSignal)));
  expect(screen.getAllByRole('img')).toHaveLength(2);
  expect(screen.getByText(/no usage/)).toHaveAttribute('title', expect.stringContaining('2026-'));
});
it('renders empty usage and unavailable quota honestly', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, rows: [], totals: {
    in: 0, cached: 0, out: 0, sessions: 0, unknown_sessions: 0, top_session_tokens: [], usage_incomplete: false,
  } });
  render(<Spend overview={{ ...overview, quota: null } as Overview}/>);
  expect(await screen.findByText('No sessions in this period.')).toBeInTheDocument();
  expect(screen.getByText('Limit data is unavailable.')).toBeInTheDocument();
});

it('preserves known fields through regrouping and keeps entirely unknown distinct from measured zero', () => {
  const rows = [fixture.rows[0]!, { ...fixture.rows[0]!, in: null, cached: 0, out: 0 }];
  expect(groupSpend(rows, 'model')[0]!).toMatchObject({ in: 1000, cached: 600, out: 200 });
  expect(volume(groupSpend(rows, 'model')[0]!)).toBe(1200);
  const unknown = { ...fixture.rows[0]!, in: null, out: null, cached: null };
  expect(volume(groupSpend([unknown], 'model')[0]!)).toBeNull();
  expect(volume({ in: null, out: 20, cached: null })).toBe(20);
  expect(aggregateVolume([unknown, fixture.rows[0]!])).toBe(1200);
  expect(aggregateVolume([unknown])).toBeNull();
  expect(aggregateVolume([])).toBe(0);
  expect(percent(null, 100)).toBeNull();
  expect(percent(0, 100)).toBe(0);
});

it('labels reported counts from incomplete attempts as lower bounds', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture,
    rows: [{ ...fixture.rows[0]!, usage_incomplete: true }],
    totals: { ...fixture.totals, ...fixture.rows[0]!, usage_incomplete: true },
  });
  render(<Spend overview={overview as Overview}/>);
  expect(await screen.findByText((_, el) =>
    el?.tagName === 'TD' && el.textContent === '≥ 1.2k')).toBeInTheDocument();
  expect(screen.getByText('≥ 1,200 tokens')).toBeInTheDocument();
});

it('uses server day keys even when now falls on another browser calendar day', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, now: Date.UTC(2026, 2, 9, 2) / 1000,
    calendar_days: ['2026-03-07', '2026-03-08'], rows: [] });
  render(<Spend overview={overview as Overview}/>);
  await waitFor(() => expect(screen.getAllByRole('img')).toHaveLength(2));
  expect(screen.getAllByRole('img').map(el => el.getAttribute('aria-label')))
    .toEqual(['2026-03-07: 0 tokens', '2026-03-08: 0 tokens']);
});
it('sorts comparable tokens, sessions and measured model speed, keeping unknown speed last', async () => {
  const rows = [
    { ...fixture.rows[0]!, model: 'small', sessions: 5, in: 10, out: 2, usage_incomplete: false },
    { ...fixture.rows[0]!, model: 'large', sessions: 1, in: 100, out: 20, usage_incomplete: false },
    { ...fixture.rows[0]!, model: 'missing', sessions: 2, in: null, out: null, usage_incomplete: true },
  ];
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, rows, speed: [
    { harness: 'codex', model: 'small', tokens_per_s: 80, turns: 5, window_days: 7 },
    { harness: 'codex', model: 'large', tokens_per_s: 20, turns: 5, window_days: 7 },
  ] });
  render(<Spend overview={overview as Overview}/>);
  await screen.findByRole('rowheader', { name: 'large · Codex' });
  const order = () => screen.getAllByRole('rowheader').map(el => el.getAttribute('aria-label'));
  expect(order()).toEqual(['large · Codex', 'small · Codex', 'missing · Codex']);
  fireEvent.click(screen.getByRole('button', { name: 'Sessions' }));
  expect(order()[0]!).toBe('small · Codex');
  fireEvent.click(screen.getByRole('button', { name: 'Speed (out tokens/s)' }));
  expect(order()).toEqual(['small · Codex', 'large · Codex', 'missing · Codex']);
  fireEvent.click(screen.getByRole('button', { name: 'Speed (out tokens/s)' }));
  expect(order()).toEqual(['large · Codex', 'small · Codex', 'missing · Codex']);
});
it('uses server top-session known sums even with missing usage and truncated overview history', async () => {
  const { concentration } = await import('./spendModel');
  const data = { ...fixture, totals: { ...fixture.totals,
    in: 100, out: 0, cached: 0, top_session_tokens: [40, 30, 20], usage_incomplete: true,
  } };
  expect(concentration(data)).toBe(90);
  expect(concentration({ ...data, totals: { ...data.totals, in: null, out: null } })).toBeNull();
  expect(concentration({ ...data, totals: { ...data.totals, in: 0, top_session_tokens: [] } })).toBe(0);
});

it('scales measured segments within the chart when the same day also has unknown usage', async () => {
  const day = fixture.calendar_days.at(-1)!;
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, rows: [
    { ...fixture.rows[0]!, day, in: 1000, out: 200 },
    { ...fixture.rows[0]!, day, model: 'unknown', in: null, out: null },
  ] });
  render(<Spend overview={overview as Overview}/>);
  await screen.findByRole('rowheader', { name: 'GPT-6.1 Sol · Codex' });
  const segments = screen.getAllByRole('img').flatMap(track => [...track.children] as HTMLElement[]);
  expect(segments).toHaveLength(1);
  expect(segments[0]!.style.width).toBe('max(3px, 100%)');
});

it('keeps tiny positive days visible and measured zero days empty', async () => {
  const dates = ['2026-12-10', '2026-12-11', '2026-12-12'];
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, calendar_days: dates,
    rows: [360000000, 33451, 0].map((size, index) => ({ ...fixture.rows[0]!, day: dates[index]!,
      model: String(index), in: size, out: 0, cached: 0, usage_incomplete: false })),
    totals: { ...fixture.totals, in: 360033451, out: 0 },
  });
  render(<Spend overview={overview as Overview}/>);
  const large = await screen.findByRole('img', { name: /2026-12-10:/ });
  const tiny = screen.getByRole('img', { name: /2026-12-11:/ });
  expect((large.firstElementChild as HTMLElement).style.width).toBe('max(3px, 100%)');
  const segment = tiny.firstElementChild as HTMLElement;
  expect(segment.style.width).toMatch(/^max\(3px, 0\.0092\d*%\)$/);
  expect(segment).toHaveClass('bg-primary');
  expect(segment).not.toHaveClass('token-partial');
  expect((segment.firstElementChild as HTMLElement).style.width).toBe('0%');
  expect(screen.getByRole('img', { name: /2026-12-12:/ }).children).toHaveLength(0);
  expect(screen.getByText('Share: <1%')).toHaveAttribute('title', `${33451 / 360033451 * 100}%`);
});

it('shows the known total, known shares and partial day bars alongside entirely unknown groups', async () => {
  const day = fixture.calendar_days.at(-1)!;
  const rows = [
    { ...fixture.rows[0]!, day, in: 1000, cached: 600, out: 200, usage_incomplete: false },
    { ...fixture.rows[0]!, day, model: 'partial', in: null, cached: null, out: 300, usage_incomplete: true },
    { ...fixture.rows[0]!, day, model: 'missing', in: null, cached: null, out: null, usage_incomplete: true },
  ];
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, rows, totals: { ...fixture.totals,
    in: 1000, out: 500, cached: 600, unknown_sessions: 2, top_session_tokens: [600, 600, 300],
  } });
  render(<Spend overview={{ ...overview, rows: [], history_truncated: true } as Overview}/>);
  await screen.findByRole('rowheader', { name: 'partial · Codex' });
  expect(screen.getByText('≥ 1,500 tokens')).toBeInTheDocument();
  expect(screen.getByText('4 sessions · 2 sessions with unknown usage')).toBeInTheDocument();
  expect(screen.getByText(/Top 3 sessions = 100% of known usage/)).toBeInTheDocument();
  expect(screen.getByText('80%')).toBeInTheDocument();
  expect(screen.getByText('20%')).toBeInTheDocument();
  const track = screen.getAllByRole('img').find(el => el.getAttribute('aria-label')?.startsWith(day))!;
  expect(track.children).toHaveLength(1);
  expect(track).toHaveAccessibleName(/partial.*≥ 300 tokens.*missing.*unknown tokens/);
  expect(screen.getByRole('rowheader', { name: 'missing · Codex' }).closest('tr')).toHaveTextContent('unknown');
});
it('combines confirmed zero days across months without concealing unknown recorded usage', async () => {
  const dates = ['2026-11-30', '2026-12-01', '2026-12-02', '2026-12-03'];
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, days: 30, calendar_days: dates, rows: [
    { ...fixture.rows[0]!, day: dates[0]!, in: 0, out: 0, cached: 0, usage_incomplete: false },
    { ...fixture.rows[0]!, day: dates[2]!, in: null, out: null, cached: null },
  ] } as SpendData);
  render(<Spend overview={overview as Overview}/>);
  await screen.findByText('Tokens by day');
  fireEvent.click(screen.getByRole('button', { name: '30 days' }));
  const range = await screen.findByText(/Nov 30–Dec 1: no usage/);
  expect(range).toHaveAttribute('title', '2026-11-30, 2026-12-01');
  expect(screen.getByRole('img', { name: /2026-12-02:.*unknown tokens/ })).toBeInTheDocument();
});
it('expands phone row evidence and sorts through a native select', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue(fixture);
  render(<Spend overview={overview as Overview}/>);
  const row = await screen.findByRole('rowheader', { name: 'GPT-6.1 Sol · Codex' });
  const detail = row.querySelector('details')!;
  expect(detail.open).toBe(false);
  fireEvent.click(detail.querySelector('summary')!);
  expect(detail.open).toBe(true);
  expect(detail).toHaveTextContent('400 fresh + 600 cached in / 150 out + 50 reasoning');
  expect(screen.getByText('Share: 71%')).toHaveAttribute('title', `${1200 / 1700 * 100}%`);
  expect(detail).not.toHaveTextContent(`${1200 / 1700 * 100}%`);
  expect(screen.getByText('Share: unknown')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Sort usage'), { target: { value: 'Sessions:true' } });
  expect(screen.getByRole('columnheader', { name: 'Sessions ↑' })).toHaveAttribute('aria-sort', 'ascending');
  fireEvent.change(screen.getByLabelText('Sort usage'), { target: { value: 'Speed:true' } });
  fireEvent.change(screen.getByLabelText('Group by'), { target: { value: 'role' } });
  expect(screen.getByLabelText('Sort usage')).toHaveValue('Tokens:true');
});
it('retains valid prior-period evidence on Spend failure while quota updates independently', async () => {
  const poll = vi.spyOn(api, 'spend').mockResolvedValueOnce(fixture).mockRejectedValue(new Error('offline'));
  const view = render(<Spend overview={overview as Overview}/>);
  await screen.findByText('≥ 1,700 tokens');
  fireEvent.click(screen.getByRole('button', { name: '30 days' }));
  expect(await screen.findByText(/Spend disconnected.*Showing last known 7-day data; retrying/)).toBeInTheDocument();
  expect(screen.getByText('≥ 1,700 tokens')).toBeInTheDocument();
  view.rerender(<Spend overview={{ ...overview, quota: null } as Overview}/>);
  expect(screen.getByText('Limit data is unavailable.')).toBeInTheDocument();
  poll.mockResolvedValue({ ...fixture, days: 30 });
  fireEvent(document, new Event('visibilitychange'));
  await waitFor(() => expect(screen.queryByText(/Spend disconnected/)).not.toBeInTheDocument());
});
it('distinguishes measured zero from unknown usage and suppresses empty comparison tables', async () => {
  const poll = vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, rows: [], totals: {
    ...fixture.totals, in: 0, out: 0, cached: 0, sessions: 0, unknown_sessions: 0, usage_incomplete: false,
  } });
  render(<Spend overview={overview as Overview}/>);
  expect(await screen.findByText('No measured usage.')).toBeInTheDocument();
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  poll.mockResolvedValue({ ...fixture, rows: [{ ...fixture.rows[2]! }], totals: {
    ...fixture.totals, in: null, out: null, cached: null,
  } });
  fireEvent.click(screen.getByRole('button', { name: '30 days' }));
  expect(await screen.findByText('Token usage is unknown.')).toBeInTheDocument();
  expect(screen.getByRole('img', { name: /2026-12-12:.*unknown tokens/ })).toBeInTheDocument();
});

it('keeps identically named launchers separate and merges changed names by full scope', () => {
  const first = { ...fixture.rows[0]!, owner_label: 'Same' };
  const second = { ...first, parent_id: first.parent_id + 'other' };
  const renamed = { ...first, owner_label: 'Renamed' };
  const groups = groupSpend([first, second, renamed], 'owner_label');
  expect(groups).toHaveLength(2);
  expect(groups.map(g => g.sessions)).toEqual([first.sessions * 2, first.sessions]);
  expect(groups[0]!.label).not.toBe(groups[1]!.label);
});

it('ages quota warnings out even while the overview snapshot stops updating', async () => {
  vi.useFakeTimers();
  vi.spyOn(api, 'spend').mockResolvedValue(fixture);
  const view = render(<Spend overview={{ ...overview, quota: { codex: {
    at: overview.now, reached: null, windows: [{ name: 'primary', used: 60, window_minutes: 300, resets_at: overview.now + 10800 }],
  } } } as Overview}/>);
  try {
    expect(screen.getByRole('region', { name: 'Quota' })).toHaveTextContent('runs out in 1h 20m');
    await act(() => vi.advanceTimersByTimeAsync(300000));
    const quota = screen.getByRole('region', { name: 'Quota' });
    expect(quota).toHaveTextContent('stale');
    expect(quota).not.toHaveTextContent('runs out in');
    expect(quota.querySelector('.text-warning')).toBeNull();
  } finally { view.unmount(); vi.useRealTimers(); }
});
