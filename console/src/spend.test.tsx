import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import overview from '../fixtures/overview.json';
import fixture from '../fixtures/spend.json';
import { api } from './api';
import { Spend } from './Spend';
import { aggregateVolume, calendarDays, groupSpend, percent, volume } from './spendModel';
import type { Overview, SpendData } from './types';
import { defined } from './value';

afterEach(() => vi.restoreAllMocks());
it('groups reported usage and session memberships by model, role and owner', () => {
  const rows = [...fixture.rows, { ...defined(fixture.rows[0]), day: '2026-12-11' }];
  const models = groupSpend(rows, 'model');
  expect(defined(models[0])).toMatchObject({ label: 'codex / sol', in: 2000, cached: 1200, out: 400, sessions: 4 });
  expect(volume(defined(models[0]))).toBe(2400);
  expect(defined(groupSpend(rows, 'role')[0]).label).toBe('build');
  expect(defined(groupSpend(rows, 'owner_label')[0]).label).toBe('Console work');
  expect(groupSpend([], 'model')).toEqual([]);
});
it('bounds percentages and enumerates local calendar days across month boundaries', () => {
  expect(percent(0, 0)).toBe(0);
  expect(percent(1, 4)).toBe(25);
  expect(percent(4, 1)).toBe(100);
  expect(percent(-1, 1)).toBe(0);
  expect(calendarDays(new Date(2026, 2, 1, 12).getTime() / 1000, 2)).toEqual(['2026-02-28', '2026-03-01']);
});
it('renders a labeled daily chart, cached percentages, quota and grouping controls', async () => {
  const spend = vi.spyOn(api, 'spend').mockImplementation(
    async (days) =>
      ({
        ...fixture,
        days,
        calendar_days: calendarDays(fixture.now, days ?? 30),
      }) as SpendData,
  );
  render(<Spend overview={overview as Overview} />);
  expect(await screen.findByRole('rowheader', { name: 'GPT-6.1 Sol · Codex' })).toBeInTheDocument();
  expect(screen.getByText((_, el) => el?.tagName === 'TD' && el.textContent === '1k (60% cached)')).toBeInTheDocument();
  expect(screen.getAllByText('unknown').length).toBeGreaterThan(0);
  expect(screen.getByText(/4 sessions · ≥ 1,700 tokens · 1 session with unknown usage/)).toBeInTheDocument();
  expect(screen.getByText('observed limit use, not cost')).toBeInTheDocument();
  expect(screen.getAllByRole('progressbar')[0]).toHaveAttribute('value', '38');
  expect(screen.getByText('62% remaining')).toBeInTheDocument();
  expect(
    screen.getAllByText((_, el) => el?.tagName === 'SMALL' && el.textContent === 'observed 1 min ago'),
  ).toHaveLength(2);
  expect(screen.getByText('resets in 2h')).toBeInTheDocument();
  expect(screen.getAllByRole('img')).toHaveLength(7);
  fireEvent.change(screen.getByLabelText('Group by'), { target: { value: 'role' } });
  expect(screen.getByRole('rowheader', { name: 'Build' })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Group by'), { target: { value: 'owner_label' } });
  expect(screen.getByRole('rowheader', { name: 'Console work' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: '30 days' }));
  await waitFor(() => expect(spend).toHaveBeenLastCalledWith(30, expect.any(AbortSignal)));
  expect(screen.getAllByRole('img')).toHaveLength(30);
});
it('renders empty usage and unavailable quota honestly', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({
    ...fixture,
    rows: [],
    totals: {
      in: 0,
      cached: 0,
      out: 0,
      sessions: 0,
      unknown_sessions: 0,
      top_session_tokens: [],
      usage_incomplete: false,
    },
  });
  render(<Spend overview={{ ...overview, quota: null } as Overview} />);
  expect(await screen.findByText('No sessions in this period.')).toBeInTheDocument();
  expect(screen.getByText('Limit data is unavailable.')).toBeInTheDocument();
});

it('preserves known fields through regrouping and keeps entirely unknown distinct from measured zero', () => {
  const rows = [defined(fixture.rows[0]), { ...defined(fixture.rows[0]), in: null, cached: 0, out: 0 }];
  expect(defined(groupSpend(rows, 'model')[0])).toMatchObject({ in: 1000, cached: 600, out: 200 });
  expect(volume(defined(groupSpend(rows, 'model')[0]))).toBe(1200);
  const unknown = { ...defined(fixture.rows[0]), in: null, out: null, cached: null };
  expect(volume(defined(groupSpend([unknown], 'model')[0]))).toBeNull();
  expect(volume({ in: null, out: 20, cached: null })).toBe(20);
  expect(aggregateVolume([unknown, defined(fixture.rows[0])])).toBe(1200);
  expect(aggregateVolume([unknown])).toBeNull();
  expect(aggregateVolume([])).toBe(0);
  expect(percent(null, 100)).toBeNull();
  expect(percent(0, 100)).toBe(0);
});

it('labels reported counts from incomplete attempts as lower bounds', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({
    ...fixture,
    rows: [{ ...defined(fixture.rows[0]), usage_incomplete: true }],
    totals: { ...fixture.totals, ...defined(fixture.rows[0]), usage_incomplete: true },
  });
  render(<Spend overview={overview as Overview} />);
  expect(
    await screen.findByText((_, el) => el?.tagName === 'TD' && el.textContent === '200 · incomplete (lower bound)'),
  ).toBeInTheDocument();
  expect(screen.getByText(/≥ 1,200 tokens.*lower bound/)).toBeInTheDocument();
});

