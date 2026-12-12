import { useEffect } from 'react';
import { duration, sessionTitle, stateLabel } from './humanize';
import { activityKey, end, failed, live, start, steps } from './model';
import { Outcome } from './SessionView';
import { Disclosure } from './ui/Disclosure';
import { TimeAgo } from './ui/TimeAgo';
import { useActivityArrival, useCompletionNotification } from './watchSignals';
import type { Session } from './types';

export function WatchView({ session, now, disconnected }: { session: Session; now: number; disconnected: boolean }) {
  const arrival = useActivityArrival(session, disconnected);
  const notification = useCompletionNotification(session);
  const href = `#/session/${session.session_id}`;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.ctrlKey && !event.metaKey && !event.altKey) location.hash = href;
    };
    addEventListener('keydown', onKey); return () => removeEventListener('keydown', onKey);
  }, [href]);
  const story = steps(session.activity);
  const commandLink = (item: Session['activity'][number]) => {
    const original = story.find(record => activityKey(record) === activityKey(item));
    return `${href}?cmd=${original?.n ?? item.n}`;
  };
  const commands = story.filter(item => item.k === 'command' && item.s === 'finished').slice(-24);
  return <div className="watch-view">
    <header className="watch-header"><a href={href}>Exit watch</a>
      <Disclosure title="?" summaryLabel="Keyboard shortcuts"><p><kbd>Esc</kbd> returns to the session.</p></Disclosure>
    </header>
    <h1>{sessionTitle(session)}</h1>
    <div className="watch-state" role="status">
      {arrival >= 0 && <span key={session.next} className="dot watch-pulse" aria-hidden="true"/>}
      {disconnected ? 'Last known state: ' : ''}{stateLabel(session)}
    </div>
    <p className="watch-elapsed">{duration(end(session, now) - start(session))} elapsed</p>
    <p className="muted">Last activity {session.last_activity_at == null ? 'not recorded' :
      <TimeAgo at={session.last_activity_at} now={now}/>}</p>
    <ol className="watch-activity" aria-label="Latest activity">
      {session.activity.slice(-3).map(item => <li key={item.n}
        className={arrival >= 0 && item.n >= arrival ? 'watch-arrived' : ''}>
        <a href={item.k === 'command' ? commandLink(item) : href}>
          <span className="meta">{item.k === 'command' ? 'Command / file' : 'Message'}</span> {item.t}
        </a>
      </li>)}
    </ol>
    {!session.activity.length && <p className="muted">No activity has been recorded yet.</p>}
    <div className="watch-commands" role="group" aria-label="Recent command outcomes">
      {commands.map(item => <a key={item.n} href={commandLink(item)}
        className={failed(item) ? 'bad' : item.reason === 'ok' ? 'ok' : 'muted'}
        aria-label={`${item.t}: ${item.reason ?? 'unknown'}`} title={`${item.t}: ${item.reason ?? 'unknown'}`}>
        {failed(item) ? '×' : item.reason === 'ok' ? '✓' : '−'}
      </a>)}
    </div>
    <Outcome session={session}/>
    {!live(session) && session.problems.length > 0 && <ul className="warn">
      {session.problems.map((problem, index) => <li key={index}>{problem}</li>)}
    </ul>}
    <footer><label><input type="checkbox" checked={notification.enabled} onChange={() => void notification.toggle()}/>
      Browser completion notification</label><p className="meta">Optional; the existing macOS notifier may also notify you.</p>
      <p role="status">{notification.notice}</p></footer>
  </div>;
}
