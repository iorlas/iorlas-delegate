import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CommandCard, Copy, History, Issues, Metrics, SafeMarkdown, SessionTree, Timeline, Tokens, TurnChart } from './components';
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
describe('command cards', () => {
  it('opens a failed card with OUTPUT, reason and cut note, not the command repeated in its output', () => {
    const { container } = render(<CommandCard item={{ ...base, cut: true }} offset={90}/>);
    expect(container.querySelector('details')).toHaveAttribute('open');
    expect(container.querySelector('summary')).toHaveTextContent('COMMAND HEADER');
    expect(container.querySelector('pre')).toHaveTextContent('ACTUAL OUTPUT');
    expect(container.querySelector('pre')).not.toHaveTextContent('COMMAND HEADER');
    expect(screen.getByText(/cut ·/)).toBeInTheDocument();
    expect(container.querySelector('summary')).toHaveTextContent('failed');
  });
  it.each(['no_match', 'differs', 'false'] as const)('marks %s as neutral despite exit 1, and keeps it collapsed', reason => {
    const { container } = render(<CommandCard item={{ ...base, reason, x: 1 }} offset={90}/>);
    expect(container.querySelector('details')).not.toHaveAttribute('open');
    expect(container.querySelector('summary')).toHaveTextContent(`${reason} · neutral`);
    expect(container.querySelector('details')).not.toHaveClass('failed');
  });
  it('shows missing output and unknown exit honestly; successful cards are collapsed', () => {
    const { container, rerender } = render(<CommandCard item={{ ...base, o: undefined, x: null, reason: undefined }} offset={90}/>);
    expect(container.querySelector('pre')).toHaveTextContent('no output recorded');
    expect(container.querySelector('summary')).toHaveTextContent('exit unknown');
    rerender(<CommandCard item={{ ...base, reason: 'ok', x: 0 }} offset={90}/>);
    expect(container.querySelector('details')).not.toHaveAttribute('open');
  });
  it('keeps a user-opened card and its focused summary across a poll update', () => {
    const { container, rerender } = render(<CommandCard item={{ ...base, reason: 'ok' }} offset={90}/>);
    const details = container.querySelector('details')!; const summary = container.querySelector('summary')!;
    details.open = true; fireEvent(details, new Event('toggle')); summary.focus();
    rerender(<CommandCard item={{ ...base, reason: 'ok', o: 'new tail' }} offset={90}/>);
    expect(container.querySelector('details')).toBe(details); expect(details.open).toBe(true); expect(summary).toHaveFocus();
  });
});
describe('overview navigation', () => {
  it('links each issue to its session and shows a calm empty state', () => {
    const { rerender } = render(<Issues issues={data.issues}/>);
    expect(screen.getAllByRole('link')[0]).toHaveAttribute('href', `#/session/${data.issues[0].session}`);
    expect(screen.getByText('quiet')).toBeInTheDocument();
    rerender(<Issues issues={[]}/>); expect(screen.getByText('No issues')).toBeInTheDocument();
  });
  it('keeps History collapsed by default and searches title, owner and ID without losing state on polls', () => {
    const { container, rerender } = render(<History rows={data.rows} now={data.now} opened={[]}/>);
    const history = container.querySelector('details')!; expect(history.open).toBe(false);
    history.open = true;
    const search = screen.getByRole('searchbox');
    fireEvent.change(search, { target: { value: 'CSP' } });
    expect(screen.getByRole('link', { name: /Check CSP/ })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Extract token/ })).toBeNull();
    rerender(<History rows={[...data.rows]} now={data.now + 2} opened={[]}/>);
    expect(history.open).toBe(true); expect(search).toHaveValue('CSP');
    fireEvent.change(search, { target: { value: data.rows[6].session_id } });
    expect(screen.getByRole('link', { name: /Validate network/ })).toBeInTheDocument();
    fireEvent.change(search, { target: { value: 'Research notebook' } });
    expect(screen.getByRole('link', { name: /Document the release/ })).toBeInTheDocument();
  });
  it('shows unopened problems with an amber marker until explicitly opened', () => {
    const row = data.rows[4];
    const { rerender } = render(<SessionTree rows={[row]} now={data.now} opened={[]}/>);
    expect(screen.getByLabelText('Unopened problem')).toBeInTheDocument();
    rerender(<SessionTree rows={[row]} now={data.now} opened={[row.session_id]}/>);
    expect(screen.queryByLabelText('Unopened problem')).toBeNull();
  });
  it('uses quota.snapshot used values and no-data speed tiles', () => {
    const { rerender } = render(<Metrics data={data} now={data.now}/>);
    expect(screen.getAllByRole('progressbar')[0]).toHaveAttribute('value', '38');
    expect(screen.getByText('48.2 tokens/s')).toBeInTheDocument();
    expect(screen.getAllByText('no data').length).toBeGreaterThan(0);
    rerender(<Metrics data={{ ...data, quota: null }} now={data.now}/>);
    expect(screen.getByText('no limit data')).toBeInTheDocument();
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
    function Memory() { const { opened } = useOpened(); return <p>{opened.join(',')}</p>; }
    render(<Memory/>);
    localStorage.setItem('delegate.opened', '["abc"]'); fireEvent(window, new StorageEvent('storage', { key: 'delegate.opened' }));
    expect(screen.getByText('abc')).toBeInTheDocument();
  });
  it('copies the full closing answer, including text beyond an old tail cap', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
    const answer = `${session.answer}${'x'.repeat(7000)}END`;
    render(<Copy text={answer} label="Copy answer"/>);
    fireEvent.click(screen.getByRole('button', { name: 'Copy answer' }));
    expect(writeText).toHaveBeenCalledWith(answer);
    expect(await screen.findByText('Copied')).toBeInTheDocument();
  });
});

