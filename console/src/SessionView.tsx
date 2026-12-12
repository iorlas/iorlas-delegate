import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { Activity, Overview, Session } from './types';
import { plural } from './polish';
import { api } from './api';
import { activityKey, age, duration, end, live, modelLabel, start, steps } from './model';
import { CommandCard, Copy, SafeMarkdown, SessionStrip, StateBadge, Swimlanes, Tokens, TurnChart } from './components';
const Message = memo(function Message({ item }: { item: Activity }) {
  return <article id={`activity-${activityKey(item)}`} className="message">
    <span className="message-mark" aria-hidden="true">✻</span>
    <div><SafeMarkdown text={item.t}/><Copy text={item.t} label="Copy message"/></div>
  </article>;
});
export function SessionView({ session, overview, now, disconnected }: {
  session: Session; overview: Overview; now: number; disconnected: boolean;
}) {
  const [allProblems, setAllProblems] = useState(false);
  const [info, setInfo] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [stopNotice, setStopNotice] = useState('');
  const [jump, setJump] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const sticky = useRef(live(session));
  const following = useRef(false);
  const items = useMemo(() => {
    const story = steps(session.activity);
    const lastMessage = story.reduce((last, item, i) => item.k === 'message' ? i : last, -1);
    return story.filter((item, i) => !(i === lastMessage && session.answer && item.t.trim() === session.answer.trim()));
  }, [session.activity, session.answer]);
  const current = items.filter(i => i.k === 'command' && i.s === 'running').at(-1);
  const quiet = now - (session.last_activity_at ?? start(session));
  const elapsed = duration(end(session, now) - start(session));
  const jumpToLatest = (explicit = false) => {
    if (explicit) following.current = true;
    const el = scroller.current;
    if (el) { el.scrollTop = el.scrollHeight; sticky.current = true; setJump(false); }
  };
  const onCommand = (item: Activity) => {
    sticky.current = false; setJump(true);
    const el = document.getElementById(`activity-${activityKey(item)}`);
    if (el instanceof HTMLDetailsElement) el.open = true;
    el?.scrollIntoView({ block: 'center' });
    el?.querySelector('summary')?.focus();
  };
  useLayoutEffect(() => {
    if (sticky.current && (live(session) || following.current)) jumpToLatest();
  }, [session.next, session.answer, session.activity, session.state]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const editing = event.target instanceof Element && event.target.closest('input, textarea, select, [contenteditable="true"]');
      if (event.key === 'End' && !event.ctrlKey && !event.metaKey && !event.altKey && !editing) {
        event.preventDefault(); jumpToLatest(true);
      }
    };
    addEventListener('keydown', onKey); return () => removeEventListener('keydown', onKey);
  }, []);
  async function stop() {
    if (stopping || disconnected) return;
    setStopping(true);
    try {
      const result = await api.stop(session.session_id);
      setStopNotice(result.survivors.length
        ? `Stop sent, but ${plural(result.survivors.length, 'process', 'processes')} survived: ${result.survivors.join(', ')}.`
        : result.uncertain ? 'Stop sent, but the processes could not be verified.'
        : 'Stop sent. No processes left; waiting for the worker state to update.');
    } catch (error) { setStopNotice(`Stop failed: ${error instanceof Error ? error.message : 'unknown error'}`); }
    finally { setStopping(false); }
  }
  return <div className="session-view">
    <header className="session-header">
      <div className="header-text">
        <a className="back meta" href="#/">← Overview</a><h1>{session.title || session.session_id}</h1>
        <div className="meta"><StateBadge row={session}/> · {session.owner_label}</div>
        <ul className="header-problems warn">
          {(allProblems ? session.problems : session.problems.slice(0, 3)).map((problem, i) => <li key={i}>{problem}</li>)}
          {session.problems.length > 3 && <li>
            <button aria-expanded={allProblems} onClick={() => setAllProblems(value => !value)}>
              {allProblems ? 'Show less' : `+${session.problems.length - 3} more`}
            </button>
          </li>}
        </ul>
        <p className="meta">{modelLabel(session)} · {session.effort} · <Tokens row={session}/></p>
      </div>
      <div className="header-actions">
        <button aria-expanded={info} onClick={() => setInfo(value => !value)}>Info</button>
        {live(session) && <button className="stop" disabled={disconnected || stopping || session.stop_requested}
          onClick={() => void stop()}>{stopping ? 'Sending stop…' : session.stop_requested ? 'Stop requested' : 'Stop'}</button>}
      </div>
    </header>
    <div role="status" aria-live="polite">{stopNotice && <p className="notice">{stopNotice}</p>}</div>
    {live(session) && <div className={`status-strip ${quiet >= 120 ? 'silent' : ''}`}>
      <div className="status-top">
        {!disconnected && quiet < 120 && <span className="dot pulse" aria-hidden="true"/>}
        <strong>{disconnected ? 'Last known state: ' : ''}
          {quiet >= 120 ? `no activity for ${Math.floor(quiet / 60)} min` : session.state === 'launching'
            ? (now - start(session) >= 60 ? 'Still starting' : 'Starting worker') : 'Working'} · {elapsed}
        </strong>
        <span className="muted">
          {session.last_activity_at ? `last activity ${age(session.last_activity_at, now)}` : 'No activity recorded yet'}
        </span>
      </div>
      {current && <p className="status-command">running: {current.t}</p>}
      {session.stop_requested && <p>Stop sent. Waiting for the worker to end.</p>}
    </div>}
    <div className="conversation" ref={scroller} onScroll={() => {
      const el = scroller.current;
      if (el) {
        sticky.current = (live(session) || following.current) && el.scrollHeight - el.scrollTop - el.clientHeight < 60;
        setJump(!sticky.current);
      }
    }}>
      <div className="reading">
        {info && <section className="info-panel" aria-label="Session information">
          <h2>Session information</h2>
          <dl>{Object.entries(session).filter(([key]) => !['activity', 'brief', 'answer', 'turns'].includes(key)).map(([key, value]) =>
            <div key={key}><dt>{key}</dt><dd>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd></div>)}</dl>
        </section>}
        {session.state === 'failed' && !session.problems.length && <p className="notice bad">
          Failed after {elapsed}. No failure detail was recorded.
        </p>}
        {session.state === 'interrupted' && <p className="notice warn">
          Interrupted. The worker disappeared without a result (for example after a reboot).
        </p>}
        {session.state === 'unknown' && <p className="notice warn">Completion is unknown. Inspect before resuming.</p>}
        <section className="brief"><h2 className="eyebrow">The brief</h2><p>{session.brief || 'No brief recorded.'}</p></section>
        <SessionStrip session={session} now={now} onCommand={onCommand}/>
        <details className="shared-detail"><summary>Compare on the shared clock</summary>
          <Swimlanes rows={overview.rows} now={now} session={session} onCommand={onCommand}/>
        </details>
        <section aria-label="Activity story"><h2 className="story-heading">Activity</h2>
          {session.capped && <p className="notice warn">Recording capped. Some activity is unavailable; gaps are unobserved.</p>}
          {!items.length && <p className="muted">No activity recorded yet.</p>}
          {items.map(item => item.k === 'command'
            ? <CommandCard key={activityKey(item)} item={item} offset={start(session)}/>
            : <Message key={activityKey(item)} item={item}/>)}
        </section>
        {session.answer && <article className="result">
          <div className="result-top"><h2>Result</h2><Copy text={session.answer} label="Copy answer"/></div>
          <SafeMarkdown text={session.answer}/>
        </article>}
        {!live(session) && !session.answer && <p className="muted">No closing answer recorded.</p>}
        {session.attempts && session.attempts.length > 0 && <section className="spend-table" aria-label="Attempts">
          <table><caption>Every attempt</caption><thead><tr>
            {['Harness', 'Model', 'State', 'Reason', 'Tokens'].map(label => <th key={label} scope="col">{label}</th>)}
          </tr></thead><tbody>{session.attempts.map((attempt, i) => <tr key={i}>
            <td>{attempt.harness}</td><td>{attempt.model}</td><td>{attempt.state}</td><td>{attempt.reason ?? '—'}</td>
            <td>{attempt.tokens.in ?? 'unknown'} in ({attempt.tokens.cached ?? 'unknown'} cached)
              {' / '}{attempt.tokens.out ?? 'unknown'} out</td>
          </tr>)}</tbody></table></section>}
        <TurnChart session={session}/>
        <footer className="plain-footer">
          {session.state === 'done' ? `Done in ${Math.max(0, Math.round(end(session, now) - start(session)))}s`
            : live(session) ? `Elapsed ${elapsed}` : `${session.state[0].toUpperCase() + session.state.slice(1)} after ${elapsed}`}
          {quiet >= 120 && live(session) && <span>No new activity recorded; the worker may still be running.</span>}
        </footer>
      </div>
    </div>
    {jump && <button className="jump" onClick={() => jumpToLatest(true)}>↓ Jump to latest <kbd>End</kbd></button>}
  </div>;
}
