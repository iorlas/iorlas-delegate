import { conversations } from './model';
import { reasonLabel } from './humanize';
import { CopyButton } from './ui/CopyButton';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import {
  CommandRow, History, Issues, SessionRow, Metrics, QuotaLimits, SafeMarkdown, ConversationGroups, Swimlanes, Timeline, Tokens, TurnChart,
} from './components';
import { markOpened, readOpened, useOpened } from './storage';
import overviewFixture from '../fixtures/overview.json';
import sessionFixture from '../fixtures/session.json';
import type { Activity, Overview, Session } from './types';
const data = overviewFixture as Overview, session = sessionFixture as Session;
const base: Activity = { n: 0, k: 'command', s: 'finished', at: 100, t: 'COMMAND HEADER', x: 2, reason: 'failed', o: 'ACTUAL OUTPUT' };
describe('inert Markdown', () => {
  it('renders hostile HTML as text, creates no script or image elements, and omits Markdown images', () => {
    const hostile = '<script>alert(1)</script>\n\n<img src=x onerror="alert(2)">\n\n'
      + '![secret](https://example.com/pixel)\n\n[unsafe](javascript:alert(1))';
    const { container } = render(<SafeMarkdown text={hostile}/>);
    expect(container.textContent).toContain('<script>alert(1)</script>');
    expect(container.textContent).toContain('<img src=x onerror="alert(2)">');
    expect(container.querySelector('script, img, [onerror]')).toBeNull();
    expect(container.querySelector('a')?.getAttribute('href')).not.toMatch(/^javascript:/);
  });
  it('renders GFM tables and external links safely', () => {
    const { container } = render(<SafeMarkdown text={'| A | B |\n| - | - |\n| yes | good |\n\n[Evidence](https://example.com)'}/>);
    expect(container.querySelector('table')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Evidence' })).toHaveAttribute('rel', 'noopener noreferrer');
    expect(screen.getByRole('link', { name: 'Evidence' })).toHaveAttribute('target', '_blank');
  });
});
describe('command rows', () => {
  it('opens a failed card with OUTPUT, reason and cut note, not the command repeated in its output', () => {
    const { container } = render(<CommandRow item={{ ...base, cut: true }} offset={90}/>);
    expect(container.querySelector('details')).toHaveAttribute('open');
    expect(container.querySelector('summary')).toHaveTextContent('COMMAND HEADER');
    expect(container.querySelector('pre')).toHaveTextContent('ACTUAL OUTPUT');
    expect(container.querySelector('pre')).not.toHaveTextContent('COMMAND HEADER');
    expect(screen.getByText(/Only the last 1,500/)).toBeInTheDocument();
    expect(screen.getByLabelText(/did not succeed/)).toBeInTheDocument();
  });
  it.each(['no_match', 'differs', 'false'] as const)('marks %s as neutral despite exit 1, and keeps it collapsed', reason => {
    const { container } = render(<CommandRow item={{ ...base, reason, x: 1 }} offset={90}/>);
    expect(container.querySelector('details')).not.toHaveAttribute('open');
    expect(screen.getByLabelText(reasonLabel(reason))).toBeInTheDocument();
    expect(screen.queryByText('Failed')).toBeNull();
  });
  it('shows missing output and unknown exit honestly; successful cards are collapsed', () => {
    const { container, rerender } = render(<CommandRow item={{ ...base, o: undefined, x: null, reason: undefined }} offset={90}/>);
    expect(container.querySelector('pre')).toHaveTextContent('No output was recorded.');
    expect(screen.getByText('exit unknown')).toBeInTheDocument();
    rerender(<CommandRow item={{ ...base, reason: 'ok', x: 0 }} offset={90}/>);
    expect(screen.queryByText('Failed')).toBeNull();
  });
  it('keeps a user-opened card and its focused summary across a poll update', () => {
    const { container, rerender } = render(<CommandRow item={{ ...base, reason: 'ok' }} offset={90}/>);
    const details = container.querySelector('details')!; const summary = container.querySelector('summary')!;
    details.open = true; fireEvent(details, new Event('toggle')); summary.focus();
    rerender(<CommandRow item={{ ...base, reason: 'ok', o: 'new tail' }} offset={90}/>);
    expect(container.querySelector('details')).toBe(details); expect(details.open).toBe(true); expect(summary).toHaveFocus();
  });
});
describe('overview navigation', () => {
  it('attaches issues beneath the affected worker and keeps its session link', () => {
    const row = data.rows[1]!;
    const { container } = render(<SessionRow row={row} now={data.now} opened={[]} issues={data.issues}/>);
    expect(screen.getByRole('link')).toHaveAttribute('href', `#/session/${row.session_id}`);
    expect(container).toHaveTextContent(reasonLabel('quiet'));
    expect(container).not.toHaveTextContent(reasonLabel('expensive'));
  });
  it('searches History by title, owner and ID without losing state on polls', () => {
    const { container, rerender } = render(<History rows={data.rows} now={data.now} opened={[]}/>);
    const search = screen.getByRole('searchbox');
    fireEvent.change(search, { target: { value: 'CSP' } });
    expect(screen.getByRole('link', { name: /Check CSP/ })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Extract token/ })).toBeNull();
    rerender(<History rows={[...data.rows]} now={data.now + 2} opened={[]}/>);
    expect(search).toHaveValue('CSP');
    fireEvent.change(search, { target: { value: data.rows[6]!.session_id } });
    expect(screen.getByRole('link', { name: /Validate network/ })).toBeInTheDocument();
    fireEvent.change(search, { target: { value: 'research' } });
    expect(screen.getByRole('link', { name: /Document the release/ })).toBeInTheDocument();
  });
  it('shows unopened problems with an amber marker until explicitly opened', () => {
    const row = data.rows[4]!;
    const { rerender } = render(<ConversationGroups rows={[row]} now={data.now} opened={[]}/>);
    expect(screen.getByLabelText('Unopened problem')).toBeInTheDocument();
    rerender(<ConversationGroups rows={[row]} now={data.now} opened={[row.session_id]}/>);
    expect(screen.queryByLabelText('Unopened problem')).toBeNull();
  });
  it('keeps measured speed and unavailable models together', () => {
    const { rerender } = render(<Metrics data={data} now={data.now}/>);
    expect(screen.getByText('48 tokens/s median')).toBeInTheDocument();
    expect(screen.getAllByText(/no data/).length).toBeGreaterThan(0);

  });
});
describe('opened memory and copying', () => {
  it('persists only explicit opens and survives malformed or unavailable storage', () => {
    localStorage.setItem('delegate.opened', 'bad json'); expect(readOpened()).toEqual([]);
    markOpened('abc'); markOpened('abc'); expect(readOpened()).toEqual(['abc']);
    localStorage.setItem('delegate.opened', '{}'); expect(readOpened()).toEqual([]);
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked'); });
    expect(markOpened('xyz')).toEqual(['xyz']); spy.mockRestore();
  });
  it('responds to cross-tab storage changes', () => {
// biome-ignore lint/correctness/noComponentHookFactories: Test-local component fixture.
    function Memory() { const { opened } = useOpened(); return <p>{opened.join(',')}</p>; }
    render(<Memory/>);
    localStorage.setItem('delegate.opened', '["abc"]'); fireEvent(window, new StorageEvent('storage', { key: 'delegate.opened' }));
    expect(screen.getByText('abc')).toBeInTheDocument();
  });
  it('copies the full closing answer, including text beyond an old tail cap', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
    const answer = `${session.answer}${'x'.repeat(7000)}END`;
    render(<CopyButton text={answer} label="Copy answer"/>);
    fireEvent.click(screen.getByRole('button', { name: 'Copy answer' }));
    expect(writeText).toHaveBeenCalledWith(answer);
    expect(await screen.findByText('Copied')).toBeInTheDocument();
  });
});

