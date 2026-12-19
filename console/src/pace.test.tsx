import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import vectors from '../fixtures/pace.json';
import spend from '../fixtures/spend.json';
import overview from '../fixtures/overview.json';
import { pace } from './pace';
import { QuotaBar } from './Quota';
import { api } from './api';
import type { Overview } from './types';
afterEach(() => vi.restoreAllMocks());
it.each(vectors)('classifies $state for $used at $at, now $now', c => {
  expect(pace(c.used, c.minutes, c.reset, c.at, c.now).state).toBe(c.state);
});
it('keeps projections uncapped and anchors the rate at observation time', () => {
  expect(pace(60, 300, 18000, 7200, 7200)).toMatchObject({ projected: 150, hours: 4 / 3, left: 40 });
  expect(pace(60, 300, 18000, 7200, 7300)).toMatchObject({ projected: 150, hours: (4800 - 100) / 3600 });
  expect(pace(0, 300, 18000, 7200, 7200)).toMatchObject({ projected: 0, hours: null });
  for (const value of [NaN, Infinity]) {
    expect(pace(value, 300, 18000, 7200, 7200).state).toBe('unknown');
    expect(pace(60, value, 18000, 7200, 7200).state).toBe('unknown');
    expect(pace(60, 300, value, 7200, 7200).state).toBe('unknown');
  }
});
it('loads spend only on opening, shows uncapped pace, and closes with focus restored', async () => {
  const load = vi.spyOn(api, 'spend').mockResolvedValue(spend);
  const data = { ...overview, quota: { codex: { at: 7200, reached: null, windows: [
    { name: 'primary', used: 60, window_minutes: 300, resets_at: 18000 },
  ] } } } as Overview;
  render(<QuotaBar data={data} now={7200}/>);
  const button = screen.getByRole('button', { name: 'Quota' });
  expect(button).toHaveTextContent('Codex · 5 h · 40% left · runs out in 1h 20m');
  expect(screen.getByRole('progressbar')).toHaveValue(40);
  expect(load).not.toHaveBeenCalled();
  fireEvent.click(button);
  await screen.findByText('Delegate tokens · last 7 days');
  await screen.findByText(/codex ·.*100% of known usage/);
  expect(screen.getByText(/claude ·.*unknown of known usage/)).toBeInTheDocument();
  expect(load).toHaveBeenCalledWith(7, expect.any(AbortSignal));
  expect(screen.getByText(/150% projected/)).toBeInTheDocument();
  fireEvent.keyDown(button, { key: 'Escape' });
  expect(button).toHaveFocus(); expect(button).toHaveAttribute('aria-expanded', 'false');
  load.mockRejectedValue(new Error('offline'));
  fireEvent.mouseEnter(button);
  await screen.findByText('Spend unavailable');
  fireEvent.mouseLeave(button.parentElement!);
  fireEvent.blur(button, { relatedTarget: document.body });
  await waitFor(() => expect(button).toHaveAttribute('aria-expanded', 'false'));
});
