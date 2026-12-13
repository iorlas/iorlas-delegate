import { styles } from './styles';
import { duration } from './humanize';
import { end, attention } from './model';
import { Meter } from './ui/Meter';
import { useEffect, useRef, useState } from 'react';
import { History, ConversationGroups, TimelineDefinitions } from './components';
import { api } from './api';
import { live } from './model';
import { useClock, useConsoleData } from './polling';
import { useOpened } from './storage';
import { SessionView } from './SessionView';
import { Spend } from './Spend';
import type { Overview, SessionRow } from './types';
import { useTabState } from './watchSignals';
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
  return { view: 'overview', attention: new URLSearchParams(hash.split('?')[1]).get('attention') === '1' };
}
function useSaved(name: string, fallback: string) {
  const [value, set] = useState(() => {
    try { return localStorage.getItem(`delegate.${name}`) ?? fallback; } catch { return fallback; }
  });
  useEffect(() => {
    try { localStorage.setItem(`delegate.${name}`, value); } catch { /* optional preference */ }
  }, [name, value]);
  return [value, set] as const;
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
export function OverviewPage({ data, running, now, opened, reviewing = false }: {
  data: Overview; running: SessionRow[]; now: number; opened: string[]; reviewing?: boolean;
}) {
  const recent = data.rows.filter(row => !live(row)).sort((a, b) => end(b, now) - end(a, now)).slice(0, 3);
  const rows = [...running, ...recent], review = rows.filter(row => attention(row, now, data.issues).review).length;
  const reading = data.quota?.codex;
  const window = reading?.windows.filter(w => Number.isFinite(w.used) && w.used >= 80 && w.used <= 100)
    .sort((a, b) => b.used - a.used)[0];
  const stale = reading && (now - reading.at >= 300 || window?.resets_at != null && window.resets_at <= now);
  return <div className={`${styles.page} grid grid-cols-1 gap-6`}>
    <header><h1 className="text-sm! font-medium!">Overview</h1>
      <p className="mt-2 flex items-center gap-2 text-base"><strong>{running.length} live</strong> ·
        {/* biome-ignore lint/a11y/useSemanticElements: Hash link preserves the filter across navigation. */}
        <a href={reviewing ? '#/' : '#/?attention=1'} role="button" aria-pressed={reviewing}
          className={review ? 'text-warning' : ''}>{review} to review</a></p>
      {window && <a href="#/spend" className="mt-2 block max-w-[240px] text-xs text-warning"
        title={`${window.label}: ${window.used}% used; ${window.resets_at
          ? `reset ${new Date(window.resets_at * 1000).toLocaleString()}` : 'reset unknown'}`}>
        {window.label[0]!.toUpperCase() + window.label.slice(1)} {100 - window.used}% left{stale && ' · stale'}
        <Meter label={`Codex ${window.label} used`} value={window.used}/></a>}
    </header>
    <section aria-label="Current workers">
      <ConversationGroups rows={reviewing ? rows.filter(row => attention(row, now, data.issues).review) : rows}
        identities={data.rows} now={now} opened={opened} issues={data.issues}/>
      {!data.rows.length && <p className="text-dim">Ask your agent to delegate a task.</p>}
      {reviewing && !review && <p className="text-dim">No workers need review.</p>}
    </section>
  </div>;
}

function Page({ current, state, now, running, opened, back, search }: {
  current: ReturnType<typeof route>; state: ReturnType<typeof useConsoleData>; now: number;
  running: SessionRow[]; opened: string[]; back: string; search: [string, string, (q: string, f: string) => void];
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
    : <OverviewPage data={state.overview} running={running} now={now} opened={opened} reviewing={current.attention}/>;
}
export default function App() {
  const [current, setRoute] = useState(route);
  const [search, setSearch] = useState(['', 'All']);
  const theme = useTheme();
  const [density, setDensity] = useSaved('density', 'comfortable');
  useEffect(() => { document.documentElement.dataset.density = density; }, [density]);
  const state = useConsoleData(current.id);
  const now = useClock(state.overview?.now, state.disconnected);
  const wallNow = useClock();
  const { opened, mark } = useOpened();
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
    addEventListener('hashchange', onHash);
    return () => removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    if (current.id && state.session?.session_id === current.id && !document.hidden && !opened.includes(current.id)) mark(current.id);
  }, [state.session, current.id, opened, mark]);
  const running = state.overview?.rows.filter(live) ?? [];
  useTabState(running.length, current.view === 'watch' ? state.session : undefined, state.disconnected);
  const settings = <details className="settings relative ml-auto text-xs"><summary className="py-3">Settings</summary>
    <div className="absolute right-0 z-20 w-[240px] border bg-muted p-4 shadow-lg">
      <Preference label="Theme" value={theme.theme} change={theme.setTheme} options={['system', 'light', 'dark']}/>
      <Preference label="Density" value={density} change={setDensity} options={['comfortable', 'compact']}/>
      <small>{version ? `v${version}` : 'Version unknown'}</small>
    </div></details>;
  const list = ['overview', 'history', 'spend'].includes(current.view);
  useEffect(() => {
    if (state.loading) return;
    const position = saved.current.get(current.view);
    if (position && main.current) {
      main.current.scrollTop = position.scroll;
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
        className={`topbar h-[52px] shrink-0 border-b ${current.view === 'overview' ? 'phone-overview' : ''}`}>
        <div className="mx-auto flex h-full max-w-[1200px] items-center gap-6 px-6 lg:px-8">
          <span className="font-semibold">Delegate</span><Navigation view={current.view}/>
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
          Showing the last known data. Retrying every 2 seconds while this tab is visible.
        </p>}</div>
        <Page current={current} state={state} now={now} running={running} opened={opened} back={origin.current}
          search={[search[0]!, search[1]!, (q, f) => setSearch([q, f])]}/>
      </main>
      {list && <div className="bottomnav shrink-0 border-t px-4"><Navigation view={current.view}/></div>}
    </div>
  </>;
}