it('keeps all recorded reasons inline without changing the session outcome', () => {
  const row = { ...data.rows[0]!, state: 'running' as const };
  const issues = ['denied', 'crashed', 'failing', 'quiet', 'expensive'].map(kind => ({
    session: row.session_id, kind, text: `${kind} evidence`,
  })) as Overview['issues'];
  const { container } = render(<SessionRow row={row} now={data.now} opened={[]} issues={issues}/>);
  for (const issue of issues.filter(i => i.kind !== 'expensive')) expect(container).toHaveTextContent(reasonLabel(issue.kind));
  expect(screen.getByText('High input usage')).toHaveAttribute('title', reasonLabel('expensive'));
  expect(screen.getByText('Working')).toBeInTheDocument();
  expect(screen.queryByText('Failed')).toBeNull();
});
it('hatches only proven overview tails and labels the state inside solid spans', () => {
  const row = { ...session, state: 'done' as const, started_at: 0, ended_at: 100, last_activity_at: 100 };
  const { container, rerender } = render(<Timeline row={row} from={0} to={100}/>);
  expect(container.querySelector('rect[fill="url(#hatch)"]')).toBeNull();
  expect(container.querySelector('.span-label')).toHaveTextContent('Finished');
  rerender(<Timeline row={{ ...row, last_activity_at: 80 }} from={0} to={100}/>);
  expect(container.querySelector('rect[fill="url(#hatch)"]')).toHaveAttribute('width', '200');
  rerender(<Timeline row={{ ...row, state: 'running', ended_at: null, last_activity_at: 80 }} from={0} to={100}/>);
  expect(container.querySelector('rect[fill="url(#hatch)"]')).toBeNull();
  expect(container.querySelector('.live-edge')).toBeInTheDocument();
  rerender(<Timeline row={{ ...row, state: 'running', ended_at: null, last_activity_at: 80 }} from={0} to={200}/>);
  expect(container.querySelector('rect[fill="url(#hatch)"]')).toHaveAttribute('width', '600');
});
it('counts measured turns, starts at zero, and draws proportional speed bars', () => {
  const turns = [0, 10, 20, 30].map((at, i) => (
    { at, model: "", duration: i ? 10 : null, usage_incomplete: false, in: 0, cached: 0, out: [0, 100, 200, 400][i]! }
  ));
  const { container } = render(<TurnChart session={{ ...session, turns }}/>);
  expect(screen.getByText(/3 measured turns from 4 token events/)).toHaveTextContent('few turns');
  expect(screen.getByText('40 tokens/s')).toBeInTheDocument();
  expect(screen.getByText('0')).toBeInTheDocument();
  expect([...container.querySelectorAll('.turn-bar')].map(bar => Number(bar.getAttribute('height')))).toEqual([15, 30, 60]);
  expect(container.querySelector('.turn-bar title')).toHaveTextContent('10 tokens/s');
});

