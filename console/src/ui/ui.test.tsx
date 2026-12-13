import { act, fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { CopyButton } from './CopyButton';
import { Disclosure } from './Disclosure';
import { Empty } from './Empty';
import { Meter } from './Meter';
import { Num } from './Num';
import { StatusPill } from './StatusPill';
import { TimeAgo } from './TimeAgo';
import fixture from '../../fixtures/session.json';
import type { Session } from '../types';
it('gives compact numbers exact titles, including zero and missing values', () => {
  const { rerender } = render(<Num value={75700000}/>);
  expect(screen.getByText('75.7M')).toHaveAttribute('title', '75,700,000');
  rerender(<Num value={0}/>); expect(screen.getByText('0')).toHaveAttribute('title', '0');
  rerender(<Num value={null}/>); expect(screen.getByText('unknown')).toHaveAttribute('title', 'unknown');
});
it('keeps state understandable without colour', () => {
  render(<StatusPill row={{ ...fixture, state: 'done', problems: ['note'] } as Session}/>);
  expect(screen.getByText('Finished with notes')).toHaveAttribute('title', 'done');
});
it('gives meters a name, value and readable share', () => {
  render(<Meter label="Weekly usage" value={.2}/>);
  expect(screen.getByRole('progressbar', { name: 'Weekly usage' })).toHaveAttribute('value', '0.2');
  expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuetext', '<1% used');
});
it('renders an empty sentence and optional recovery action', () => {
  render(<Empty action={<a href="#/">Overview</a>}>Nothing is running right now.</Empty>);
  expect(screen.getByText('Nothing is running right now.')).toBeVisible();
  expect(screen.getByRole('link', { name: 'Overview' })).toHaveAttribute('href', '#/');
});
it('retains native disclosure semantics and focus across updates', () => {
  const { container, rerender } = render(<Disclosure title="Details">Evidence</Disclosure>);
  const details = container.querySelector('details')!, summary = container.querySelector('summary')!;
  details.open = true; fireEvent(details, new Event('toggle')); summary.focus();
  rerender(<Disclosure title="Details">More evidence</Disclosure>);
  expect(details.open).toBe(true); expect(summary).toHaveFocus();
});
it('copies exact text and announces failures', async () => {
  const writeText = vi.fn().mockRejectedValue(new Error('unavailable'));
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
  render(<CopyButton text="exact value" label="Copy ID"/>);
  fireEvent.click(screen.getByRole('button', { name: 'Copy ID' }));
  expect(writeText).toHaveBeenCalledWith('exact value');
  expect(await screen.findByRole('status')).toHaveTextContent('Copy failed');
});
it('updates a semantic time quietly, freezes on disconnect and pauses while hidden', () => {
  vi.useFakeTimers(); vi.setSystemTime(new Date('2026-12-12T12:00:00Z'));
  const at = Date.now() / 1000;
  const { container, rerender, unmount } = render(<TimeAgo at={at}/>);
  try {
    expect(container.querySelector('time')).toHaveAttribute('datetime', new Date(at * 1000).toISOString());
    expect(container.querySelector('time')).toHaveAttribute('title', new Date(at * 1000).toLocaleString());
    expect(screen.getByText('just now')).toBeVisible();
    act(() => vi.advanceTimersByTime(120000)); expect(screen.getByText('2 min ago')).toBeVisible();
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
    fireEvent(document, new Event('visibilitychange'));
    act(() => vi.advanceTimersByTime(120000)); expect(screen.getByText('2 min ago')).toBeVisible();
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
    fireEvent(document, new Event('visibilitychange')); expect(screen.getByText('4 min ago')).toBeVisible();
    rerender(<TimeAgo at={at} now={at + 60} frozen/>);
    act(() => vi.advanceTimersByTime(120000)); expect(screen.getByText('1 min ago')).toBeVisible();
    expect(container.querySelector('[aria-live]')).toBeNull();
  } finally { unmount(); vi.useRealTimers(); }
});
it('uses a supplied snapshot clock without advancing beyond it', () => {
  vi.useFakeTimers();
  const { unmount } = render(<TimeAgo at={100} now={220}/>);
  try {
    act(() => vi.advanceTimersByTime(120000));
    expect(screen.getByText('2 min ago')).toBeVisible();
  } finally { unmount(); vi.useRealTimers(); }
});

it('distinguishes remaining capacity and unavailable quota in accessible meters', () => {
  const { rerender } = render(<Meter label="Weekly remaining" value={16} remaining/>);
  expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuetext', '16% remaining');
  rerender(<Meter label="Weekly remaining" value={undefined} remaining/>);
  expect(screen.getByRole('progressbar')).not.toHaveAttribute('value');
  expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuetext', 'Unavailable');
});
