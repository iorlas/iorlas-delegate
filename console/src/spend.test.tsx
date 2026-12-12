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
  const spend = vi.spyOn(api, 'spend').mockImplementation(async days => ({ ...fixture, days } as SpendData));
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