it('loads command evidence only when an attention chip is expanded', async () => {
  const { api } = await import('./api');
  const fetch = vi.spyOn(api, 'session').mockResolvedValue(session);
  const { container } = render(<Issues issues={[{ session: session.session_id, kind: 'denied', text: 'Sandbox denial' }]}/>);
  expect(fetch).not.toHaveBeenCalled();
  const detail = screen.getByText(reasonLabel('denied')).closest('details') as HTMLDetailsElement;
  detail.open = true; fireEvent(detail, new Event('toggle'));
  expect(await screen.findByText(/Network access denied by sandbox/)).toHaveTextContent('curl https://example.invalid');
  expect(fetch).toHaveBeenCalledTimes(1);
  fetch.mockRestore();
});
it('renders zero-duration commands as visible blocks and counts the actual evidence', async () => {
  const { SessionStrip } = await import('./components');
  const { container } = render(<SessionStrip session={session} now={data.now} onCommand={() => {}}/>);
  expect(container.querySelectorAll('.command-block')).toHaveLength(6);
  expect(container.querySelectorAll('.message-tick')).toHaveLength(3);
  expect([...container.querySelectorAll('.command-block')].every(rect => Number(rect.getAttribute('width')) >= 4)).toBe(true);
  expect(screen.getByRole('region', { name: 'Session strip' })).toHaveTextContent('6 commands, 2 failed, 3 messages');
  expect(container.querySelectorAll('.failure-block')).toHaveLength(2);
});
it('keeps narrow state labels whole, outside bars, with complete accessible timing', () => {
  const { container } = render(<Timeline row={{ ...session, started_at: 99, ended_at: 100 }} from={0} to={100}/>);
  expect(container.querySelector('.span')).toHaveAttribute('width', '10');
  expect(container.querySelector('.span-label')).toHaveAttribute('data-placement', 'left');
  expect(container.querySelector('.span-label')).toHaveTextContent('Finished with notes');
  expect(container.querySelector('.span')).toHaveAttribute('aria-label',
    expect.stringMatching(/Finished with notes · start .* · end .* · duration 1 sec/));
});
it('keeps silence and model evidence in the unified worker row', () => {
  render(<ConversationGroups rows={[{ ...session, state: 'running', started_at: data.now - 180, last_activity_at: data.now - 120 }]}
    now={data.now} opened={[]}/>);
  expect(screen.getByText('No activity for 2 min')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: /Working/ })).toBeVisible();
});

