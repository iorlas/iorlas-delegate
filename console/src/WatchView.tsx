import { useEffect } from 'react';
import { duration, sessionTitle, stateLabel } from './humanize';
import { Icon } from './icons';
import { activityKey, end, failed, live, start, steps } from './model';
import { Outcome } from './SessionView';
import type { Activity, Session } from './types';
import { Disclosure } from './ui/Disclosure';
import { TimeAgo } from './ui/TimeAgo';
import { useActivityArrival, useCompletionNotification } from './watchSignals';

const outcomeMark = (item: Activity) =>
  item.s === 'running' ? '…' : failed(item) ? '×' : item.reason === 'ok' ? '✓' : '−';

export function WatchView({ session, now, disconnected }: { session: Session; now: number; disconnected: boolean }) {
  const arrival = useActivityArrival(session, disconnected);
  const notification = useCompletionNotification(session);
  const href = `#/session/${session.session_id}`;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.ctrlKey && !event.metaKey && !event.altKey) location.hash = href;
    };
    addEventListener('keydown', onKey);
    return () => removeEventListener('keydown', onKey);
  }, [href]);
  const story = steps(session.activity);
  const latestKeys = [...new Set([...session.activity].reverse().map(activityKey))].slice(0, 3).reverse();
  const latest = latestKeys.map((key) => story.find((item) => activityKey(item) === key)!);
  const commandLink = (item: Session['activity'][number]) => {
    const original = story.find((record) => activityKey(record) === activityKey(item));
    return `${href}?cmd=${original?.n ?? item.n}`;
  };
  const commands = story.filter((item) => item.k === 'command' && item.s === 'finished').slice(-24);
  return (
    <div
      className={
        'mx-auto grid min-h-dvh w-full max-w-[960px] grid-rows-[auto_1fr_auto] gap-6 p-4 ' + 'compact:gap-4 sm:p-6'
      }
    >
      <header className="flex flex-wrap items-start justify-between gap-3 text-base">
        <a className="inline-flex min-h-9 items-center" href={href}>
          ← Exit watch
        </a>
        <div className="ml-auto flex items-start gap-4">
          <label
            className="inline-flex min-h-9 cursor-pointer items-center gap-2"
            title="Optional browser completion notification; the existing macOS notifier may also notify you."
          >
            <input type="checkbox" checked={notification.enabled} onChange={() => void notification.toggle()} />
            <Icon name="notification" />
            <span className="sr-only">Browser completion notification</span>
          </label>
          <Disclosure title="?" summaryLabel="Keyboard shortcuts" className="max-w-[200px] py-2">
            <p>
              <kbd>Esc</kbd> returns to the session.
            </p>
          </Disclosure>
        </div>
        {notification.notice && (
          <p className="w-full text-dim" role="status">
            {notification.notice}
          </p>
        )}
      </header>
      <section className="flex min-w-0 flex-col justify-center gap-6 py-6 compact:gap-4 compact:py-4">
        <div className="grid justify-items-center gap-2 text-center">
          <h1 className="text-[24px]/8">{sessionTitle(session)}</h1>
          <div
            className="flex items-center gap-3 text-[clamp(32px,5vw,56px)] [line-height:1.25] font-semibold"
            role="status"
          >
            {arrival >= 0 && (
              <span
                key={session.next}
                className="size-[7px] shrink-0 rounded-full bg-primary watch-pulse"
                aria-hidden="true"
              />
            )}
            {disconnected ? 'Last known state: ' : ''}
            {stateLabel(session)}
          </div>
          <p className="text-[24px]/8 tabular" title={`${end(session, now) - start(session)} seconds`}>
            {duration(end(session, now) - start(session))} elapsed
          </p>
          <p className="text-base text-dim">
            Last activity{' '}
            {session.last_activity_at == null ? 'not recorded' : <TimeAgo at={session.last_activity_at} now={now} />}
          </p>
        </div>
        {!live(session) && (
          <div>
            <Outcome session={session} />
            {session.problems.length > 0 && (
              <ul className="text-warning">
                {session.problems.map((problem, index) => (
                  /* biome-ignore lint/suspicious/noArrayIndexKey: These existing positional keys preserve mounted row identity. */
                  <li key={index}>{problem}</li>
                ))}
              </ul>
            )}
          </div>
        )}
        <ol className="mx-auto grid w-full max-w-[72ch] gap-3 compact:gap-2" aria-label="Latest activity">
          {latest.map((item) => (
            <li
              key={item.n}
              className={
                arrival >= 0 &&
                session.activity.some((record) => record.n >= arrival && activityKey(record) === activityKey(item))
                  ? 'watch-arrived'
                  : ''
              }
            >
              <a
                href={item.k === 'command' ? commandLink(item) : href}
                title={item.t}
                className="grid grid-cols-[24px_minmax(0,1fr)] items-baseline gap-2 no-underline"
              >
                {item.k === 'command' ? (
                  /* biome-ignore lint/a11y/useAriaPropsSupportedByRole: Preserve existing accessible markup. */
                  <span
                    className="text-center text-base"
                    aria-label={item.s === 'running' ? 'running' : (item.reason ?? 'unknown')}
                  >
                    {outcomeMark(item)}
                  </span>
                ) : (
                  /* biome-ignore lint/a11y/useAriaPropsSupportedByRole: Preserve existing accessible markup. */
                  <span className="text-center text-base" aria-label="Message">
                    ✻
                  </span>
                )}
                <span
                  className={
                    item === latest.at(-1)
                      ? 'line-clamp-3 text-[18px]/7 font-medium whitespace-pre-wrap wrap-anywhere'
                      : 'line-clamp-2 text-base whitespace-pre-wrap text-dim wrap-anywhere'
                  }
                >
                  {item.t}
                </span>
              </a>
            </li>
          ))}
        </ol>
        {!session.activity.length && <p className="text-center text-dim">No activity has been recorded yet.</p>}
      </section>
      {/* biome-ignore lint/a11y/useSemanticElements: Keep the explicit role and existing layout. */}
      <footer className="flex flex-wrap justify-center gap-1 pb-2" role="group" aria-label="Recent command outcomes">
        {commands.map((item) => (
          <a
            key={item.n}
            href={commandLink(item)}
            className={
              'inline-flex min-h-9 min-w-9 items-center justify-center rounded border no-underline ' +
              (failed(item) ? 'text-destructive' : item.reason === 'ok' ? 'text-success' : 'text-dim')
            }
            aria-label={`${item.t}: ${item.reason ?? 'unknown'}`}
            title={`${item.t}: ${item.reason ?? 'unknown'}`}
          >
            {outcomeMark(item)}
          </a>
        ))}
      </footer>
    </div>
  );
}
