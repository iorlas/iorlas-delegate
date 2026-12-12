import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { api } from './api';
import { CommandCard, SafeMarkdown, SessionStrip, Swimlanes, Tokens, TurnChart } from './components';
import {
  duration,
  modelDisplay,
  modelLabel,
  name,
  ownerLabel,
  plural,
  reasonLabel,
  sessionTitle,
  stateLabel,
  stateWord,
} from './humanize';
import { Icon } from './icons';
import { activityKey, end, failed, live, start, steps } from './model';
import { styles } from './styles';
import type { Activity, Overview, Session } from './types';
import { CopyButton } from './ui/CopyButton';
import { Disclosure } from './ui/Disclosure';
import { Num } from './ui/Num';
import { StatusPill } from './ui/StatusPill';
import { Table } from './ui/Table';
import { TimeAgo } from './ui/TimeAgo';

const Message = memo(function Message({ item }: { item: Activity }) {
  return (
    <article
      id={`activity-${activityKey(item)}`}
      className="message mb-6 grid grid-cols-[20px_minmax(0,1fr)] gap-3 compact:mb-3"
    >
      <span className="font-serif text-2xl text-primary" aria-hidden="true">
        ✻
      </span>
      <div>
        <SafeMarkdown text={item.t} />
        <CopyButton text={item.t} label="Copy message" />
      </div>
    </article>
  );
});
function Answer({ text }: { text: string }) {
  return (
    <article className={`result mb-6 ${styles.panel}`}>
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2>Result</h2>
        <CopyButton text={text} label="Copy answer" />
      </div>
      <SafeMarkdown text={text} />
    </article>
  );
}
export function Outcome({ session }: { session: Session }) {
  if (live(session)) return null;
  const reason = session.attempts?.at(-1)?.reason;
  return (
    <section className="mb-6 grid gap-3" aria-label="Terminal outcome">
      {session.state !== 'done' && (
        <div className={`${styles.notice} ${session.state === 'failed' ? 'text-destructive' : 'text-warning'}`}>
          <h2>
            {session.state === 'failed'
              ? 'Failed'
              : session.state === 'unknown'
                ? 'Completion unknown'
                : session.state === 'interrupted'
                  ? 'Interrupted'
                  : 'Stopped'}
          </h2>
          <p title={reason ?? session.problems[0]}>
            {reason
              ? reasonLabel(reason)
              : (session.problems[0] ? reasonLabel(session.problems[0]) : null) ||
                (session.state === 'interrupted'
                  ? 'The worker disappeared without a result (for example after a reboot).'
                  : 'No outcome detail was recorded.')}
          </p>
          <p>Inspect the recorded activity and partial work, then ask your calling agent to retry or continue.</p>
        </div>
      )}
      {session.answer ? <Answer text={session.answer} /> : <p className="text-dim">No closing answer was recorded.</p>}
    </section>
  );
}
export function SessionView({
  session,
  overview,
  now,
  disconnected,
  commandTarget,
}: {
  session: Session;
  overview: Overview;
  now: number;
  disconnected: boolean;
  commandTarget?: string;
}) {
  const [info, setInfo] = useState(false);
  const [comparison, setComparison] = useState(false);
  const [stopSent, setStopSent] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [stopNotice, setStopNotice] = useState('');
  const [jump, setJump] = useState(false);
  const [selected, setSelected] = useState<number>();
  const resolvedTarget = useRef<string | undefined>(undefined);
  const scroller = useRef<HTMLDivElement>(null);
  const infoPanel = useRef<HTMLElement>(null);
  const sticky = useRef(live(session));
  const following = useRef(false);
  const wasLive = useRef(live(session));
  const [completion, setCompletion] = useState('');
  const anchor = useRef<{ node: Element; top: number } | null>(null);
  const rememberPosition = () => {
    const el = scroller.current;
    if (!el) return;
    const top = el.getBoundingClientRect().top;
    const candidates = el.querySelectorAll('.brief, .session-strip, .shared-detail, .command, .message, .result');
    const node = [...candidates].find((node) => node.getBoundingClientRect().bottom > top);
    anchor.current = node ? { node, top: node.getBoundingClientRect().top } : null;
  };
  const items = useMemo(() => {
    const story = steps(session.activity);
    const lastMessage = story.reduce((last, item, i) => (item.k === 'message' ? i : last), -1);
    return story.filter((item, i) => !(i === lastMessage && session.answer && item.t.trim() === session.answer.trim()));
  }, [session.activity, session.answer]);
  const current = items.filter((i) => i.k === 'command' && i.s === 'running').at(-1);
  const quiet = now - (session.last_activity_at ?? start(session));
  const elapsed = duration(end(session, now) - start(session));
  const jumpToLatest = (explicit = false) => {
    if (explicit) following.current = true;
    const el = scroller.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
      sticky.current = true;
      setJump(false);
    }
  };
  const onCommand = (item: Activity) => {
    sticky.current = false;
    following.current = false;
    setJump(true);
    setSelected(item.n);
    const el = document.getElementById(`activity-${activityKey(item)}`);
    if (el instanceof HTMLDetailsElement) el.open = true;
    el?.scrollIntoView?.({ block: 'center', behavior: 'instant' });
    el?.querySelector('summary')?.focus({ preventScroll: true });
  };
  // biome-ignore lint/correctness/useExhaustiveDependencies: Preserve the existing effect trigger and cleanup schedule.
  useLayoutEffect(() => {
    if (sticky.current && (live(session) || wasLive.current || following.current)) jumpToLatest();
    else if (anchor.current?.node.isConnected && scroller.current) {
      scroller.current.scrollTop += anchor.current.node.getBoundingClientRect().top - anchor.current.top;
    }
    if (wasLive.current && !live(session))
      setCompletion(`Worker ${stateLabel(session).toLowerCase()}. Outcome is available at the top.`);
    wasLive.current = live(session);
    rememberPosition();
  }, [session.next, session.answer, session.activity, session.state]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: Preserve the existing effect trigger and cleanup schedule.
  useLayoutEffect(() => {
    if (!info) return;
    sticky.current = false;
    following.current = false;
    setJump(true);
    infoPanel.current?.scrollIntoView?.({ block: 'start', behavior: 'instant' });
    infoPanel.current?.focus({ preventScroll: true });
    rememberPosition();
  }, [info]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: Preserve the existing effect trigger and cleanup schedule.
  useLayoutEffect(() => {
    if (commandTarget === undefined) {
      resolvedTarget.current = undefined;
      return;
    }
    if (resolvedTarget.current === commandTarget) return;
    const item = items.find((item) => item.k === 'command' && String(item.n) === commandTarget);
    if (item) {
      onCommand(item);
      resolvedTarget.current = commandTarget;
    }
  }, [commandTarget, items]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: Preserve the existing effect trigger and cleanup schedule.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const editing =
        event.target instanceof Element && event.target.closest('input, textarea, select, [contenteditable]');
      if (
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        event.shiftKey ||
        editing ||
        window.getSelection()?.toString()
      )
        return;
      if (event.key === 'End') {
        event.preventDefault();
        jumpToLatest(true);
        return;
      }
      if (!['j', 'k', 'f'].includes(event.key)) return;
      const commands = items.filter((item) => item.k === 'command');
      const focused = document.activeElement?.closest('.command');
      const index = commands.findIndex((item) =>
        focused ? focused.id === `activity-${activityKey(item)}` : item.n === selected,
      );
      const target =
        event.key === 'f'
          ? [...commands.slice(index + 1), ...commands.slice(0, index + 1)].find(failed)
          : commands[
              index < 0
                ? event.key === 'k'
                  ? commands.length - 1
                  : 0
                : Math.max(0, Math.min(commands.length - 1, index + (event.key === 'j' ? 1 : -1)))
            ];
      if (target) {
        event.preventDefault();
        onCommand(target);
      }
    };
    addEventListener('keydown', onKey);
    return () => removeEventListener('keydown', onKey);
  }, [items, selected]);
  async function stop() {
    if (stopping || stopSent || session.stop_requested || disconnected) return;
    setStopping(true);
    try {
      const result = await api.stop(session.session_id);
      setStopSent(true);
      setStopNotice(
        result.survivors.length
          ? `Stop sent, but ${plural(result.survivors.length, 'process', 'processes')} survived: ${result.survivors.join(', ')}.`
          : result.uncertain
            ? 'Stop sent, but the processes could not be verified.'
            : 'Stop sent. No processes left; waiting for the worker state to update.',
      );
    } catch (error) {
      setStopNotice(`Stop failed: ${error instanceof Error ? error.message : 'unknown error'}`);
    } finally {
      setStopping(false);
    }
  }
  const outcomeReason = session.attempts?.at(-1)?.reason || session.problems[0];
  const problems = session.problems.filter(
    (problem) => live(session) || session.state === 'done' || problem !== outcomeReason,
  );
  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <header className="border-b px-4 py-3 compact:py-2">
        <div className="mx-auto grid max-w-[960px] gap-2">
          <div className="flex items-center gap-2">
            <a href="#/" aria-label="Overview" title="Overview" className="shrink-0 p-1">
              ←
            </a>
            <h1 className="min-w-0 flex-1 text-[20px]/7">{sessionTitle(session)}</h1>
            <div className="flex shrink-0 items-center gap-1 text-xs [&_button]:px-2">
              {live(session) && (
                <a
                  className="rounded-lg border p-2"
                  title="Watch"
                  aria-label="Watch"
                  href={`#/watch/${session.session_id}`}
                >
                  <Icon name="watch" />
                </a>
              )}
              <button
                type="button"
                aria-label="Info"
                title="Info"
                aria-expanded={info}
                onClick={() => setInfo((value) => !value)}
              >
                <Icon name="read" />
              </button>
              {live(session) && (
                /* biome-ignore lint/a11y/useButtonType: This control is outside a form; retain the existing markup. */
                <button
                  className="inline-flex items-center gap-1 text-destructive"
                  disabled={disconnected || stopping || stopSent || session.stop_requested}
                  onClick={() => void stop()}
                >
                  <Icon name="stop" />
                  {stopping ? 'Sending stop…' : stopSent || session.stop_requested ? 'Stop requested' : 'Stop'}
                </button>
              )}
            </div>
          </div>
          <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 ${styles.meta}`}>
            <StatusPill row={session} />
            <span title={session.owner_label}>Started by {ownerLabel(session.owner_label)}</span>
            <span title={`${end(session, now) - start(session)} seconds`}>{elapsed}</span>
            <span title={`${session.harness} / ${session.actual_model || session.model}; ${session.effort}`}>
              {modelLabel(session)}
            </span>
            <Tokens row={session} />
            {session.harness_version && (
              <span title={session.harness_update?.upgrade || undefined}>
                {session.harness} {session.harness_version}
                {session.harness_update?.behind && ' · behind'}
              </span>
            )}
          </div>
        </div>
      </header>
      <div role="status" aria-live="polite">
        {stopNotice && <p className={styles.notice}>{stopNotice}</p>}
        {completion && <p className={`px-4 py-1.5 ${styles.meta}`}>{completion}</p>}
      </div>
      {live(session) && (
        <div className="border-b px-4 py-2 text-xs">
          <div className="mx-auto flex max-w-[960px] items-center justify-between gap-3">
            <code className="min-w-0 truncate" title={current?.t}>
              {current?.t || (session.state === 'launching' ? 'Starting worker' : 'Waiting for activity')}
            </code>
            <span className={quiet >= 120 ? 'shrink-0 text-warning' : 'shrink-0 text-dim'}>
              {disconnected && 'Last known: '}
              {session.last_activity_at ? (
                <TimeAgo at={session.last_activity_at} now={now} frozen={disconnected} />
              ) : (
                'No activity yet'
              )}
            </span>
          </div>
          {session.stop_requested && <p>Stop sent. Waiting for the worker to end.</p>}
        </div>
      )}
      <div
        className={
          'conversation min-h-0 flex-1 overflow-auto overscroll-contain px-4 py-6 compact:py-4 ' +
          '[overflow-anchor:none]'
        }
        ref={scroller}
        onScroll={() => {
          const el = scroller.current;
          if (el) {
            sticky.current =
              (live(session) || following.current) && el.scrollHeight - el.scrollTop - el.clientHeight < 60;
            setJump(!sticky.current);
            rememberPosition();
          }
        }}
      >
        <div className="reading mx-auto w-full max-w-[960px]">
          <Outcome session={session} />
          {problems.length > 0 && (
            <Disclosure title="Additional observations" className="mb-4 text-xs text-warning">
              <ul>
                {problems.map((problem, i) => (
                  /* biome-ignore lint/suspicious/noArrayIndexKey: These existing positional keys preserve mounted row identity. */
                  <li key={i} title={problem}>
                    {reasonLabel(problem)}
                  </li>
                ))}
              </ul>
            </Disclosure>
          )}
          {info && (
            <section
              ref={infoPanel}
              tabIndex={-1}
              aria-label="Session information"
              className={`mb-6 max-h-[50dvh] overflow-auto ${styles.panel}`}
            >
              <h2 className="mb-3">Session information</h2>
              <dl
                className={
                  'grid grid-cols-1 gap-x-4 gap-y-2 sm:grid-cols-[minmax(96px,1fr)_3fr] [&_dt]:text-xs ' +
                  '[&_dt]:text-dim [&_dd]:m-0 [&_dd]:font-mono [&_dd]:text-xs/5 [&_dd]:wrap-anywhere'
                }
              >
                <dt>Session ID</dt>
                <dd>
                  {session.session_id} <CopyButton text={session.session_id} label="Copy session ID" />
                </dd>
                {session.parent_id && (
                  <>
                    <dt>Parent ID</dt>
                    <dd>
                      {session.parent_id}
                      <CopyButton text={session.parent_id} label="Copy parent ID" />
                    </dd>
                  </>
                )}
                {Object.entries(session)
                  .filter(([key]) => !['activity', 'brief', 'answer', 'turns', 'session_id', 'parent_id'].includes(key))
                  .map(([key, value]) => (
                    <div key={key} className="contents">
                      <dt>{name(key.replace(/_/g, ' '))}</dt>
                      <dd>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd>
                    </div>
                  ))}
              </dl>
            </section>
          )}
          <Disclosure className={`brief mb-4 ${styles.panel}`} title="The brief">
            <p className="mt-2 max-w-[72ch] whitespace-pre-wrap text-base wrap-anywhere">
              {session.brief || 'No brief was recorded.'}
            </p>
          </Disclosure>
          <SessionStrip session={session} now={now} onCommand={onCommand} />
          <Disclosure className="mb-4 border-y py-2 text-xs" title="Metrics">
            {session.attempts && session.attempts.length > 0 && (
              <Table label="Attempts">
                <caption>Every attempt</caption>
                <thead>
                  <tr>
                    {['Harness', 'Model', 'State', 'Reason', 'Tokens'].map((label) => (
                      <th key={label} scope="col">
                        {label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {session.attempts.map((attempt, i) => (
                    /* biome-ignore lint/suspicious/noArrayIndexKey: These existing positional keys preserve mounted row identity. */
                    <tr key={i}>
                      <td>{name(attempt.harness)}</td>
                      <td title={attempt.model}>{modelDisplay(attempt.model, attempt.harness)}</td>
                      <td title={attempt.state}>{stateWord(attempt.state)}</td>
                      <td title={attempt.reason ?? undefined}>{reasonLabel(attempt.reason)}</td>
                      <td>
                        <Num value={attempt.tokens.in} /> in (<Num value={attempt.tokens.cached} /> cached)
                        {' / '}
                        <Num value={attempt.tokens.out} /> out
                        {attempt.usage_incomplete === true ? ' · incomplete (lower bound)' : ''}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
            <TurnChart session={session} />
            <footer
              className={`flex flex-wrap justify-between gap-3 border-t py-4 ${styles.meta}`}
              title={`${end(session, now) - start(session)} seconds`}
            >
              {session.state === 'done'
                ? `Finished in ${elapsed}`
                : live(session)
                  ? `Elapsed ${elapsed}`
                  : `${stateLabel(session)} after ${elapsed}`}
              {quiet >= 120 && live(session) && <span>No new activity recorded; the worker may still be running.</span>}
            </footer>
          </Disclosure>
          <Disclosure
            className="shared-detail mb-6 border-y py-2 text-xs [&>section]:mt-6"
            title="Compare on the shared clock"
            onToggle={(event) => setComparison(event.currentTarget.open)}
          >
            {comparison && <Swimlanes rows={overview.rows} now={now} session={session} onCommand={onCommand} />}
          </Disclosure>
          <section aria-label="Activity story">
            <h2 className="inline-block mr-3 mb-3">Activity</h2>
            <Disclosure
              className="mb-3 inline-block text-xs [&>summary]:px-2"
              title="?"
              summaryLabel="Keyboard shortcuts"
            >
              <p>
                <kbd>j</kbd> next command · <kbd>k</kbd> previous · <kbd>f</kbd> next failed · <kbd>End</kbd> latest
              </p>
              <p>Shortcuts pause while typing or selecting text.</p>
            </Disclosure>
            {commandTarget !== undefined &&
              !items.some((item) => item.k === 'command' && String(item.n) === commandTarget) && (
                <p className={`${styles.notice} text-warning`} role="status">
                  Linked command is unavailable in the loaded recording.
                </p>
              )}
            {session.capped && (
              <p className={`${styles.notice} text-warning`}>
                Recording capped. Some activity is unavailable; gaps are unobserved.
              </p>
            )}
            {!items.length && <p className="text-dim">No activity has been recorded yet.</p>}
            {items.map((item) =>
              item.k === 'command' ? (
                <CommandCard
                  key={activityKey(item)}
                  item={item}
                  offset={start(session)}
                  sessionId={session.session_id}
                  selected={item.n === selected}
                  now={now}
                />
              ) : (
                <Message key={activityKey(item)} item={item} />
              ),
            )}
          </section>
          {live(session) && session.answer && <Answer text={session.answer} />}
        </div>
      </div>
      {jump && (
        /* biome-ignore lint/a11y/useButtonType: This control is outside a form; retain the existing markup. */
        <button className="absolute right-4 bottom-4 bg-card text-xs" onClick={() => jumpToLatest(true)}>
          ↓ Jump to latest <kbd>End</kbd>
        </button>
      )}
    </div>
  );
}