it('keeps an unclassified nonzero exit unknown and follows typed reasons over exit status', () => {
  const { container, rerender } = render(<CommandRow item={{ ...base, reason: undefined, x: 2 }} offset={90}/>);
  expect(container.querySelector('details')).not.toHaveAttribute('open');
  expect(screen.getByLabelText('No outcome was recorded.')).toBeInTheDocument();
  rerender(<CommandRow item={{ ...base, reason: 'ok', x: 2 }} offset={90}/>);
  expect(container.querySelector('details')).not.toHaveAttribute('open');
  rerender(<CommandRow item={{ ...base, reason: 'denied', x: 0 }} offset={90}/>);
  expect(container.querySelector('details')).toHaveAttribute('open');
  expect(screen.getByLabelText(reasonLabel('denied'))).toHaveTextContent('Failed');
});
it.each([
  [null, 'unknown token usage'],
  [{ in: null, cached: null, out: null }, 'unknown input (unknown cached) / unknown output'],
  [{ in: 100, cached: null, out: 0 }, '100 input (unknown cached) / 0 output'],
  [{ in: null, cached: 0, out: 12 }, 'unknown input (unknown cached) / 12 output'],
  [{ in: 0, cached: 0, out: 0 }, '0 input (0% cached) / 0 output'],
  [{ in: 100, cached: 0, out: 12 }, '100 input (0% cached) / 12 output'],
])('renders observed usage without filling missing fields with zeros: %j', (tokens, expected) => {
  const { container } = render(<Tokens row={{ ...session, tokens }}/>);
  expect(container).toHaveTextContent(expected);
});
it.each([NaN, Infinity, -1])('omits invalid overview speed %s', tokens_per_s => {
  const { container } = render(<Metrics data={{ ...data, speed: [{
    model: 'invalid-speed', harness: 'codex', tokens_per_s, turns: 4, window_days: 7,
  }] }} now={data.now}/>);
  expect(screen.queryByText(/tokens\/s median/)).not.toBeInTheDocument();
  expect(screen.getByText('invalid-speed · Codex').parentElement).toHaveTextContent('invalid-speed · Codex · no data');
});

