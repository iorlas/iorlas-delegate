import { styles } from './styles';
import { duration } from './humanize';
import { attention, conversations, compactTime, live, recent } from './model';
import { Meter } from './ui/Meter';
import { useEffect, useRef, useState } from 'react';
import { History, ConversationGroups, SessionRow as WorkerRow, WorkerColumns, TimelineDefinitions } from './components';
import { api } from './api';
import { useClock, useConsoleData } from './polling';
import { useOpened, useSaved } from './storage';
import { SessionView } from './SessionView';
import { Spend } from './Spend';
import type { Overview, SessionRow } from './types';
import { useTabState, useFleetNotifications } from './watchSignals';
import { WatchView } from './WatchView';
function route() {
  const hash = location.hash;
  if (hash === '#/ledger') {
    location.replace('#/spend');
    return { view: 'spend' };
  }
  if (hash === '#/history') return { view: 'history' };
  if (hash === '#/spend') return { view: 'spend' };
  if (hash.startsWith('#/session/') || hash.startsWith('#/watch/')) {
    const view = hash.startsWith('#/watch/') ? 'watch' : 'session';
    try {
      const [id, query] = hash.slice(view === 'watch' ? 8 : 10).split('?');
      return { view, id: decodeURIComponent(id!), cmd: new URLSearchParams(query).get('cmd') ?? undefined };
    }
    catch { return { view, id: 'invalid' }; }
  }
  // Preserve existing links shared by the delegate tools.
  if (/^#[a-f0-9]{32}$/i.test(hash)) return { view: 'session', id: hash.slice(1) };
  return { view: 'overview' };
}
function useTheme() {
  const [theme, setTheme] = useSaved('theme', 'system');
  useEffect(() => {
    const media = window.matchMedia?.('(prefers-color-scheme: dark)');
    const apply = () => { document.documentElement.dataset.theme =
      theme === 'system' ? (media?.matches ? 'dark' : 'light') : theme; };
    apply();
    media?.addEventListener('change', apply);
    return () => media?.removeEventListener('change', apply);
  }, [theme]);
  return { theme, setTheme };
}
function Preference({ label, value, options, change }: {
  label: string; value: string; options: string[]; change: (value: string) => void;
}) {
  return <label className="mb-2 flex items-center justify-between gap-2 text-xs">{label}
    <select value={value} onChange={event => change(event.target.value)}>{options.map(option =>
      <option key={option} value={option}>{option[0]!.toUpperCase() + option.slice(1)}</option>)}</select>
  </label>;
}
function Navigation({ view }: { view: string }) {
  return <nav aria-label="Console" className="destinations flex h-full items-stretch gap-6">
    {['Overview', 'History', 'Spend'].map(name => <a key={name} href={name === 'Overview' ? '#/' : `#/${name.toLowerCase()}`}
      aria-current={view === name.toLowerCase() ? 'page' : undefined}>{name}</a>)}
  </nav>;
}
export function OverviewPage({ data, running, now, opened, disconnected = false, clear }: {
  data: Overview; running: SessionRow[]; now: number; opened: string[]; disconnected?: boolean; clear?: (ids: string[]) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const rows = data.rows.filter(row => live(row) || recent(row, now) || now - row.created_at <= 7 * 86400);
  const need = rows.filter(row => attention(row, now, data.issues, opened).review)
    .sort((a, b) => attention(a, now, data.issues).tier - attention(b, now, data.issues).tier
      || b.created_at - a.created_at || a.session_id.localeCompare(b.session_id));
  const fresh = rows.filter(row => recent(row, now) && !opened.includes(row.session_id)).length;
  const names = new Map(conversations(data.rows).flatMap(g => g.workers.map(row => [row.session_id, g.label] as const)));
  return <div className={`${styles.page} grid grid-cols-1 gap-6`}>
    <header className="flex flex-wrap items-center gap-2 text-sm">
      <strong>{running.length} running</strong> · <strong className={need.length ? 'text-warning' : ''}>
        {need.length} need you</strong> · <span>{fresh} new</span>
    </header>
    <WorkerColumns/>
    {need.length > 0 && <section className="need-you" aria-label="Need you">
      <div className="flex items-center justify-between text-xs"><span>{need.length} need you</span>
        {clear && need.some(row => !live(row)) && <button type="button" onClick={() => clear(need.map(row => row.session_id))}>
          Clear</button>}</div>
      {need.slice(0, expanded ? need.length : 5).map(row => <WorkerRow key={row.session_id} row={row} now={now} opened={opened}
        issues={data.issues} disconnected={disconnected} conversation={names.get(row.session_id)}/>)}
      {need.length > 5 && <button type="button" onClick={() => setExpanded(!expanded)}>
        {expanded ? 'Show less' : `+${need.length - 5} more`}</button>}</section>}
    <section aria-label="Current workers">
      <ConversationGroups rows={rows.filter(row => !need.includes(row))} identities={data.rows} counts={rows} headings={false}
        now={now} opened={opened} issues={data.issues} disconnected={disconnected}/>
      {!data.rows.length && <p className="text-dim">Ask your agent to delegate a task.</p>}
    </section>
    {data.history_omitted > 0 && <a className="text-xs text-dim" href="#/history">{data.history_omitted} older sessions</a>}
  </div>;
}
function QuotaBar({ data, now }: { data?: Overview; now: number }) {
  const windows = Object.entries(data?.quota ?? {}).flatMap(([name, r]) => r.windows.map(window => ({ name, reading: r, window })));
  return <a href="#/spend" className="quota-bar flex gap-3 text-xs" aria-label="Quota">
    {(windows.length ? windows : [{ name: '', reading: null, window: null }]).map(({ name, reading, window }) => {
      const label = window?.label ?? 'quota';
      const known = window && Number.isFinite(window.used) && window.used >= 0 && window.used <= 100;
      const stale = reading && (now - reading.at >= 300 || (window?.resets_at ?? now + 1) <= now);
      const left = known ? 100 - window.used : null;
      return <span key={name + label} className={`quota-mini ${!known ? 'quota-unknown' : stale ? 'quota-stale'
        : left! < 20 ? 'text-warning' : ''}`} title={`${label}: ${left ?? 'unknown'}% left`
        + (window?.resets_at ? `; ${new Date(window.resets_at * 1000).toLocaleString()}` : '')}>
        {label} {left == null ? '—' : `${left}%`}{stale && ' · stale'}
        <Meter label={`${label} remaining`} value={left ?? undefined} remaining/>
        {left != null && left < 20 && window?.resets_at != null && <small>
          {window.resets_at > now ? `resets ${compactTime(window.resets_at - now)}` : 'reset passed'}</small>}
      </span>;
    })}
  </a>;
}
function Page({ current, state, now, running, opened, back, search, clear }: {
  current: ReturnType<typeof route>; state: ReturnType<typeof useConsoleData>; now: number;
  clear: (ids: string[]) => void; running: SessionRow[]; opened: string[]; back: string;
  search: [string, string, (q: string, f: string) => void];
}) {
  if (state.loading && !state.session) return <div className={styles.center}><p>Loading your sessions…</p></div>;
  if (current.view === 'session' || current.view === 'watch') {
    if (state.invalid || state.unknown) return <div className={styles.center}>
      <h1>{state.invalid ? 'Invalid session link' : 'Unknown session'}</h1>
      <p>It may have been removed. <a href="#/">Back to overview</a></p>
    </div>;
    if (state.session?.session_id === current.id && state.session && state.overview) return current.view === 'watch'
      ? <WatchView key={current.id} session={state.session} now={now} disconnected={state.disconnected}/> : <SessionView
      key={current.id} session={state.session} overview={state.overview} now={now}
      disconnected={state.disconnected} commandTarget={current.cmd} back={back}/>;
    return <div className={styles.center}><h1>Session unavailable</h1><p>Waiting for the server to reconnect.</p></div>;
  }
  if (!state.overview) return <div className={styles.center}>
    <h1>Waiting for delegate</h1><p>The console will reconnect automatically.</p>
  </div>;
  return current.view === 'history'
    ? <History rows={state.overview.rows} omitted={state.overview.history_omitted} now={now} opened={opened}
      issues={state.overview.issues} search={search}/> : current.view === 'spend' ? <Spend overview={state.overview}/>
    : <OverviewPage data={state.overview} running={running} now={now} opened={opened} disconnected={state.disconnected} clear={clear}/>;
}
export default function App() {
  const [current, setRoute] = useState(route);
  const [search, setSearch] = useState(['', 'All']);
  const theme = useTheme();
  const state = useConsoleData(current.id);
  const now = useClock(state.overview?.now, state.disconnected);
  const wallNow = useClock();
  const { opened, mark } = useOpened(state.overview?.rows);
  const origin = useRef('#/');
  const main = useRef<HTMLElement>(null);
  const saved = useRef(new Map<string, { scroll: number; focus: string }>());
  const [version, setVersion] = useState<string>();
// biome-ignore lint/correctness/useExhaustiveDependencies: Keep current effect scheduling.
  useEffect(() => {
    const controller = new AbortController();
    void api.ping(controller.signal).then(ping => {
      if (!controller.signal.aborted) setVersion(ping.version);
    }).catch(() => { /* version stays unknown until the server is reachable */ });
    return () => controller.abort();
  }, [state.disconnected]);
  useEffect(() => {
    const onHash = () => { setRoute(route()); };
    addEventListener('hashchange', onHash); return () => removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    if (current.id && state.session?.session_id === current.id && !live(state.session)
      && !document.hidden && !opened.includes(current.id)) mark(current.id);
  }, [state.session, current.id, opened, mark]);
  const running = state.overview?.rows.filter(live) ?? [];
  const need = state.overview?.rows.filter(row => attention(row, now, state.overview?.issues, opened).review).length ?? 0;
  useTabState(need, state.disconnected);
  const notifications = useFleetNotifications(state.overview, opened);
  const settings = <details className="settings relative ml-auto text-xs"><summary className="py-3">Settings</summary>
    <div className="absolute right-0 z-20 w-[240px] border bg-muted p-4 shadow-lg">
      <Preference label="Theme" value={theme.theme} change={theme.setTheme} options={['system', 'light', 'dark']}/>
      <button type="button" onClick={() => void notifications.toggle()} aria-pressed={notifications.enabled}>
        Notify {notifications.enabled ? 'on' : 'off'}</button><p role="status">{notifications.notice}</p>
      <small>{version ? `v${version}` : 'Version unknown'}</small>
    </div></details>;
  const list = ['overview', 'history', 'spend'].includes(current.view);
  useEffect(() => {
    if (state.loading) return;
    const position = saved.current.get(current.view);
    if (main.current) main.current.scrollTop = position?.scroll ?? 0;
    if (position && main.current) {
      main.current.querySelector<HTMLAnchorElement>(
        `.worker-title[href="${position.focus}"], a[href="${position.focus}"]:not(.worker-state)`
      )?.focus({ preventScroll: true });
    }
  }, [current.view, state.loading]);
  return <>
    {/* biome-ignore lint/a11y/useValidAnchor: Existing hash navigation. */}<a className="fixed -top-25 left-4 z-10 bg-card p-3 focus:top-2"
      href="#main"
      onClick={e => { e.preventDefault(); document.getElementById('main')?.focus(); }}>
      Skip to content
    </a>
    <span className="sr-only" aria-live="polite">{state.disconnected ? 'Connection lost.' : 'Connected.'}</span>
    <TimelineDefinitions/>
    <div className="flex h-dvh min-h-[400px] flex-col">
      {current.view !== 'watch' && <header
        className="topbar h-[52px] shrink-0 border-b">
        <div className="mx-auto flex h-full max-w-[1200px] items-center gap-6 px-6 lg:px-8">
          <span className="font-semibold">Delegate</span><Navigation view={current.view}/>
          <QuotaBar data={state.overview} now={state.disconnected ? wallNow : now}/>
          {state.disconnected && <span className="text-xs text-warning">Disconnected</span>}{settings}
        </div></header>}
      <main ref={main} id="main" tabIndex={-1}
        onClickCapture={event => {
          const link = (event.target as Element).closest('a');
          if (list && link?.hash.startsWith('#/session/')) {
            origin.current = location.hash || '#/';
            saved.current.set(current.view, { scroll: main.current?.scrollTop ?? 0, focus: link.hash });
          }
        }} className="flex min-h-0 min-w-0 flex-1 flex-col overflow-auto">
        <div className="empty:hidden" role="status"
          aria-live="off">{state.disconnected && <p className="border-b bg-muted px-4 py-3 text-sm text-warning">
          Connection lost. Last response {duration(Math.max(.001, wallNow - state.lastResponseAt / 1000))} ago.
          Showing the last known data. Retrying every 2 seconds, or 10 seconds in the background.
        </p>}</div>
        <Page current={current} state={state} now={now} running={running} opened={opened} back={origin.current} clear={mark}
          search={[search[0]!, search[1]!, (q, f) => setSearch([q, f])]}/>
      </main>
      {list && <div className="bottomnav shrink-0 border-t px-4"><Navigation view={current.view}/></div>}
    </div>
  </>;
}