it('groups attention by kind, names sessions, and expands overflow', () => {
  const issues = ['quiet', 'failing', 'denied', 'crashed', 'expensive', 'limit', 'spawns']
    .map(kind => ({ session: data.rows[0].session_id, kind, text: 'evidence' })) as Overview['issues'];
  issues.push({ ...issues[0], session: data.rows[1].session_id });
  render(<Issues issues={issues} rows={data.rows}/>);
  expect(screen.getByText('quiet x2')).toBeInTheDocument();
  expect(screen.getAllByRole('link')[0]).toHaveTextContent(data.rows[0].title);
  fireEvent.click(screen.getByRole('button', { name: '+2 more' }));
  expect(screen.getByText('spawns')).toBeInTheDocument();
  const summary = screen.getByText('quiet x2').closest('summary')!;
  fireEvent.click(summary);
  expect(screen.getByText(data.rows[1].title)).toHaveAttribute('class', 'issue-title');
});
it('hatches only proven overview tails and labels the state inside solid spans', () => {
  const row = { ...session, state: 'done' as const, started_at: 0, ended_at: 100, last_activity_at: 100 };
  const { container, rerender } = render(<Timeline row={row} from={0} to={100}/>);
  expect(container.querySelector('rect[fill="url(#hatch)"]')).toBeNull();
  expect(container.querySelector('.span-label')).toHaveTextContent('done');
  rerender(<Timeline row={{ ...row, last_activity_at: 80 }} from={0} to={100}/>);
  expect(container.querySelector('rect[fill="url(#hatch)"]')).toHaveAttribute('width', '200');
  rerender(<Timeline row={{ ...row, state: 'running', ended_at: null, last_activity_at: 80 }} from={0} to={100}/>);
  expect(container.querySelector('rect[fill="url(#hatch)"]')).toBeNull();
  expect(container.querySelector('.live-edge')).toBeInTheDocument();
  rerender(<Timeline row={{ ...row, state: 'running', ended_at: null, last_activity_at: 80 }} from={0} to={200}/>);
  expect(container.querySelector('rect[fill="url(#hatch)"]')).toHaveAttribute('width', '600');
});
it('counts measured turns, starts at zero, and draws proportional speed bars', () => {
  const turns = [0, 10, 20, 30].map((at, i) => ({ at, in: 0, cached: 0, out: [0, 100, 200, 400][i] }));
  const { container } = render(<TurnChart session={{ ...session, turns }}/>);
  expect(screen.getByText(/3 measured turns from 4 token events/)).toHaveTextContent('few turns');
  expect(screen.getByText('40.0 tokens/s')).toBeInTheDocument();
  expect(screen.getByText('0')).toBeInTheDocument();
  expect([...container.querySelectorAll('.turn-bar')].map(bar => Number(bar.getAttribute('height')))).toEqual([15, 30, 60]);
  expect(container.querySelector('.turn-bar title')).toHaveTextContent('10.0 tokens/s');
});