it('shows a quiet history omission note only when older sessions were omitted', () => {
  const { rerender } = render(<History rows={data.rows} now={data.now} opened={[]} omitted={7}/>);
  expect(screen.getByText('7 older sessions not shown')).toBeInTheDocument();
  rerender(<History rows={data.rows} now={data.now} opened={[]} omitted={0}/>);
  expect(screen.queryByText(/older sessions not shown/)).toBeNull();
});

it('shows quota headroom, observation age and readable per-window resets', () => {
  const quota = { codex: { at: data.now - 60, reached: null, windows: [
    { label: 'Short', used: 6, resets_at: data.now + 7200 },
    { label: 'Weekly', used: 85, resets_at: data.now + 6 * 86400 + 20 * 3600 },
  ] } };
  const { container } = render(<QuotaLimits quota={quota} now={data.now}/>);
  expect(screen.getByText('94% remaining')).toBeInTheDocument();
  expect(screen.getByText('15% remaining')).toBeInTheDocument();
  expect(screen.getByText((_, el) => el?.textContent === 'observed 1 min ago' && el.children.length === 1)).toBeInTheDocument();
  expect(screen.getByText('resets in 6d 20h')).toHaveAttribute('datetime');
  expect(screen.getByText('resets in 2h')).toHaveAttribute('title');
  expect(screen.queryByRole('group', { name: /quota low/ })).toHaveTextContent('Weekly');
  expect(screen.queryByRole('group', { name: /quota (stale|unknown)/ })).toBeNull();
});
it('distinguishes stale and missing quota evidence from low headroom, including passed resets', () => {
  const { container, rerender } = render(<QuotaLimits quota={{ codex: {
    at: data.now - 300, reached: null, windows: [{ label: 'Weekly', used: 85, resets_at: data.now + 86400 }],
  } }} now={data.now}/>);
  expect(screen.getByRole('group', { name: /quota stale/ })).toHaveTextContent('Stale');
  expect(screen.getByText('5 min ago')).toHaveAttribute('datetime');
  expect(screen.queryByRole('group', { name: /quota low/ })).toBeNull();
  rerender(<QuotaLimits quota={{ codex: { at: data.now, reached: null, windows: [
    { label: 'Passed', used: 6, resets_at: data.now - 1 },
    { label: 'Missing', used: NaN, resets_at: null },
    { label: 'Zero', used: 0, resets_at: data.now + 60 },
  ] } }} now={data.now}/>);
  expect(screen.getByRole('group', { name: /quota stale/ })).toHaveTextContent('Reset time passed; awaiting observation');
  expect(screen.getByRole('group', { name: /quota unknown/ })).toHaveTextContent('remaining unknown');
  expect(within(screen.getByRole('group', { name: /quota unknown/ })).queryByRole('progressbar')).toBeNull();
  expect(screen.getByText('100% remaining')).toBeInTheDocument();
  expect(screen.getByText('Reset time unknown')).toBeInTheDocument();
  rerender(<QuotaLimits quota={{}} now={data.now}/>);
  expect(screen.getByText('Limit data is unavailable.')).toBeInTheDocument();
});
it('shows measured median speed with its sample count and actual observation window', () => {
  const { container, rerender } = render(<Metrics data={{ ...data, speed: [
    { harness: 'codex', model: 'sampled', tokens_per_s: 12.5, turns: 1, window_days: 3 },
    { harness: 'codex', model: 'empty', tokens_per_s: 0, turns: 0, window_days: 7 },
  ] }} now={data.now}/>);
  expect(screen.getByText('13 tokens/s median').parentElement).toHaveAttribute('title', 'sampled · codex: 12.5 tokens/s');
  expect(screen.getByText('1 turn · last 3 days')).toBeInTheDocument();
  expect(screen.getAllByText(/tokens\/s median/)).toHaveLength(1);
  expect(screen.queryByText('0.0 tokens/s median')).toBeNull();
  rerender(<Metrics data={{ ...data, speed: [] }} now={data.now}/>);
  expect(screen.getAllByText(/no data/).length).toBeGreaterThan(0);
});

