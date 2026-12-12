import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { Spend } from './Spend';
import { api } from './api';
import { calendarDays, groupSpend, percent, volume } from './spendModel';
import fixture from '../fixtures/spend.json';
import overview from '../fixtures/overview.json';
import type { Overview, SpendData } from './types';
afterEach(() => vi.restoreAllMocks());
it('groups reported usage and session memberships by model, role and owner', () => {
  const rows = [...fixture.rows, { ...fixture.rows[0], day: '2026-12-11' }];
  const models = groupSpend(rows, 'model');
  expect(models[0]).toMatchObject({ label: 'codex / sol', in: 2000, cached: 1200, out: 400, sessions: 4 });
  expect(volume(models[0])).toBe(2400);
  expect(groupSpend(rows, 'role')[0].label).toBe('build');
  expect(groupSpend(rows, 'owner_label')[0].label).toBe('Console work');
  expect(groupSpend([], 'model')).toEqual([]);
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
  expect(await screen.findByRole('rowheader', { name: 'codex / sol' })).toBeInTheDocument();
  expect(screen.getByText('1,000 (60.0% cached)')).toBeInTheDocument();
  expect(screen.getAllByText('unknown').length).toBeGreaterThan(0);
  expect(screen.getByText(/4 sessions · unknown tokens/)).toBeInTheDocument();
  expect(screen.getByText('observed limit use, not cost')).toBeInTheDocument();
  expect(screen.getAllByRole('progressbar')[0]).toHaveAttribute('value', '38');
  expect(screen.getByText('62% remaining')).toBeInTheDocument();
  expect(screen.getAllByText('observed 1m 0s ago')).toHaveLength(2);
  expect(screen.getByText('resets in 2h 0m')).toBeInTheDocument();
  expect(screen.getAllByRole('img')).toHaveLength(7);
  fireEvent.change(screen.getByLabelText('Group by'), { target: { value: 'role' } });
  expect(screen.getByRole('rowheader', { name: 'build' })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Group by'), { target: { value: 'owner_label' } });
  expect(screen.getByRole('rowheader', { name: 'Console work' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '30 days' }));
  await waitFor(() => expect(spend).toHaveBeenLastCalledWith(30, expect.any(AbortSignal)));
  expect(screen.getAllByRole('img')).toHaveLength(30);
});
it('renders empty usage and unavailable quota honestly', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, rows: [], totals: { in: 0, cached: 0, out: 0, sessions: 0 } });
  render(<Spend overview={{ ...overview, quota: null } as Overview}/>);
  expect(await screen.findByText('No sessions in this period.')).toBeInTheDocument();
  expect(screen.getByText('Limit data unavailable')).toBeInTheDocument();
});

it('propagates missing fields through regrouping and preserves measured zero', () => {
  const rows = [fixture.rows[0], { ...fixture.rows[0], in: null, cached: 0, out: 0 }];
  expect(groupSpend(rows, 'model')[0]).toMatchObject({ in: null, cached: 600, out: 200 });
  expect(volume(groupSpend(rows, 'model')[0])).toBeNull();
  expect(percent(null, 100)).toBeNull();
  expect(percent(0, 100)).toBe(0);
});

it('labels reported counts from incomplete attempts as lower bounds', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture,
    rows: [{ ...fixture.rows[0], usage_incomplete: true }],
    totals: { ...fixture.rows[0], usage_incomplete: true },
  });
  render(<Spend overview={overview as Overview}/>);
  expect(await screen.findByText('200 · incomplete (lower bound)')).toBeInTheDocument();
  expect(screen.getByText(/1,200 reported tokens · incomplete/)).toBeInTheDocument();
});

it('uses server day keys even when now falls on another browser calendar day', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, now: Date.UTC(2026, 2, 9, 2) / 1000,
    calendar_days: ['2026-03-07', '2026-03-08'], rows: [] });
  render(<Spend overview={overview as Overview}/>);
  await waitFor(() => expect(screen.getAllByRole('img')).toHaveLength(2));
  expect(screen.getAllByRole('img').map(el => el.getAttribute('aria-label')))
    .toEqual(['2026-03-07: 0 tokens', '2026-03-08: 0 tokens']);
});
it('keeps category colors stable across volume changes and grouping', async () => {
  const { categoryColor } = await import('./spendModel');
  const original = categoryColor('codex / sol');
  const reversed = groupSpend([...fixture.rows].reverse(), 'model');
  expect(categoryColor(reversed.find(group => group.label === 'codex / sol')!.label)).toBe(original);
  expect(categoryColor('Console work')).toBe(categoryColor(groupSpend(fixture.rows, 'owner_label')[0].label));
});
it('sorts comparable tokens, sessions and measured model speed, keeping unknown speed last', async () => {
  const rows = [
    { ...fixture.rows[0], model: 'small', sessions: 5, in: 10, out: 2, usage_incomplete: false },
    { ...fixture.rows[0], model: 'large', sessions: 1, in: 100, out: 20, usage_incomplete: false },
    { ...fixture.rows[0], model: 'missing', sessions: 2, in: null, out: null, usage_incomplete: true },
  ];
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, rows });
  render(<Spend overview={{ ...overview, speed: [
    { harness: 'codex', model: 'small', tokens_per_s: 80, turns: 5, window_days: 7 },
    { harness: 'codex', model: 'large', tokens_per_s: 20, turns: 5, window_days: 7 },
  ] } as Overview}/>);
  await screen.findByRole('rowheader', { name: 'codex / large' });
  const order = () => screen.getAllByRole('rowheader').map(el => el.textContent);
  expect(order()).toEqual(['codex / large', 'codex / small', 'codex / missing']);
  fireEvent.click(screen.getByRole('button', { name: 'Sessions' }));
  expect(order()[0]).toBe('codex / small');
  fireEvent.click(screen.getByRole('button', { name: 'Speed (out tokens/s)' }));
  expect(order()).toEqual(['codex / small', 'codex / large', 'codex / missing']);
  fireEvent.click(screen.getByRole('button', { name: /Speed.*↓/ }));
  expect(order()).toEqual(['codex / large', 'codex / small', 'codex / missing']);
});
it('reports concentration only when complete period sessions reconcile with spend totals', async () => {
  const { concentration } = await import('./spendModel');
  const data = { ...fixture, period_start: 0, totals: { in: 100, out: 0, cached: 0, sessions: 4, usage_incomplete: false } };
  const all = { ...overview, history_truncated: false, rows: [40, 30, 20, 10].map(incoming => ({
    ...overview.rows[0], created_at: 1, usage_incomplete: false, tokens: { in: incoming, out: 0, cached: 0 },
  })) } as Overview;
  expect(concentration(data, all)).toBe(90);
  expect(concentration(data, { ...all, history_truncated: true })).toBeNull();
  expect(concentration({ ...data, totals: { ...data.totals, usage_incomplete: true } }, all)).toBeNull();
});

it('scales measured segments within the chart when the same day also has unknown usage', async () => {
  const day = fixture.calendar_days.at(-1)!;
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, rows: [
    { ...fixture.rows[0], day, in: 1000, out: 200 },
    { ...fixture.rows[0], day, model: 'unknown', in: null, out: null },
  ] });
  const { container } = render(<Spend overview={overview as Overview}/>);
  await screen.findByRole('rowheader', { name: 'codex / sol' });
  const segments = [...container.querySelectorAll<HTMLElement>('.spend-segment')];
  expect(segments).toHaveLength(1);
  expect(segments[0].style.width).toBe('100%');
});