it('loads command evidence only when an attention chip is expanded', async () => {
  const { api } = await import('./api');
  const fetch = vi.spyOn(api, 'session').mockResolvedValue(session);
  const { container } = render(<Issues issues={[{ session: session.session_id, kind: 'denied', text: 'Sandbox denial' }]}/>);
  expect(fetch).not.toHaveBeenCalled();
  const detail = container.querySelector('.issue-detail') as HTMLDetailsElement;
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
  expect(container.querySelector('.session-strip > .meta')).toHaveTextContent('6 commands, 2 failed, 3 messages');
  expect(container.querySelectorAll('.failure-block')).toHaveLength(2);
});
it('keeps narrow state labels whole, outside bars, with complete accessible timing', () => {
  const { container } = render(<Timeline row={{ ...session, started_at: 99, ended_at: 100 }} from={0} to={100}/>);
  expect(container.querySelector('.span')).toHaveAttribute('width', '10');
  expect(container.querySelector('.span-label')).toHaveAttribute('data-placement', 'left');
  expect(container.querySelector('.span-label')).toHaveTextContent('done with problems');
  expect(container.querySelector('.span')).toHaveAttribute('aria-label',
    expect.stringMatching(/done with problems · start .* · end .* · duration 1s/));
});
it('shows quiet sidebar status in amber and omits the redundant owner prefix', () => {
  render(<SessionTree rows={[{ ...session, state: 'running', started_at: data.now - 180, last_activity_at: data.now - 120 }]}
    now={data.now} opened={[]} compact/>);
  expect(screen.getByText('quiet 2m')).toHaveClass('warn');
  expect(screen.getByText(/Console release/).closest('summary')).not.toHaveTextContent('Orchestrator ·');
});

it('keeps an unclassified nonzero exit unknown and follows typed reasons over exit status', () => {
  const { container, rerender } = render(<CommandCard item={{ ...base, reason: undefined, x: 2 }} offset={90}/>);
  expect(container.querySelector('details')).not.toHaveClass('failed');
  expect(container.querySelector('details')).not.toHaveAttribute('open');
  expect(container.querySelector('summary')).toHaveTextContent('unknown');
  rerender(<CommandCard item={{ ...base, reason: 'ok', x: 2 }} offset={90}/>);
  expect(container.querySelector('details')).not.toHaveClass('failed');
  rerender(<CommandCard item={{ ...base, reason: 'denied', x: 0 }} offset={90}/>);
  expect(container.querySelector('details')).toHaveClass('failed');
});
it.each([
  [null, 'unknown token usage'],
  [{ in: null, cached: null, out: null }, 'unknown in (unknown cached) / unknown out'],
  [{ in: 100, cached: null, out: 0 }, '100 in (unknown cached) / 0 out'],
  [{ in: null, cached: 0, out: 12 }, 'unknown in (unknown cached) / 12 out'],
  [{ in: 0, cached: 0, out: 0 }, '0 in (unknown cached) / 0 out'],
  [{ in: 100, cached: 0, out: 12 }, '100 in (0% cached) / 12 out'],
])('renders observed usage without filling missing fields with zeros: %j', (tokens, expected) => {
  const { container } = render(<Tokens row={{ ...session, tokens }}/>);
  expect(container).toHaveTextContent(expected);
});
it.each([NaN, Infinity, -1])('omits invalid overview speed %s', tokens_per_s => {
  const { container } = render(<Metrics data={{ ...data, speed: [{
    model: 'invalid-speed', harness: 'codex', tokens_per_s, turns: 4, window_days: 7,
  }] }} now={data.now}/>);
  const tile = [...container.querySelectorAll('.speed-tile')].find(tile => tile.textContent?.includes('invalid-speed'))!;
  expect(tile).toHaveTextContent('no data');
  expect(tile).toHaveTextContent('0 turns');
});

it('shows a quiet history omission note only when older sessions were omitted', () => {
  const { rerender } = render(<History rows={data.rows} now={data.now} opened={[]} omitted={7}/>);
  expect(screen.getByText('7 older sessions not shown')).toHaveClass('muted');
  rerender(<History rows={data.rows} now={data.now} opened={[]} omitted={0}/>);
  expect(screen.queryByText(/older sessions not shown/)).toBeNull();
});