it('uses server day keys even when now falls on another browser calendar day', async () => {
  vi.spyOn(api, 'spend').mockResolvedValue({
    ...fixture,
    now: Date.UTC(2026, 2, 9, 2) / 1000,
    calendar_days: ['2026-03-07', '2026-03-08'],
    rows: [],
  });
  render(<Spend overview={overview as Overview} />);
  await waitFor(() => expect(screen.getAllByRole('img')).toHaveLength(2));
  expect(screen.getAllByRole('img').map((el) => el.getAttribute('aria-label'))).toEqual([
    '2026-03-07: 0 tokens',
    '2026-03-08: 0 tokens',
  ]);
});
it('keeps category colors stable across volume changes and grouping', async () => {
  const { categoryColor } = await import('./spendModel');
  const original = categoryColor('codex / sol');
  const reversed = groupSpend([...fixture.rows].reverse(), 'model');
  expect(categoryColor(defined(reversed.find((group) => group.label === 'codex / sol')).label)).toBe(original);
  expect(categoryColor('Console work')).toBe(categoryColor(defined(groupSpend(fixture.rows, 'owner_label')[0]).label));
});
it('sorts comparable tokens, sessions and measured model speed, keeping unknown speed last', async () => {
  const rows = [
    { ...defined(fixture.rows[0]), model: 'small', sessions: 5, in: 10, out: 2, usage_incomplete: false },
    { ...defined(fixture.rows[0]), model: 'large', sessions: 1, in: 100, out: 20, usage_incomplete: false },
    { ...defined(fixture.rows[0]), model: 'missing', sessions: 2, in: null, out: null, usage_incomplete: true },
  ];
  vi.spyOn(api, 'spend').mockResolvedValue({ ...fixture, rows });
  render(
    <Spend
      overview={
        {
          ...overview,
          speed: [
            { harness: 'codex', model: 'small', tokens_per_s: 80, turns: 5, window_days: 7 },
            { harness: 'codex', model: 'large', tokens_per_s: 20, turns: 5, window_days: 7 },
          ],
        } as Overview
      }
    />,
  );
  await screen.findByRole('rowheader', { name: 'large · Codex' });
  const order = () => screen.getAllByRole('rowheader').map((el) => el.textContent);
  expect(order()).toEqual(['large · Codex', 'small · Codex', 'missing · Codex']);
  fireEvent.click(screen.getByRole('button', { name: 'Sessions' }));
  expect(order()[0]).toBe('small · Codex');
  fireEvent.click(screen.getByRole('button', { name: 'Speed (out tokens/s)' }));
  expect(order()).toEqual(['small · Codex', 'large · Codex', 'missing · Codex']);
  fireEvent.click(screen.getByRole('button', { name: 'Speed (out tokens/s)' }));
  expect(order()).toEqual(['large · Codex', 'small · Codex', 'missing · Codex']);
});
it('uses server top-session known sums even with missing usage and truncated overview history', async () => {
  const { concentration } = await import('./spendModel');
  const data = {
    ...fixture,
    totals: { ...fixture.totals, in: 100, out: 0, cached: 0, top_session_tokens: [40, 30, 20], usage_incomplete: true },
  };
  expect(concentration(data)).toBe(90);
  expect(concentration({ ...data, totals: { ...data.totals, in: null, out: null } })).toBeNull();
  expect(concentration({ ...data, totals: { ...data.totals, in: 0, top_session_tokens: [] } })).toBe(0);
});

it('scales measured segments within the chart when the same day also has unknown usage', async () => {
  const day = defined(fixture.calendar_days.at(-1));
  vi.spyOn(api, 'spend').mockResolvedValue({
    ...fixture,
    rows: [
      { ...defined(fixture.rows[0]), day, in: 1000, out: 200 },
      { ...defined(fixture.rows[0]), day, model: 'unknown', in: null, out: null },
    ],
  });
  const { container } = render(<Spend overview={overview as Overview} />);
  await screen.findByRole('rowheader', { name: 'GPT-6.1 Sol · Codex' });
  const segments = [...container.querySelectorAll<HTMLElement>('.spend-segment')];
  expect(segments).toHaveLength(1);
  expect(defined(segments[0]).style.width).toBe('100%');
});

it('shows the known total, known shares and partial day bars alongside entirely unknown groups', async () => {
  const day = defined(fixture.calendar_days.at(-1));
  const rows = [
    { ...defined(fixture.rows[0]), day, in: 1000, cached: 600, out: 200, usage_incomplete: false },
    { ...defined(fixture.rows[0]), day, model: 'partial', in: null, cached: null, out: 300, usage_incomplete: true },
    { ...defined(fixture.rows[0]), day, model: 'missing', in: null, cached: null, out: null, usage_incomplete: true },
  ];
  vi.spyOn(api, 'spend').mockResolvedValue({
    ...fixture,
    rows,
    totals: {
      ...fixture.totals,
      in: 1000,
      out: 500,
      cached: 600,
      unknown_sessions: 2,
      top_session_tokens: [600, 600, 300],
    },
  });
  const { container } = render(<Spend overview={{ ...overview, rows: [], history_truncated: true } as Overview} />);
  await screen.findByRole('rowheader', { name: 'partial · Codex' });
  expect(screen.getByText(/≥ 1,500 tokens · 2 sessions with unknown usage/)).toBeInTheDocument();
  expect(screen.getByText('Top 3 sessions = 100% of known usage.')).toBeInTheDocument();
  expect(screen.getByText('80%')).toBeInTheDocument();
  expect(screen.getByText('20%')).toBeInTheDocument();
  expect(container.querySelectorAll('.spend-segment')).toHaveLength(2);
  expect(container.querySelector('.partial-day')).toBeInTheDocument();
  expect(screen.getByRole('rowheader', { name: 'missing · Codex' }).closest('tr')).toHaveTextContent('unknown');
});
