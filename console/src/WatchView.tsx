import { useEffect, useRef } from 'react';
import { duration, reasonLabel, sessionTitle, stateLabel } from './humanize';
import { activityKey, benign, end, failed, live, start, steps } from './model';
import { Usage } from './components';
import { Disclosure } from './ui/Disclosure';
import { TimeAgo } from './ui/TimeAgo';
import { useActivityArrival, useCompletionNotification } from './watchSignals';
import type { Activity, Session } from './types';

const outcomeMark = (item: Activity) => item.s === 'running' ? '…' : failed(item) ? '×'
  : item.reason === 'ok' ? '✓' : benign(item) ? '−' : '?';
export function WatchView({ session, now, disconnected }: { session: Session; now: number; disconnected: boolean }) {
  const snapshot = useRef({ session, now });
  if (!disconnected) snapshot.current = { session, now };
  ({ session, now } = snapshot.current);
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
  const keys = [...new Set([...session.activity].reverse().filter(item => item.t.trim()).map(activityKey))].slice(0, 3);
  const latest = keys.map(key => story.find(item => activityKey(item) === key)!);
  const terminal = !live(session), hero = latest[0];
  const reason = session.attempts?.at(-1)?.reason || session.problems[0];
  const age = now - (session.last_activity_at ?? start(session));
  const commands = story.filter(item => item.k === 'command' && item.s === 'finished').slice(-24);
  const link = (item: Activity) => item.k === 'command' ? `${href}?cmd=${item.n}` : href;
  return <div className="mx-auto grid w-full flex-1 max-w-[1120px] grid-rows-[auto_1fr_auto] gap-8 p-4 md:p-8">
    <header className="flex flex-wrap items-center gap-x-6 gap-y-2 text-base">
      <a className="inline-flex min-h-11 items-center" href={href}>← Exit watch</a>
      <h1 className="min-w-[200px] flex-1 text-base font-medium wrap-anywhere">{sessionTitle(session)}</h1>
      <label className="inline-flex min-h-11 cursor-pointer items-center gap-2"
        title="Optional browser completion notification; the existing macOS notifier may also notify you.">
        <input type="checkbox" aria-label="Browser completion notification" checked={notification.enabled}
          onChange={() => void notification.toggle()}/>Notify on completion
      </label>
      <Disclosure title="Esc" summaryLabel="Keyboard shortcuts" className="py-3 md:py-2">
        <p><kbd>Esc</kbd> returns to the session.</p>
      </Disclosure>
      {notification.notice && <p className="w-full text-dim" role="status">{notification.notice}</p>}
    </header>
    <section className="flex min-w-0 flex-col justify-center gap-8 py-8" aria-label={terminal ? 'Terminal outcome' : 'Live activity'}>
      <div className="grid gap-6">
        {disconnected && <p className="text-warning">Disconnected · Last known state: {stateLabel(session)}</p>}
        <h2 className={(hero?.k === 'command' && !terminal ? 'font-mono text-[22px]/7 md:text-[36px]/12' :
          'text-[32px]/10 font-semibold md:text-[48px]/14') + ' line-clamp-3 whitespace-pre-wrap wrap-anywhere'}>
          {terminal ? stateLabel(session) : hero ? <a key={session.next} href={link(hero)} title={hero.t}
            className={arrival >= 0 ? 'watch-arrived' : ''}>{hero.t}</a> : 'Waiting for first activity.'}
        </h2>
        {terminal && <p className="text-[18px]/7 wrap-anywhere">{reason ? reasonLabel(reason) : 'No outcome detail was recorded.'}</p>}
        <div className="flex flex-wrap gap-x-6 gap-y-1 text-[16px]/7 text-dim tabular md:text-[18px]/7" role="status">
          {!terminal && <span>{stateLabel(session)}</span>}
          <span title={`${end(session, now) - start(session)} seconds`}>{duration(end(session, now) - start(session))} elapsed</span>
          {!terminal && (age >= 120 ? <span className="text-warning">No activity for {duration(age)}</span>
            : <span>Last activity {session.last_activity_at == null ? 'not recorded' :
              <TimeAgo at={session.last_activity_at} now={now}/>}</span>)}
          <Usage row={session}/>
        </div>
        {terminal && <a className="py-2 text-[18px]/7 text-primary underline" href={href}>Read result →</a>}
      </div>
      {!terminal && <ol className="grid gap-3 text-[16px]/6 text-dim" aria-label="Latest activity">
        {latest.slice(1).map(item => <li key={activityKey(item)}><a href={link(item)} title={item.t}
          className="line-clamp-2 whitespace-pre-wrap wrap-anywhere">
          <span role="img" aria-label={item.k === 'message' ? 'Message' : item.reason ?? 'unknown'}>
            {item.k === 'command' ? outcomeMark(item) : '·'}</span> {item.t}
        </a></li>)}
      </ol>}
    </section>
    {/* biome-ignore lint/a11y/useSemanticElements: Named group of command links. */}<footer
      className="flex flex-wrap items-baseline gap-1 pb-2 max-md:[&>a:nth-last-child(n+9)]:hidden"
      role="group" aria-label="Recent command outcomes">
      {commands.map(item => <a key={item.n} href={link(item)}
        className={"inline-flex size-11 items-center justify-center text-[22px]/7 md:size-9 "
          + (failed(item) ? 'text-destructive' : item.reason === 'ok' ? 'text-success' : 'text-dim')}
        aria-label={`${item.t}: ${item.reason ?? 'unknown'}`} title={`${item.t}: ${item.reason ?? 'unknown'}`}>
        {outcomeMark(item)}
      </a>)}
    </footer>
  </div>;
}
