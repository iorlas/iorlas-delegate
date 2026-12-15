import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { api } from './api';
import { OverviewPage } from './App';
import { ConversationGroups, History } from './components';
import raw from '../fixtures/overview.json';
import type { Overview, SessionRow } from './types';
type HistoryPage = Awaited<ReturnType<typeof api.history>>;
const data = raw as Overview, row = data.rows.find(r => r.state === 'done')!;
it('links the older count to on-demand History', () => {
  const view = render(<OverviewPage data={{ ...data, history_omitted: 238 }} now={data.now} opened={[]} running={[]}/>);
  expect(screen.getByRole('link', { name: '238 older sessions' })).toHaveAttribute('href', '#/history');
  view.rerender(<OverviewPage data={{ ...data, history_omitted: 0 }} now={data.now} opened={[]} running={[]}/>);
  expect(screen.queryByText(/older sessions/)).toBeNull();
});
it('uses the exact launcher title and updates it on rename, with a separate short ID', () => {
  const rows = [{ ...row, launcher_name: 'Exact Claude title · punctuation' }];
  const view = render(<ConversationGroups rows={rows} now={data.now} opened={[]}/>);
  expect(screen.getByText('Exact Claude title · punctuation', { selector: 'strong' })).toBeVisible();
  expect(screen.getByTitle(row.parent_id!)).toHaveClass('conversation-id');
  view.rerender(<ConversationGroups rows={[{ ...rows[0]!, launcher_name: 'Renamed' }]} now={data.now} opened={[]}/>);
  expect(screen.getByText('Renamed', { selector: 'strong' })).toBeVisible();
});
it('fetches history on entry, deduplicates rows and loads the next page only on demand', async () => {
  const older: SessionRow = { ...row, session_id: 'older', title: 'Older result' };
  const history = vi.spyOn(api, 'history').mockResolvedValueOnce({ rows: [row], next: 50, remaining: 1, issues: [] })
    .mockResolvedValueOnce({ rows: [older], next: 51, remaining: 0, issues: [] });
  render(<History rows={[row]} now={data.now} opened={[]}/>);
  expect(screen.queryByText('No history.')).toBeNull();
  const more = await screen.findByRole('button', { name: 'Load older sessions' });
  expect(history).toHaveBeenCalledTimes(1);
  expect(screen.getAllByRole('link', { name: row.title })).toHaveLength(1);
  fireEvent.click(more);
  expect(await screen.findByRole('link', { name: 'Older result' })).toBeVisible();
  expect(history.mock.calls[1]![0]).toBe(50);
  expect(screen.queryByRole('button', { name: 'Load older sessions' })).toBeNull();
});
it('retries a failed page without discarding loaded history', async () => {
  vi.spyOn(api, 'history').mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce({ rows: [row], next: 1, remaining: 0, issues: [] });
  render(<History rows={[row]} now={data.now} opened={[]}/>);
  fireEvent.click(await screen.findByRole('button', { name: 'Retry history' }));
  await waitFor(() => expect(screen.queryByText('Loading history…')).toBeNull());
  expect(screen.getByRole('link', { name: row.title })).toBeVisible();
});
it('cancels history on departure, ignoring both late success and rejection', async () => {
  for (const reject of [false, true]) {
    let resolve!: (value: HistoryPage) => void;
    let fail!: (error: Error) => void;
    const pending = new Promise<HistoryPage>((yes, no) => { resolve = yes; fail = no; });
    const request = vi.spyOn(api, 'history').mockReturnValue(pending);
    const view = render(<History rows={[]} now={data.now} opened={[]}/>);
    const signal = request.mock.calls.at(-1)![1]!;
    view.unmount(); expect(signal.aborted).toBe(true);
    if (reject) fail(new Error('cancelled')); else resolve({ rows: [row], next: 1, remaining: 0, issues: [] });
    await pending.catch(() => {});
  }
});

it('shows an empty History only after a successful empty page', async () => {
  vi.spyOn(api, 'history').mockResolvedValue({ rows: [], next: 0, remaining: 0, issues: [] });
  render(<History rows={[]} now={data.now} opened={[]}/>);
  expect(await screen.findByText('No history.')).toBeVisible();
});

it('keeps older denial evidence and historical problem filtering after paging', async () => {
  vi.spyOn(api, 'history').mockResolvedValue({ rows: [row], next: 1, remaining: 0,
    issues: [{ session: row.session_id, kind: 'denied', text: 'Sandbox denial' }] });
  render(<History rows={[]} now={data.now + 86400 * 2} opened={[]}/>);
  expect(await screen.findByRole('link', { name: 'Open denied operation' })).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Problems' }));
  expect(screen.getByRole('link', { name: row.title })).toBeVisible();
});

it('keeps an empty attention lane quiet when older results are omitted', () => {
  render(<OverviewPage data={{ ...data, rows: [], issues: [], history_omitted: 30 }} now={data.now} opened={[]} running={[]}/>);
  expect(screen.getByText('0 attention')).toBeVisible();
  expect(screen.queryByRole('region', { name: 'Attention' })).toBeNull();
  expect(screen.getByRole('link', { name: '30 older sessions' })).toBeVisible();
});