it('groups by full launcher identity, chooses the newest name and preserves collapse across polls', () => {
  const root = { ...session, session_id: 'root', parent_id: 'abcdef001', owner: 'Before', state: 'running' as const, problems: [] };
  const renamed = { ...root, session_id: 'renamed', owner: 'After', created_at: root.created_at + 1 };
  const other = { ...renamed, session_id: 'other', parent_id: 'abcdef002' };
  const outcome = { ...root, session_id: 'outcome', state: 'failed' as const };
  const rows = [root, renamed, other, outcome];
  const { rerender } = render(<ConversationGroups rows={rows} now={data.now} opened={[]}/>);
  const groups = screen.getAllByRole('group', { name: /^Conversation/ }) as HTMLDetailsElement[];
  expect(groups).toHaveLength(2);
  expect(groups[0]!.querySelector('summary')).toHaveTextContent('ClaudeAfterabcdef0012 live workers · 1 exception');
  expect(within(groups[0]!).queryAllByRole('link')).toHaveLength(3);
  groups[0]!.open = false; fireEvent(groups[0]!, new Event('toggle'));
  rerender(<ConversationGroups rows={[...rows].reverse()} now={data.now + 2} opened={[]}/>);
  expect(screen.getAllByRole('group', { name: /^Conversation/ })[0]!).toBe(groups[0]!);
  expect(groups[0]!.open).toBe(false);
  expect(within(groups[0]!).queryAllByRole('link')).toHaveLength(0);
});
it('keeps terminal notes and model evidence in the shared row', () => {
  render(<ConversationGroups rows={[session]} now={data.now} opened={[]}/>);
  expect(screen.getByRole('link')).toHaveTextContent('Finished with notes');
  expect(screen.getByRole('link')).toHaveTextContent('Claude');
  expect(screen.getByRole('link')).toHaveTextContent(session.problems[0]!);
});

