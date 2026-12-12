import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import overviewFixture from '../fixtures/overview.json';
import sessionFixture from '../fixtures/session.json';
import { api } from './api';
import { TimelineDefinitions } from './components';
import { Ledger } from './Ledger';
import { SessionView } from './SessionView';
import type { Overview, Session } from './types';

const overview = overviewFixture as Overview,
  session = sessionFixture as Session;
afterEach(() => {
  vi.restoreAllMocks();
  window.getSelection()?.removeAllRanges();
});
it('shows silence honestly, stops safely, and disables Stop while disconnected', async () => {
  const stop = vi.spyOn(api, 'stop').mockResolvedValue({ survivors: [], uncertain: true });
  const running = { ...session, state: 'running' as const, ended_at: null, last_activity_at: overview.now - 180 };
  const { rerender } = render(
    <SessionView session={running} overview={overview} now={overview.now} disconnected={false} />,
  );
  expect(screen.getByText(/3 min ago/)).toBeInTheDocument();
  expect(screen.queryByText(/thinking/i)).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
  expect(await screen.findByText('Stop sent, but the processes could not be verified.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Stop requested' }));
  expect(stop).toHaveBeenCalledTimes(1);
  expect(stop).toHaveBeenCalledWith(session.session_id);
  rerender(<SessionView session={running} overview={overview} now={overview.now} disconnected />);
  expect(screen.getByRole('button', { name: 'Stop requested' })).toBeDisabled();
});
it('keeps focused command cards, selection and scroll across polling updates; End respects inputs', () => {
  const { container, rerender } = render(
    <SessionView session={session} overview={overview} now={overview.now} disconnected={false} />,
  );
  const scroll = container.querySelector('.conversation') as HTMLElement;
  Object.defineProperties(scroll, {
    scrollHeight: { configurable: true, value: 2000 },
    clientHeight: { configurable: true, value: 500 },
  });
  scroll.scrollTop = 100;
  fireEvent.scroll(scroll);
  expect(screen.getByRole('button', { name: /Jump to latest/ })).toBeInTheDocument();
  const summary = container.querySelector('.command summary') as HTMLElement;
  summary.focus();
  const text = container.querySelector('.message .markdown')!.firstChild!;
  const range = document.createRange();
  range.selectNodeContents(text);
  window.getSelection()!.removeAllRanges();
  window.getSelection()!.addRange(range);
  const selected = window.getSelection()!.toString();
  rerender(
    <SessionView
      session={{ ...session, activity: [...session.activity], next: session.next + 1 }}
      overview={overview}
      now={overview.now + 2}
      disconnected={false}
    />,
  );
  expect(scroll.scrollTop).toBe(100);
  expect(summary).toHaveFocus();
  expect(window.getSelection()!.toString()).toBe(selected);
  const input = document.createElement('input');
  container.append(input);
  fireEvent.keyDown(input, { key: 'End' });
  expect(scroll.scrollTop).toBe(100);
  window.getSelection()!.removeAllRanges();
  fireEvent.keyDown(window, { key: 'End' });
  expect(scroll.scrollTop).toBe(2000);
});
it('loads ledger details through incremental API and toggles absolute / percent coverage', async () => {
  vi.spyOn(api, 'session').mockResolvedValue(session);
  render(
    <>
      <TimelineDefinitions />
      <Ledger data={{ ...overview, rows: [session] }} />
    </>,
  );
  expect(await screen.findByText(/1 \/ 1 session record loaded/)).toBeInTheDocument();
  expect(screen.getAllByText(/min total/)).toHaveLength(2);
  expect(screen.getAllByText(/command samples/)[0]!).toHaveTextContent('6 command samples');
  fireEvent.click(screen.getByRole('button', { name: 'Show percent' }));
  expect(screen.getByRole('button', { name: 'Show minutes' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getAllByText(/% observed/)).toHaveLength(2);
});

it('opens finished stories at the top, shows the closing answer once, and warns in the header', () => {
  vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(2000);
  const done = {
    ...session,
    state: 'done' as const,
    problems: ['Review needed'],
    answer: 'Final unique answer',
    activity: [
      ...session.activity,
      {
        n: 999,
        k: 'message' as const,
        s: 'finished' as const,
        at: overview.now,
        t: 'Final unique answer',
      },
    ],
  };
  const { container, rerender } = render(
    <SessionView session={done} overview={overview} now={overview.now} disconnected={false} />,
  );
  const scroll = container.querySelector('.conversation')!;
  expect(scroll.scrollTop).toBe(0);
  expect(screen.getAllByText('Final unique answer')).toHaveLength(1);
  expect(screen.getByText('Finished with notes')).toBeInTheDocument();
  expect(screen.getByText('Additional observations').closest('details')).toHaveTextContent('Review needed');
  rerender(
    <SessionView
      session={{ ...done, next: done.next + 1 }}
      overview={overview}
      now={overview.now}
      disconnected={false}
    />,
  );
  expect(scroll.scrollTop).toBe(0);
  fireEvent.keyDown(window, { key: 'End' });
  expect(scroll.scrollTop).toBe(2000);
  rerender(
    <SessionView
      session={{ ...done, next: done.next + 2 }}
      overview={overview}
      now={overview.now}
      disconnected={false}
    />,
  );
  expect(scroll.scrollTop).toBe(2000);
});
it('opens running sessions at the latest activity', () => {
  vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(2000);
  const { container } = render(
    <SessionView
      session={{ ...session, state: 'running', ended_at: null }}
      overview={overview}
      now={overview.now}
      disconnected={false}
    />,
  );
  expect(container.querySelector('.conversation')!.scrollTop).toBe(2000);
});

it('shows failed and successful attempt tokens with explicit unknown usage', () => {
  render(
    <SessionView
      session={{
        ...session,
        attempts: [
          {
            harness: 'codex',
            model: 'first',
            state: 'failed',
            reason: 'rate_limited',
            tokens: { in: 100, cached: 60, out: 20 },
          },
          {
            harness: 'claude',
            model: 'second',
            state: 'done',
            reason: null,
            tokens: { in: null, cached: null, out: null },
          },
        ],
      }}
      overview={overview}
      now={overview.now}
      disconnected={false}
    />,
  );
  expect(
    screen.getByText((_, el) => el?.tagName === 'TD' && el.textContent === '100 in (60 cached) / 20 out'),
  ).toBeInTheDocument();
  expect(
    screen.getByText((_, el) => el?.tagName === 'TD' && el.textContent === 'unknown in (unknown cached) / unknown out'),
  ).toBeInTheDocument();
  expect(screen.getByText('rate_limited')).toBeInTheDocument();
});

it('keeps additional observations disclosed and named header controls in reading order', () => {
  const { container } = render(
    <SessionView
      session={{ ...session, state: 'running', ended_at: null }}
      overview={overview}
      now={overview.now}
      disconnected={false}
    />,
  );
  const observations = screen.getByText('Additional observations').closest('details')!;
  expect(observations).not.toHaveAttribute('open');
  observations.open = true;
  expect(observations).toHaveTextContent(session.problems[4]!);
  (container.querySelector('.shared-detail') as HTMLDetailsElement).open = true;
  const controls = [...container.querySelectorAll<HTMLElement>('button')];
  const info = screen.getByRole('button', { name: 'Info' }),
    stop = screen.getByRole('button', { name: 'Stop' });
  expect(controls.indexOf(info)).toBeLessThan(controls.indexOf(stop));
  expect(info).toHaveAttribute('title', 'Info');
  expect(info).toHaveAttribute('aria-expanded', 'false');
  fireEvent.click(info);
  expect(info).toHaveAttribute('aria-expanded', 'true');
  for (const control of screen.getAllByRole('button').filter((button) => !(button as HTMLButtonElement).disabled)) {
    expect(control.tabIndex).toBe(0);
    control.focus();
    expect(control).toHaveFocus();
  }
});

it('places finished answers and failure recovery before the brief and activity', () => {
  const { container, rerender } = render(
    <SessionView
      session={{ ...session, state: 'done', answer: 'The full result' }}
      overview={overview}
      now={overview.now}
      disconnected={false}
    />,
  );
  const reading = container.querySelector('.reading')!;
  expect(reading.firstElementChild).toHaveAttribute('aria-label', 'Terminal outcome');
  expect(reading.firstElementChild).toHaveTextContent('The full result');
  expect(screen.getByRole('button', { name: 'Copy answer' })).toBeInTheDocument();
  rerender(
    <SessionView
      session={{ ...session, state: 'failed', answer: '', problems: ['Recorded failure reason'] }}
      overview={overview}
      now={overview.now}
      disconnected={false}
    />,
  );
  expect(reading.firstElementChild).toHaveTextContent('Recorded failure reason');
  expect(screen.getAllByText('Recorded failure reason')).toHaveLength(1);
  expect(reading.firstElementChild).toHaveTextContent('ask your calling agent to retry or continue');
});

it('preserves live reading position, focus and selection through appended activity and completion', () => {
  const running = { ...session, state: 'running' as const, answer: '', ended_at: null };
  const { container, rerender } = render(
    <SessionView session={running} overview={overview} now={overview.now} disconnected={false} />,
  );
  const scroll = container.querySelector('.conversation') as HTMLElement;
  Object.defineProperties(scroll, { scrollHeight: { configurable: true, value: 2000 }, clientHeight: { value: 500 } });
  const card = container.querySelector('.command')!;
  // The first visible card is the scroll anchor; completion inserts an outcome above it.
  vi.spyOn(card, 'getBoundingClientRect').mockReturnValue({ top: 20, bottom: 100 } as DOMRect);
  scroll.scrollTop = 100;
  fireEvent.scroll(scroll);
  const summary = card.querySelector('summary')!;
  summary.focus();
  const range = document.createRange();
  range.selectNodeContents(summary);
  window.getSelection()!.removeAllRanges();
  window.getSelection()!.addRange(range);
  const selected = window.getSelection()!.toString();
  const updated = {
    ...running,
    next: running.next + 1,
    activity: [
      ...running.activity,
      { n: 999, k: 'message' as const, s: 'finished' as const, at: overview.now, t: 'New recorded activity' },
    ],
  };
  rerender(<SessionView session={updated} overview={overview} now={overview.now} disconnected={false} />);
  expect(scroll.scrollTop).toBe(100);
  vi.mocked(card.getBoundingClientRect).mockReturnValue({ top: 320, bottom: 400 } as DOMRect);
  rerender(
    <SessionView
      session={{ ...updated, state: 'done', answer: 'Finished answer' }}
      overview={overview}
      now={overview.now}
      disconnected={false}
    />,
  );
  expect(scroll.scrollTop).toBe(400);
  expect(summary).toHaveFocus();
  expect(window.getSelection()!.toString()).toBe(selected);
  const announcement = container.querySelector('[role="status"]');
  expect(announcement).toHaveAttribute('aria-live', 'polite');
  expect(announcement).toHaveTextContent('Worker finished with notes. Outcome is available at the top.');
  fireEvent.keyDown(window, { key: 'End', shiftKey: true });
  expect(scroll.scrollTop).toBe(400);
});

it('follows appended live activity only while the reader is at the bottom', () => {
  const running = { ...session, state: 'running' as const, ended_at: null };
  const { container, rerender } = render(
    <SessionView session={running} overview={overview} now={overview.now} disconnected={false} />,
  );
  const scroll = container.querySelector('.conversation') as HTMLElement;
  Object.defineProperties(scroll, { scrollHeight: { configurable: true, value: 2000 }, clientHeight: { value: 500 } });
  scroll.scrollTop = 1500;
  fireEvent.scroll(scroll);
  Object.defineProperty(scroll, 'scrollHeight', { value: 2300 });
  rerender(
    <SessionView
      session={{ ...running, next: running.next + 1, activity: [...running.activity] }}
      overview={overview}
      now={overview.now}
      disconnected={false}
    />,
  );
  expect(scroll.scrollTop).toBe(2300);
});

it('resolves delayed command links, highlights and focuses once across subsequent polls', () => {
  const command = session.activity.find((item) => item.k === 'command')!;
  const scroll = vi.fn();
  HTMLElement.prototype.scrollIntoView = scroll;
  const { container, rerender } = render(
    <SessionView
      session={{ ...session, activity: [] }}
      overview={overview}
      now={overview.now}
      disconnected={false}
      commandTarget={String(command.n)}
    />,
  );
  expect(screen.getByText(/Linked command is unavailable/)).toBeInTheDocument();
  rerender(
    <SessionView
      session={session}
      overview={overview}
      now={overview.now}
      disconnected={false}
      commandTarget={String(command.n)}
    />,
  );
  const card = container.querySelector('[data-selected="true"]') as HTMLDetailsElement;
  expect(card.open).toBe(true);
  expect(card.querySelector('summary')).toHaveFocus();
  expect(scroll).toHaveBeenCalledTimes(1);
  rerender(
    <SessionView
      session={{ ...session, activity: [...session.activity], next: session.next + 1 }}
      overview={overview}
      now={overview.now}
      disconnected={false}
      commandTarget={String(command.n)}
    />,
  );
  expect(scroll).toHaveBeenCalledTimes(1);
});
it('navigates commands and failures while protecting typing, modifiers and selections', () => {
  const { container } = render(
    <SessionView session={session} overview={overview} now={overview.now} disconnected={false} />,
  );
  const cards = [...container.querySelectorAll<HTMLDetailsElement>('.command')];
  fireEvent.keyDown(window, { key: 'j' });
  expect(cards[0]!.querySelector('summary')).toHaveFocus();
  fireEvent.keyDown(window, { key: 'j' });
  expect(cards[1]!.querySelector('summary')).toHaveFocus();
  fireEvent.keyDown(window, { key: 'k' });
  expect(cards[0]!.querySelector('summary')).toHaveFocus();
  fireEvent.keyDown(window, { key: 'f' });
  expect(container.querySelector('[data-selected="true"] summary')).toHaveTextContent('Failed');
  const active = document.activeElement;
  const range = document.createRange();
  range.selectNodeContents(active!);
  window.getSelection()!.removeAllRanges();
  window.getSelection()!.addRange(range);
  fireEvent.keyDown(window, { key: 'j' });
  expect(document.activeElement).toBe(active);
  window.getSelection()!.removeAllRanges();
  fireEvent.keyDown(window, { key: 'j', ctrlKey: true });
  expect(document.activeElement).toBe(active);
  const input = document.createElement('textarea');
  container.append(input);
  fireEvent.keyDown(input, { key: 'k' });
  expect(document.activeElement).toBe(active);
  const editable = document.createElement('div');
  editable.setAttribute('contenteditable', '');
  container.append(editable);
  fireEvent.keyDown(editable, { key: 'j' });
  expect(document.activeElement).toBe(active);
  expect(screen.getByLabelText('Keyboard shortcuts')).toBeInTheDocument();
});

it('mounts the shared clock only while expanded and keeps the selected command when collapsed', () => {
  const { container, rerender } = render(
    <SessionView session={session} overview={overview} now={overview.now} disconnected={false} />,
  );
  const disclosure = container.querySelector('.shared-detail') as HTMLDetailsElement;
  expect(disclosure.querySelector('[aria-label="Shared clock"]')).toBeNull();
  disclosure.open = true;
  fireEvent(disclosure, new Event('toggle'));
  expect(disclosure.querySelector('[aria-label="Shared clock"]')).toBeInTheDocument();
  const command = container.querySelector('.command summary') as HTMLElement;
  command.focus();
  disclosure.open = false;
  fireEvent(disclosure, new Event('toggle'));
  rerender(
    <SessionView session={{ ...session }} overview={{ ...overview }} now={overview.now + 2} disconnected={false} />,
  );
  expect(disclosure.querySelector('[aria-label="Shared clock"]')).toBeNull();
  expect(command).toHaveFocus();
});

it('keeps the full session ID in copyable details and uses a sentence when its title is missing', () => {
  const { container } = render(
    <SessionView session={{ ...session, title: '' }} overview={overview} now={overview.now} disconnected={false} />,
  );
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Untitled session');
  expect(screen.getByRole('banner')).not.toHaveTextContent(session.session_id);
  fireEvent.click(screen.getByRole('button', { name: 'Info' }));
  expect(screen.getByRole('button', { name: 'Copy session ID' })).toBeVisible();
  expect(screen.getByRole('region', { name: 'Session information' })).toHaveTextContent(session.session_id);
});

it('reveals offscreen Info from the live tail and keeps it visible across incoming activity', () => {
  vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(2000);
  let panelTop = -1130;
  const bounds = HTMLElement.prototype.getBoundingClientRect;
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    return this.getAttribute('aria-label') === 'Session information'
      ? ({ top: panelTop, bottom: panelTop + 450 } as DOMRect)
      : bounds.call(this);
  });
  const reveal = vi.fn(function (this: HTMLElement) {
    expect(this.getBoundingClientRect().top).toBeLessThan(0);
    panelTop = 0;
    this.closest('.conversation')!.scrollTop = 870;
  });
  const original = HTMLElement.prototype.scrollIntoView;
  HTMLElement.prototype.scrollIntoView = reveal;
  try {
    const running = { ...session, state: 'running' as const, answer: '', ended_at: null };
    const { container, rerender } = render(
      <SessionView session={running} overview={overview} now={overview.now} disconnected={false} />,
    );
    const scroll = container.querySelector('.conversation')!;
    expect(scroll.scrollTop).toBe(2000);
    fireEvent.click(screen.getByRole('button', { name: 'Info' }));
    const panel = screen.getByRole('region', { name: 'Session information' });
    expect(reveal).toHaveBeenCalledWith({ block: 'start', behavior: 'instant' });
    expect(panel.getBoundingClientRect().top).toBe(0);
    expect(panel).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Copy session ID' })).toBeVisible();
    rerender(
      <SessionView
        session={{ ...running, next: running.next + 1, activity: [...running.activity] }}
        overview={overview}
        now={overview.now + 2}
        disconnected={false}
      />,
    );
    expect(scroll.scrollTop).toBe(870);
    expect(panel).toHaveFocus();
    fireEvent.click(screen.getByRole('button', { name: 'Info' }));
    expect(screen.queryByRole('region', { name: 'Session information' })).toBeNull();
    expect(reveal).toHaveBeenCalledOnce();
  } finally {
    HTMLElement.prototype.scrollIntoView = original;
  }
});

it('keeps secondary analytics in Metrics before the activity reading tail', () => {
  const { container } = render(
    <SessionView session={session} overview={overview} now={overview.now} disconnected={false} />,
  );
  const metrics = screen.getByText('Metrics').closest('details')!;
  expect(metrics).not.toHaveAttribute('open');
  expect(metrics).toContainElement(screen.getByRole('heading', { name: 'Turn speed', hidden: true }));
  expect(metrics).toContainElement(container.querySelector('footer'));
  expect(metrics.compareDocumentPosition(screen.getByRole('region', { name: 'Activity story' })) & 4).toBe(4);
});
