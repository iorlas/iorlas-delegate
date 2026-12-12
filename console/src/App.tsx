import { useEffect, useState } from 'react';
import { History, Issues, Metrics, SessionTree, Swimlanes, TimelineDefinitions } from './components';
import { plural } from './polish';
import { live } from './model';
import { useClock, useConsoleData } from './polling';
import { useOpened } from './storage';
import { SessionView } from './SessionView';
import { Spend } from './Spend';
import idleIcon from './idle.svg?url';
import liveIcon from './live.svg?url';
function route() {
  const hash = location.hash;
  if (hash === '#/ledger') { location.replace('#/spend'); return { view: 'spend' }; }
  if (hash === '#/spend') return { view: 'spend' };
  if (hash.startsWith('#/session/')) { try { return { view: 'session', id: decodeURIComponent(hash.slice(10)) }; } catch { return { view: 'session', id: 'invalid' }; } }
  // Preserve existing links shared by the delegate tools.
  if (/^#[a-f0-9]{32}$/i.test(hash)) return { view: 'session', id: hash.slice(1) };
  return { view: 'overview' };
}
function useTheme() {
  const [theme, setTheme] = useState(() => { try { return localStorage.getItem('delegate.theme') ?? 'system'; } catch { return 'system'; } });
  useEffect(() => { if (theme === 'system') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = theme; try { localStorage.setItem('delegate.theme', theme); } catch { /* optional preference */ } }, [theme]);
  return { theme, setTheme };
}
function Theme({ theme, setTheme }: { theme: string; setTheme: (value: string) => void }) {
  return <label className="theme-label">Theme<select value={theme} onChange={e => setTheme(e.target.value)}><option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option></select></label>;
}
export default function App() {
  const [current, setRoute] = useState(route);
  const theme = useTheme();
  const state = useConsoleData(current.id);
  const now = useClock(state.overview?.now, state.disconnected);
  const { opened, mark } = useOpened();
  const [mobileOpen, setMobileOpen] = useState(false);
  useEffect(() => { const onHash = () => { setRoute(route()); setMobileOpen(false); }; addEventListener('hashchange', onHash); return () => removeEventListener('hashchange', onHash); }, []);
  useEffect(() => { if (current.id && state.session?.session_id === current.id && !document.hidden && !opened.includes(current.id)) mark(current.id); }, [state.session, current.id, opened, mark]);
  const running = state.overview?.rows.filter(live) ?? [];
  useEffect(() => { document.title = `${running.length ? `(${running.length} running) ` : ''}Delegate`; const icon = document.getElementById('favicon') as HTMLLinkElement | null; if (icon) icon.href = running.length ? liveIcon : idleIcon; }, [running.length]);
  const navigation = <aside><div className="brand"><span aria-hidden="true">✻</span> Delegate</div><p className="sidebar-caption">A quiet view of delegated work.</p><nav aria-label="Console"><a href="#/" aria-current={current.view === 'overview' ? 'page' : undefined}>Overview</a><a href="#/spend" aria-current={current.view === 'spend' ? 'page' : undefined}>Spend</a></nav><div className="session-nav"><h2 className="section-heading">Running <span className="muted">{running.length}</span></h2>{running.length ? <SessionTree rows={running} now={now} opened={opened} selected={current.id} compact/> : <p className="empty-small muted">{state.loading && !state.overview ? 'Loading…' : 'Nothing running.'}</p>}<History rows={state.overview?.rows ?? []} now={now} opened={opened} selected={current.id} compact/></div><div className="sidebar-footer"><Theme {...theme}/><small>Delegate console · 0.66.0</small></div></aside>;
  return <><a className="skip" href="#main" onClick={e => { e.preventDefault(); document.getElementById('main')?.focus(); }}>Skip to content</a><TimelineDefinitions/><div className="workspace"><div className="desktop-sidebar">{navigation}</div><details className="mobile-sidebar" open={mobileOpen} onToggle={e => setMobileOpen(e.currentTarget.open)}><summary>Sessions · {running.length} running</summary>{navigation}</details><main id="main" tabIndex={-1}><div className="connection" role="status" aria-live="polite">{state.disconnected && <p>Disconnected: the delegate server could not be reached. Showing last known data; retrying every {document.hidden ? '10' : '2'} seconds.</p>}</div>{state.loading && !state.session ? <div className="center-state"><h1>Loading…</h1></div> : current.view === 'session' ? state.invalid || state.unknown ? <div className="center-state"><h1>{state.invalid ? 'Invalid session link' : 'Unknown session'}</h1><p>It may have been removed. <a href="#/">Back to overview</a></p></div> : state.session?.session_id === current.id && state.session && state.overview ? <SessionView key={current.id} session={state.session} overview={state.overview} now={now} disconnected={state.disconnected}/> : <div className="center-state"><h1>Session unavailable</h1><p>Waiting for the server to reconnect.</p></div> : state.overview ? current.view === 'spend' ? <Spend overview={state.overview}/> : <div className="page overview"><header className="page-header"><p className="eyebrow">The delegate console</p><h1>Work, as it happens.</h1><p className="muted">{running.length ? `${plural(running.length, 'worker')} running` : 'Nothing running'} · evidence from real sessions</p></header><Metrics data={state.overview} now={now}/><Issues issues={state.overview.issues} rows={state.overview.rows}/><Swimlanes rows={state.overview.rows} now={now}/><section className="workers"><h2>Running</h2>{running.length ? <SessionTree rows={running} now={now} opened={opened}/> : <p className="muted">{state.overview.rows.length ? 'Nothing running. Open History to revisit a session.' : 'No sessions yet. Ask an agent to delegate something.'}</p>}</section><History rows={state.overview.rows} now={now} opened={opened}/></div> : <div className="center-state"><h1>Waiting for delegate</h1><p>The console will reconnect automatically.</p></div>}</main></div></>;
}