it('separates metadata from command text and copies the exact command and durable link', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
  const { container } = render(<CommandRow item={{ ...base, d: 1200, reason: 'no_match', x: 1 }}
    offset={90} sessionId={session.session_id}/>);
  const card = container.querySelector('details')!;
  card.open = true; fireEvent(card, new Event('toggle'));
  expect(container.querySelector('summary > code')).toHaveTextContent('COMMAND HEADER');
  const meta = container.querySelector('.command > div')!;
  expect(container.querySelector('summary')).toHaveTextContent('1 sec'); expect(meta).toHaveTextContent('exit 1 (neutral)');
  expect(meta).toHaveTextContent('13 recorded characters');
  fireEvent.click(screen.getByRole('button', { name: 'Copy command' }));
  expect(writeText).toHaveBeenLastCalledWith(base.t);
  await screen.findByText('Copied');
  fireEvent.click(screen.getByRole('button', { name: 'Copy link' }));
  expect(writeText).toHaveBeenLastCalledWith(`${location.href.split('#')[0]!}#/session/${session.session_id}?cmd=0`);
});
it('bounds a long output preview and exposes only the recorded full tail on demand', () => {
  const output = Array.from({ length: 40 }, (_, i) => `line ${i} with evidence`).join('\n');
  const { container, rerender } = render(<CommandRow item={{ ...base, o: output }} offset={90}/>);
  expect(container.querySelector('pre')!.textContent!.length).toBeLessThanOrEqual(600);
  expect(container.querySelector('pre')).not.toHaveTextContent('line 0 with evidence');
  fireEvent.click(screen.getByRole('button', { name: 'Show full tail' }));
  expect(container.querySelector('pre')!.textContent).toBe(output);
  fireEvent.click(screen.getByRole('button', { name: 'Show less tail' }));
  expect(container.querySelector('pre')!.textContent!.length).toBeLessThanOrEqual(600);
  rerender(<CommandRow item={{ ...base, o: 'x'.repeat(10000) }} offset={90}/>);
  fireEvent.click(screen.getByRole('button', { name: 'Show full tail' }));
  expect(container.querySelector('pre')!.textContent).toHaveLength(1500);
  expect(screen.getByText(/Display limited/)).toBeInTheDocument();
});
it('renders recognizable recorded diffs with signs and a plain text fallback', () => {
  const output = '--- a/file\n+++ b/file\n@@ -1 +1 @@\n-old <script>\n+new <img>';
  const { container, rerender } = render(<CommandRow item={{ ...base, o: output, cut: true }} offset={90}/>);
  expect(screen.getByText('+++ b/file')).toBeInTheDocument();
  expect(screen.getByText('--- a/file')).toBeInTheDocument();
  expect(container.querySelector('script, img')).toBeNull();
  expect(screen.getByText(/partial evidence/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Plain text' }));
  expect(container.querySelector('pre')!.textContent).toBe(output);
  expect(screen.queryByLabelText('Recorded diff tail')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Diff view' }));
  expect(screen.queryByLabelText('Recorded diff tail')).toBeInTheDocument();
  rerender(<CommandRow item={{ ...base, o: '+a partial fragment\n-not a recognizable diff' }} offset={90}/>);
  expect(screen.queryByLabelText('Recorded diff tail')).toBeNull();
  expect(screen.queryByRole('button', { name: 'Plain text' })).toBeNull();
});

it('distinguishes empty recorded output from missing output without a full-tail toggle', () => {
  const { container, rerender } = render(<CommandRow item={{ ...base, o: '' }} offset={90}/>);
  expect(container.querySelector('pre')).toHaveTextContent('The command produced no output.');
  expect(screen.getByText('0 recorded characters')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Show full tail' })).toBeNull();
  rerender(<CommandRow item={{ ...base, o: undefined }} offset={90}/>);
  expect(container.querySelector('pre')).toHaveTextContent('No output was recorded.');
  expect(screen.getByText('size unrecorded')).toBeInTheDocument();
});

it('keeps unidentified launchers and worker-like scope IDs without inventing ancestry', () => {
  const rows = [
    { ...session, session_id: 'a', parent_id: 'b' }, { ...session, session_id: 'b', parent_id: 'a' },
    { ...session, session_id: 'c', parent_id: null }, { ...session, session_id: 'd', parent_id: 'unscoped' },
  ];
  const { container } = render(<ConversationGroups rows={rows} now={data.now} opened={[]}/>);
  expect(screen.getAllByRole('group', { name: /^Conversation/ })).toHaveLength(3);
  expect(screen.getAllByRole('link')).toHaveLength(4);
  expect(screen.getByText('Unidentified launcher')).toBeInTheDocument();
  expect(container.querySelector('ul ul')).toBeNull();
});
it('suppresses repeated model requests and zero summaries while retaining partial usage and exceptions', () => {
  const row = { ...session, actual_model: 'sample-model', requested: 'sample-model', state: 'done' as const,
    problems: [], commands: { total: 3, failed: 0 }, tokens: { in: 1200, cached: null, out: null } };
  const { rerender } = render(<ConversationGroups rows={[row]} now={data.now} opened={[]}/>);
  const link = screen.getByRole('link');
  expect(link).toHaveTextContent('≥1.2k tokens');
  expect(link).not.toHaveTextContent('asked');
  expect(screen.queryByText(/0 running|0 with problems|0 failed/)).toBeNull();
  rerender(<ConversationGroups rows={[{ ...row, requested: 'different-model', tokens: null }]} now={data.now} opened={[]}/>);
  expect(screen.getByText('sample-model · Claude')).toHaveAttribute('title', expect.stringContaining('asked different-model'));
  expect(link).toHaveTextContent('unknown token usage');
});

it('shows one state label per shared-clock lane, including opened command evidence', () => {
  const row = { ...session, state: 'running' as const, ended_at: null };
  const { rerender } = render(<Swimlanes rows={[row]} now={data.now}/>);
  expect(screen.getAllByText('Working')).toHaveLength(1);
  rerender(<Swimlanes rows={[row]} now={data.now} session={{ ...row, activity: session.activity }}/>);
  expect(screen.getAllByText('Working')).toHaveLength(1);
  expect(screen.getAllByRole('link', { name: /Go to command/ })).not.toHaveLength(0);
});

it('filters History outcomes, distinguishes no matches and clears both filters', () => {
  const { rerender } = render(<History rows={data.rows} now={data.now} opened={[]}/>);
  fireEvent.click(screen.getByRole('button', { name: 'Stopped' }));
  expect(screen.getByRole('link', { name: /Explore alternative/ })).toBeInTheDocument();
  expect(screen.queryByRole('link', { name: /Extract token/ })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Finished' }));
  expect(screen.getByRole('link', { name: /Extract token/ })).toBeInTheDocument();
  expect(screen.getByRole('link', { name: /Check CSP/ })).toBeInTheDocument();
  expect(screen.queryByRole('link', { name: /Validate network/ })).toBeNull();
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'no such worker' } });
  expect(screen.getByText('No sessions match your search.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
  expect(screen.getByRole('searchbox')).toHaveValue('');
  expect(screen.getByRole('button', { name: 'All' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByRole('link', { name: /Validate network/ })).toBeInTheDocument();
  rerender(<History rows={[]} now={data.now} opened={[]} omitted={12}/>);
  expect(screen.getByText('No history in the last 30 days.')).toBeInTheDocument();
  expect(screen.getByText('12 older sessions not shown')).toBeInTheDocument();
});

it('keeps contiguous command rows and requires a typed reason for a success check', () => {
  const { container, rerender } = render(<><CommandRow item={{ ...base, reason: undefined, x: 0 }} offset={90}/>
    <CommandRow item={{ ...base, n: 1, reason: 'ok', x: 2 }} offset={90}/></>);
  const rows = container.querySelectorAll('.command');
  expect(rows[0]!.nextElementSibling).toBe(rows[1]);
  expect(rows[0]!.querySelector('summary')).toHaveTextContent('Unknown');
  expect(rows[0]!.querySelector('summary')).not.toHaveTextContent('✓');
  expect(rows[1]!.querySelector('summary')).toHaveTextContent('✓');
  rerender(<CommandRow item={base} offset={90}/>);
  const row = container.querySelector('details')!; row.open = false; fireEvent(row, new Event('toggle'));
  rerender(<CommandRow item={{ ...base, o: 'updated evidence' }} offset={90}/>);
  expect(row).not.toHaveAttribute('open');
});

it('labels overview failures as counts without suggesting a failure timestamp', () => {
  const { container } = render(<Timeline row={{ ...session, commands: { total: 6, failed: 2 } }}
    from={session.started_at!} to={data.now}/>);
  const count = container.querySelector('.failure-pin');
  expect(count).toHaveTextContent('2 failed commands');
  expect(count).toHaveTextContent('Exact failure times unavailable in overview');
  expect(count).not.toHaveTextContent('▼');
});

it('selects names deterministically and removes only the generated fallback ID suffix', () => {
  const first = { ...session, session_id: 'a', parent_id: '12345678-aaa', owner: 'First' };
  const second = { ...first, session_id: 'b', owner: 'Second' };
  const unnamed = { ...first, session_id: 'c', owner: null, created_at: first.created_at + 1 };
  expect(conversations([second, unnamed, first])[0]!.label).toBe('First');
  const fallback = { ...first, owner: null, owner_label: 'Claude · project · 123456' };
  expect(conversations([fallback])[0]!).toMatchObject({ label: 'Claude · project', short: '12345678' });
});
