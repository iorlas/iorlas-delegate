import { act, fireEvent, render, screen, within, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { SessionView } from './SessionView';
import { Ledger } from './Ledger';
import { TimelineDefinitions } from './components';
import { api } from './api';
import type { Activity, Overview, Session } from './types';
import overviewFixture from '../fixtures/overview.json';
import sessionFixture from '../fixtures/session.json';
const overview = overviewFixture as Overview, session = sessionFixture as Session;
beforeEach(() => {
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true; this.querySelector<HTMLElement>('button')?.focus();
  };
});
afterEach(() => { vi.restoreAllMocks(); window.getSelection()?.removeAllRanges(); });
it('shows lane and route in the session header only when a lane was used', () => {
  const view = render(<SessionView session={{ ...session, lane_name: 'project-api', route: 'project' }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.getByText('Lane: project-api · Route: project')).toBeInTheDocument();
  view.rerender(<SessionView session={session} overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.queryByText(/Lane:/)).not.toBeInTheDocument();
});
it('shows silence honestly, stops safely, and disables Stop while disconnected', async () => {
  const stop = vi.spyOn(api, 'stop').mockResolvedValue({ survivors: [], uncertain: true });
  const running = { ...session, state: 'running' as const, ended_at: null, last_activity_at: overview.now - 180 };
  const { rerender } = render(<SessionView session={running} overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.getAllByText(/No activity for 3 min/)).toHaveLength(1);
  expect(screen.getByRole('banner')).toHaveTextContent('No activity for 3 min');
  expect(screen.queryByText(/thinking/i)).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
  fireEvent.click(screen.getByRole('button', { name: 'Stop?' }));
  expect(await screen.findByText('Stop sent, but the processes could not be verified.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Stop requested' }));
  expect(stop).toHaveBeenCalledTimes(1);
  expect(stop).toHaveBeenCalledWith(session.session_id);
  rerender(<SessionView session={running} overview={overview} now={overview.now} disconnected/>);
  expect(screen.getByRole('banner')).toHaveTextContent('Last known: No activity for 3 min');
  expect(screen.getByRole('button', { name: 'Stop requested' })).toBeDisabled();
});
it('keeps focused command cards, selection and scroll across polling updates; End respects inputs', () => {
  const { container, rerender } = render(<SessionView session={session} overview={overview} now={overview.now} disconnected={false}/>);
  const scroll = container.querySelector('.conversation') as HTMLElement;
  Object.defineProperties(scroll, { scrollHeight: { configurable: true, value: 2000 }, clientHeight: { configurable: true, value: 500 } });
  scroll.scrollTop = 100; fireEvent.scroll(scroll);
  expect(screen.getByRole('button', { name: /View result/ })).toBeInTheDocument();
  const summary = container.querySelector('.command summary') as HTMLElement;
  summary.focus();
  const text = container.querySelector('.message .markdown')!.firstChild!;
  const range = document.createRange(); range.selectNodeContents(text);
  window.getSelection()!.removeAllRanges(); window.getSelection()!.addRange(range);
  const selected = window.getSelection()!.toString();
  rerender(<SessionView session={{ ...session, activity: [...session.activity], next: session.next + 1 }}
    overview={overview} now={overview.now + 2} disconnected={false}/>);
  expect(scroll.scrollTop).toBe(100); expect(summary).toHaveFocus(); expect(window.getSelection()!.toString()).toBe(selected);
  const input = document.createElement('input'); container.append(input);
  fireEvent.keyDown(input, { key: 'End' }); expect(scroll.scrollTop).toBe(100);
  window.getSelection()!.removeAllRanges();
  fireEvent.keyDown(window, { key: 'End' }); expect(scroll.scrollTop).toBe(2000);
});
it('loads ledger details through incremental API and toggles absolute / percent coverage', async () => {
  vi.spyOn(api, 'session').mockResolvedValue(session);
  render(<><TimelineDefinitions/><Ledger data={{ ...overview, rows: [session] }}/></>);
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
    ...session, state: 'done' as const, problems: ['Review needed'], answer: 'Final unique answer',
    activity: [...session.activity, {
      n: 999, k: 'message' as const, s: 'finished' as const, at: overview.now, t: 'Final unique answer',
    }],
  };
  const { container, rerender } = render(<SessionView session={done} overview={overview} now={overview.now} disconnected={false}/>);
  const scroll = container.querySelector('.conversation')!;
  expect(scroll.scrollTop).toBe(0);
  expect(screen.getAllByText('Final unique answer')).toHaveLength(1);
  expect(screen.getByText('Finished with notes', { selector: 'span' })).toBeInTheDocument();
  expect(screen.queryByText('Review needed')).toBeNull();
  rerender(<SessionView session={{ ...done, next: done.next + 1 }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(scroll.scrollTop).toBe(0);
  fireEvent.keyDown(window, { key: 'End' });
  expect(scroll.scrollTop).toBe(2000);
  rerender(<SessionView session={{ ...done, next: done.next + 2 }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(scroll.scrollTop).toBe(2000);
});
it('opens running sessions at the latest activity', () => {
  vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(2000);
  const { container } = render(<SessionView session={{ ...session, state: 'running', ended_at: null }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(container.querySelector('.conversation')!.scrollTop).toBe(2000);
});

it('shows failed and successful attempt tokens with explicit unknown usage', () => {
  render(<SessionView session={{ ...session, attempts: [
    { harness: 'codex', model: 'first', state: 'failed', reason: 'rate_limited', tokens: { in: 100, cached: 60, out: 20, reasoning: 5 } },
    { harness: 'claude', model: 'second', state: 'done', reason: null, tokens: { in: null, cached: null, out: null } },
  ] }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.getByText((_, el) =>
    el?.tagName === 'TD' && el.textContent === '40 fresh + 60 cached in / 15 out + 5 reasoning')).toBeInTheDocument();
  expect(screen.getByText((_, el) =>
    el?.tagName === 'TD' && el.textContent === 'unknown in / unknown out')).toBeInTheDocument();
  expect(screen.getByText('rate_limited')).toBeInTheDocument();
});

it('keeps named header controls in reading order without generic observations', () => {
  const { container } = render(<SessionView session={{ ...session, state: 'running', ended_at: null }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.queryByText('Additional observations')).toBeNull();
  const controls = [...container.querySelectorAll<HTMLElement>('button')];
  const info = screen.getByRole('button', { name: 'Info' }), stop = screen.getByRole('button', { name: 'Stop' });
  expect(controls.indexOf(info)).toBeLessThan(controls.indexOf(stop));
  expect(info).toHaveAttribute('title', 'Info');
  expect(info).toHaveAttribute('aria-expanded', 'false');
  fireEvent.click(info); expect(info).toHaveAttribute('aria-expanded', 'true');
  for (const control of screen.getAllByRole('button').filter(button => !(button as HTMLButtonElement).disabled)) {
    expect(control.tabIndex).toBe(0); control.focus(); expect(control).toHaveFocus();
  }
});

it('places finished answers and failure recovery before the brief and activity', () => {
  const { container, rerender } = render(<SessionView session={{ ...session, state: 'done', answer: 'The full result' }}
    overview={overview} now={overview.now} disconnected={false}/>);
  const reading = container.querySelector('.reading')!;
  expect(reading.firstElementChild).toHaveAttribute('aria-label', 'Terminal outcome');
  expect(reading.firstElementChild).toHaveTextContent('The full result');
  expect(screen.getByRole('button', { name: 'Copy answer' })).toBeInTheDocument();
  rerender(<SessionView session={{ ...session, state: 'failed', answer: '', problems: ['Recorded failure reason'] }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(reading.firstElementChild).toHaveTextContent('Recorded failure reason');
  expect(screen.getAllByText('Recorded failure reason')).toHaveLength(1);
  expect(reading.firstElementChild).toHaveTextContent('Ask your calling agent to retry or continue');
});

it('preserves live reading position, focus and selection through appended activity and completion', () => {
  const running = { ...session, state: 'running' as const, answer: '', ended_at: null };
  const { container, rerender } = render(<SessionView session={running}
    overview={overview} now={overview.now} disconnected={false}/>);
  const scroll = container.querySelector('.conversation') as HTMLElement;
  Object.defineProperties(scroll, { scrollHeight: { configurable: true, value: 2000 }, clientHeight: { value: 500 } });
  const card = container.querySelector('.command')!;
  // The first visible card is the scroll anchor; completion inserts an outcome above it.
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const after = [...container.querySelectorAll('.command, .message')].indexOf(this) > 0;
    return { top: after ? 1000 : -100, bottom: after ? 1100 : -1 } as DOMRect;
  });
  vi.spyOn(card, 'getBoundingClientRect').mockReturnValue({ top: 20, bottom: 100 } as DOMRect);
  scroll.scrollTop = 100; fireEvent.scroll(scroll);
  const summary = card.querySelector('summary')!; summary.focus();
  const range = document.createRange(); range.selectNodeContents(summary);
  window.getSelection()!.removeAllRanges(); window.getSelection()!.addRange(range);
  const selected = window.getSelection()!.toString();
  const updated = { ...running, next: running.next + 1, activity: [...running.activity,
    { n: 999, k: 'message' as const, s: 'finished' as const, at: overview.now, t: 'New recorded activity' }] };
  rerender(<SessionView session={updated} overview={overview} now={overview.now} disconnected={false}/>);
  expect(scroll.scrollTop).toBe(100);
  vi.mocked(card.getBoundingClientRect).mockReturnValue({ top: 320, bottom: 400 } as DOMRect);
  rerender(<SessionView session={{ ...updated, state: 'done', answer: 'Finished answer' }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(scroll.scrollTop).toBe(400);
  expect(summary).toHaveFocus(); expect(window.getSelection()!.toString()).toBe(selected);
  const announcement = container.querySelector('[role="status"]');
  expect(announcement).toHaveAttribute('aria-live', 'polite');
  expect(announcement).toHaveTextContent('Worker finished with notes. Outcome is available at the top.');
  fireEvent.keyDown(window, { key: 'End', shiftKey: true }); expect(scroll.scrollTop).toBe(400);
  window.getSelection()?.removeAllRanges();
  fireEvent.click(screen.getByRole('button', { name: 'View result' }));
  expect(scroll.scrollTop).toBe(0);
  expect(screen.getByText('Finished answer')).toBeVisible();
  expect(screen.getByRole('region', { name: 'Terminal outcome' })).toHaveFocus();
  expect(screen.queryByRole('button', { name: 'View result' })).toBeNull();
});

it('follows appended live activity only while the reader is at the bottom', () => {
  const running = { ...session, state: 'running' as const, ended_at: null };
  const { container, rerender } = render(<SessionView session={running}
    overview={overview} now={overview.now} disconnected={false}/>);
  const scroll = container.querySelector('.conversation') as HTMLElement;
  Object.defineProperties(scroll, { scrollHeight: { configurable: true, value: 2000 }, clientHeight: { value: 500 } });
  scroll.scrollTop = 1500; fireEvent.scroll(scroll);
  Object.defineProperty(scroll, 'scrollHeight', { value: 2300 });
  rerender(<SessionView session={{ ...running, next: running.next + 1, activity: [...running.activity,
    { n: running.next, k: 'message', s: 'finished', at: overview.now, t: 'Appended at the tail' }] }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(scroll.scrollTop).toBe(2300);
  expect(container.querySelector('.session-follow')).toBeNull();
  expect(screen.queryByText('0 new records')).toBeNull();
  expect(screen.queryByRole('button', { name: 'Latest' })).toBeNull();
});

it('resolves delayed command links, highlights and focuses once across subsequent polls', () => {
  const command = session.activity.find(item => item.k === 'command')!;
  const scroll = vi.fn(); HTMLElement.prototype.scrollIntoView = scroll;
  const { container, rerender } = render(<SessionView session={{ ...session, activity: [] }}
    overview={overview} now={overview.now} disconnected={false} commandTarget={String(command.n)}/>);
  expect(screen.getByText(/Linked command is unavailable/)).toBeInTheDocument();
  rerender(<SessionView session={session} overview={overview} now={overview.now}
    disconnected={false} commandTarget={String(command.n)}/>);
  const card = container.querySelector('[data-selected="true"]') as HTMLDetailsElement;
  expect(card.open).toBe(true); expect(card.querySelector('summary')).toHaveFocus();
  expect(scroll).toHaveBeenCalledTimes(1);
  rerender(<SessionView session={{ ...session, activity: [...session.activity], next: session.next + 1 }}
    overview={overview} now={overview.now} disconnected={false} commandTarget={String(command.n)}/>);
  expect(scroll).toHaveBeenCalledTimes(1);
});
it('counts distinct nonempty activity since displacement and resets the boundary at the tail', () => {
  const running: Session = { ...session, state: 'running', ended_at: null, answer: '', activity: [], next: 10 };
  const { container, rerender } = render(<SessionView session={running}
    overview={overview} now={overview.now} disconnected={false}/>);
  const scroll = container.querySelector<HTMLElement>('.conversation');
  if (!scroll) throw new Error('Missing conversation');
  Object.defineProperties(scroll, { scrollHeight: { value: 2000 }, clientHeight: { value: 500 } });
  scroll.scrollTop = 100; fireEvent.scroll(scroll);
  const command: Activity = { n: 10, k: 'command', s: 'running', id: 'incoming', at: overview.now, t: 'Check new evidence' };
  const updated: Session = { ...running, next: 15, activity: [command,
    { ...command, n: 11, o: 'First update' }, { ...command, n: 12, s: 'finished', reason: 'ok' },
    { n: 13, k: 'message', s: 'finished', at: overview.now, t: 'A distinct message' },
    { n: 14, k: 'message', s: 'finished', at: overview.now, t: '   ' }] };
  rerender(<SessionView session={updated} overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.getByText('2 new activities')).toBeVisible();
  expect(scroll.scrollTop).toBe(100);
  fireEvent.click(screen.getByRole('button', { name: 'Latest' }));
  expect(scroll.scrollTop).toBe(2000);
  expect(container.querySelector('.session-follow')).toBeNull();
  scroll.scrollTop = 100; fireEvent.scroll(scroll);
  expect(screen.queryByText(/new (activity|activities)/)).toBeNull();
  rerender(<SessionView session={{ ...updated, next: 16, activity: [...updated.activity,
    { n: 15, k: 'message', s: 'finished', at: overview.now, t: 'After returning to the tail' }] }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.getByText('1 new activity')).toBeVisible();
  scroll.scrollTop = 1500; fireEvent.scroll(scroll);
  expect(container.querySelector('.session-follow')).toBeNull();
  scroll.scrollTop = 100; fireEvent.scroll(scroll);
  expect(screen.queryByText(/new (activity|activities)/)).toBeNull();
});

it('counts a completion received after displacement and keeps the original command anchor', () => {
  const command: Activity = { n: 9, k: 'command', s: 'running', id: 'long-command', at: overview.now, t: 'Long running command' };
  const running: Session = { ...session, state: 'running', ended_at: null, answer: '', activity: [command], next: 10 };
  const { container, rerender } = render(<SessionView session={running}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.getAllByText(command.t)).toHaveLength(1);
  const card = container.querySelector('.command'), scroll = container.querySelector<HTMLElement>('.conversation');
  if (!card || !scroll) throw new Error('Missing command or conversation');
  expect(card).toHaveAttribute('id', 'activity-command:long-command');
  Object.defineProperties(scroll, { scrollHeight: { value: 2000 }, clientHeight: { value: 500 } });
  scroll.scrollTop = 100; fireEvent.scroll(scroll);
  const bar = container.querySelector<HTMLElement>('.session-follow');
  if (!bar) throw new Error('Missing contextual bar');
  expect(within(bar).getByText(command.t)).toHaveClass('truncate');
  expect(within(bar).getByRole('button', { name: 'Latest' })).toBeVisible();
  rerender(<SessionView session={{ ...running, next: 11, activity: [command,
    { ...command, n: 10, s: 'finished', reason: 'ok', d: 2000, x: 0 }] }}
    overview={overview} now={overview.now + 2} disconnected={false}/>);
  expect(screen.getByText('1 new activity')).toBeVisible();
  expect(container.querySelector('.command')).toBe(card);
  expect(screen.getAllByText(command.t)).toHaveLength(1);
  fireEvent.keyDown(window, { key: 'j' });
  expect(card.querySelector('summary')).toHaveFocus();
  expect(card).toHaveAttribute('data-selected', 'true');
});

it('uses one live empty state and keeps the silence warning in metadata at the 120 second boundary', () => {
  const empty: Session = { ...session, state: 'launching', started_at: null, ended_at: null, answer: '',
    activity: [], next: 0, last_activity_at: overview.now - 119 };
  const { container, rerender } = render(<SessionView session={empty}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.getAllByText('Waiting for activity.')).toHaveLength(1);
  expect(screen.queryByText('No activity has been recorded yet.')).toBeNull();
  expect(screen.queryByText(/No activity for/)).toBeNull();
  expect(container.querySelector('.session-follow')).toBeNull();
  rerender(<SessionView session={{ ...empty, state: 'running' }}
    overview={overview} now={overview.now + 1} disconnected/>);
  expect(screen.getAllByText('Waiting for activity.')).toHaveLength(1);
  expect(screen.getAllByText(/No activity for/)).toHaveLength(1);
  expect(screen.getByRole('banner')).toHaveTextContent('Last known: No activity for 2 min');
  expect(container.querySelector('.session-follow')).toBeNull();
  rerender(<SessionView session={{ ...empty, state: 'done' }}
    overview={overview} now={overview.now + 1} disconnected={false}/>);
  expect(screen.getByText('No activity has been recorded yet.')).toBeVisible();
  expect(screen.queryByText('Waiting for activity.')).toBeNull();
  expect(screen.queryByText(/No activity for/)).toBeNull();
});

it('navigates commands and failures while protecting typing, modifiers and selections', () => {
  const { container } = render(<SessionView session={session} overview={overview} now={overview.now} disconnected={false}/>);
  const cards = [...container.querySelectorAll<HTMLDetailsElement>('.command')];
  fireEvent.keyDown(window, { key: 'j' }); expect(cards[0]!.querySelector('summary')).toHaveFocus();
  fireEvent.keyDown(window, { key: 'j' }); expect(cards[1]!.querySelector('summary')).toHaveFocus();
  fireEvent.keyDown(window, { key: 'k' }); expect(cards[0]!.querySelector('summary')).toHaveFocus();
  fireEvent.keyDown(window, { key: 'f' });
  expect(container.querySelector('[data-selected="true"] summary')).toHaveTextContent('Failed');
  const active = document.activeElement;
  const range = document.createRange(); range.selectNodeContents(active!);
  window.getSelection()!.removeAllRanges(); window.getSelection()!.addRange(range);
  fireEvent.keyDown(window, { key: 'j' }); expect(document.activeElement).toBe(active);
  window.getSelection()!.removeAllRanges();
  fireEvent.keyDown(window, { key: 'j', ctrlKey: true }); expect(document.activeElement).toBe(active);
  const input = document.createElement('textarea'); container.append(input);
  fireEvent.keyDown(input, { key: 'k' }); expect(document.activeElement).toBe(active);
  const editable = document.createElement('div'); editable.setAttribute('contenteditable', ''); container.append(editable);
  fireEvent.keyDown(editable, { key: 'j' }); expect(document.activeElement).toBe(active);
  expect(screen.getByLabelText('Keyboard shortcuts')).toBeInTheDocument();
});


it('keeps the full session ID in copyable details and uses a sentence when its title is missing', () => {
  const { container } = render(<SessionView session={{ ...session, title: '', sandbox: 'read-only', attempts: [
    { harness: 'codex', model: 'luna', state: 'done', reason: null, tokens: { in: 0, cached: 0, out: 0 }, sandbox: 'read-only' },
  ] }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Untitled session');
  expect(screen.getByRole('banner')).not.toHaveTextContent(session.session_id);
  fireEvent.click(screen.getByRole('button', { name: 'Info' }));
  expect(screen.getByRole('button', { name: 'Copy session ID' })).toBeVisible();
  expect(screen.getByRole('dialog', { name: 'Session information' })).toHaveTextContent(session.session_id);
  expect(screen.getByRole('dialog')).toHaveTextContent('Sandboxread-only');
});

it('opens modal Info without moving the record, suspends shortcuts and returns focus', () => {
  const running = { ...session, state: 'running' as const, answer: '', ended_at: null };
  const { container, rerender } = render(<SessionView session={running}
    overview={overview} now={overview.now} disconnected={false}/>);
  const scroll = container.querySelector<HTMLElement>('.conversation')!;
  scroll.scrollTop = 870; fireEvent.scroll(scroll);
  const info = screen.getByRole('button', { name: 'Info' }); info.focus(); fireEvent.click(info);
  const panel = screen.getByRole('dialog', { name: 'Session information' });
  expect(panel).toHaveAttribute('open'); expect(panel).not.toContainElement(scroll);
  expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus();
  fireEvent.keyDown(window, { key: 'j' });
  expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus();
  rerender(<SessionView session={{ ...running, next: running.next + 1, activity: [...running.activity] }}
    overview={overview} now={overview.now + 2} disconnected={false}/>);
  expect(scroll.scrollTop).toBe(870);
  fireEvent(panel, new Event('close'));
  expect(screen.queryByRole('dialog')).toBeNull(); expect(info).toHaveFocus();
  fireEvent.click(info); fireEvent.click(screen.getByRole('button', { name: 'Close' }));
  expect(info).toHaveFocus();
});

it('keeps secondary analytics in Metrics before the activity reading tail', () => {
  const { container } = render(<SessionView session={session} overview={overview} now={overview.now} disconnected={false}/>);
  const metrics = screen.getByText('Timing and metrics').closest('details')!;
  expect(metrics).not.toHaveAttribute('open');
  expect(metrics).toContainElement(screen.getByRole('heading', { name: 'Turn speed', hidden: true }));
  expect(metrics).toContainElement(container.querySelector('.session-strip'));
  expect(metrics.compareDocumentPosition(screen.getByRole('region', { name: 'Activity story' })) & 4).toBe(4);
});

it('shows a contextual bar without cursor-only counts, and dismisses result recovery when visited', async () => {
  const stop = vi.spyOn(api, 'stop').mockResolvedValue({ survivors: [], uncertain: false });
  const running = { ...session, state: 'running' as const, ended_at: null, answer: '' };
  const { container, rerender } = render(<SessionView session={running}
    overview={overview} now={overview.now} disconnected={false}/>);
  const scroll = container.querySelector<HTMLElement>('.conversation')!;
  expect(container.querySelector('.session-follow')).toBeNull();
  Object.defineProperties(scroll, { scrollHeight: { value: 2000 }, clientHeight: { value: 500 } });
  scroll.scrollTop = 100; fireEvent.scroll(scroll);
  const bar = container.querySelector('.session-follow')!;
  expect(scroll.nextElementSibling).toBe(bar); expect(bar.className).not.toMatch(/absolute|fixed/);
  rerender(<SessionView session={{ ...running, next: running.next + 3 }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(bar).not.toHaveTextContent(/new (records|activity|activities)/);
  expect(screen.getByRole('button', { name: 'Latest' })).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
  fireEvent.click(screen.getByRole('button', { name: 'Stop?' }));
  fireEvent.click(screen.getByRole('button', { name: 'Sending stop…' }));
  await screen.findByText('Stop sent. Waiting for the worker to end.'); expect(stop).toHaveBeenCalledTimes(1);
  rerender(<SessionView session={{ ...running, state: 'stopped', answer: 'Partial work' }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.queryByText(/Waiting for the worker/)).toBeNull();
  expect(screen.getByRole('heading', { name: 'Recorded answer' })).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'View result' })); expect(scroll.scrollTop).toBe(0);
  fireEvent.scroll(scroll);
  expect(screen.queryByRole('button', { name: 'View result' })).toBeNull();
  expect(screen.getByRole('region', { name: 'Terminal outcome' })).toHaveFocus();
  rerender(<SessionView session={{ ...running, state: 'stopped', answer: 'Partial work', next: running.next + 4 }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(container.querySelector('.session-follow')).toBeNull();
});
it('retains process uncertainty after the worker reaches a terminal state', async () => {
  vi.spyOn(api, 'stop').mockResolvedValue({ survivors: [123], uncertain: false });
  const { rerender } = render(<SessionView session={{ ...session, state: 'running' }}
    overview={overview} now={overview.now} disconnected={false}/>);
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
  fireEvent.click(screen.getByRole('button', { name: 'Stop?' }));
  await screen.findByText(/1 process survived: 123/);
  rerender(<SessionView session={{ ...session, state: 'stopped' }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.getByText(/1 process survived: 123/)).toBeVisible();
});

it('shows launcher identity in Info without routing a launcher ID to a worker', () => {
  render(<SessionView session={session} overview={overview} now={overview.now} disconnected={false}/>);
  fireEvent.click(screen.getByRole('button', { name: 'Info' }));
  const panel = screen.getByRole('dialog', { name: 'Session information' });
  expect(panel).toHaveTextContent(session.parent_id!);
  expect(panel).toHaveTextContent(session.host_session_id!);
  expect(within(panel).getByRole('button', { name: 'Copy launcher ID' })).toBeInTheDocument();
  expect(panel.querySelector(`a[href="#/session/${session.parent_id}"]`)).toBeNull();
});

it('requires a separate Stop confirmation, cancels safely, and locks repeated confirmation clicks', async () => {
  let resolve!: (result: { survivors: number[]; uncertain: boolean }) => void;
  const post = vi.spyOn(api, 'stop').mockImplementation(() => new Promise(r => { resolve = r; }));
  render(<SessionView session={{ ...session, state: 'running' }} overview={overview} now={overview.now} disconnected={false}/>);
  const stop = screen.getByRole('button', { name: 'Stop' });
  fireEvent.click(stop); fireEvent.click(stop, { detail: 2 });
  expect(post).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
  expect(screen.queryByRole('button', { name: 'Stop?' })).toBeNull(); expect(post).not.toHaveBeenCalled();
  fireEvent.click(stop);
  const confirm = screen.getByRole('button', { name: 'Stop?' });
  fireEvent.click(confirm); fireEvent.click(confirm);
  expect(post).toHaveBeenCalledOnce();
  resolve({ survivors: [], uncertain: false });
  expect(await screen.findByText('Stop sent. Waiting for the worker to end.')).toBeVisible();
});
it('keeps a remote running session read-only', () => {
  const stop = vi.spyOn(api, 'stop');
  render(<SessionView session={{ ...session, session_id: `pix~${session.session_id}`, read_only: true, state: 'running' }}
    overview={overview} now={overview.now} disconnected={false}/>);
  expect(screen.queryByRole('button', { name: 'Stop' })).not.toBeInTheDocument();
  expect(stop).not.toHaveBeenCalled();
});
