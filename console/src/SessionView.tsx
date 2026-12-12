import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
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
import type { Activity, Overview, Session } from './types';
import { CopyButton } from './ui/CopyButton';
import { Disclosure } from './ui/Disclosure';
import { Num } from './ui/Num';
import { StatusPill } from './ui/StatusPill';
import { TimeAgo } from './ui/TimeAgo';

const Message = memo(function Message({ item }: { item: Activity }) {
  return (
    <article id={`activity-${activityKey(item)}`} className="message">
      <span className="message-mark" aria-hidden="true">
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
    <article className="result">
      <div className="result-top">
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
    <section className="outcome" aria-label="Terminal outcome">
      {session.state !== 'done' && (
        <div className={`notice ${session.state === 'failed' ? 'bad' : 'warn'}`}>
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
      {session.answer ? <Answer text={session.answer} /> : <p className="muted">No closing answer was recorded.</p>}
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
  const [allProblems, setAllProblems] = useState(false);
  const [info, setInfo] = useState(false);
  const [comparison, setComparison] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [stopNotice, setStopNotice] = useState('');
  const [jump, setJump] = useState(false);
  const [selected, setSelected] = useState<number>();
  const resolvedTarget = useRef<string | undefined>(undefined);
  const scroller = useRef<HTMLDivElement>(null);
  const sticky = useRef(live(session));
  const following = useRef(false);
  const wasLive = useRef(live(session));
  const [completion, setCompletion] = useState('');
  const anchor = useRef<{ node: Element; top: number } | null>(null);
  const rememberPosition = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    const top = el.getBoundingClientRect().top;
    const candidates = el.querySelectorAll('.brief, .session-strip, .shared-detail, .command, .message, .result');
    const node = [...candidates].find((node) => node.getBoundingClientRect().bottom > top);
    anchor.current = node ? { node, top: node.getBoundingClientRect().top } : null;
  }, []);
  const items = useMemo(() => {
    const story = steps(session.activity);
    const lastMessage = story.reduce((last, item, i) => (item.k === 'message' ? i : last), -1);
    return story.filter((item, i) => !(i === lastMessage && session.answer && item.t.trim() === session.answer.trim()));
  }, [session.activity, session.answer]);
  const current = items.filter((i) => i.k === 'command' && i.s === 'running').at(-1);
  const quiet = now - (session.last_activity_at ?? start(session));
  const elapsed = duration(end(session, now) - start(session));
  const jumpToLatest = useCallback((explicit = false) => {
    if (explicit) following.current = true;
    const el = scroller.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
      sticky.current = true;
      setJump(false);
    }
  }, []);
  const onCommand = useCallback((item: Activity) => {
    sticky.current = false;
    following.current = false;
    setJump(true);
    setSelected(item.n);
    const el = document.getElementById(`activity-${activityKey(item)}`);
    if (el instanceof HTMLDetailsElement) el.open = true;
    el?.scrollIntoView?.({ block: 'center', behavior: 'instant' });
    el?.querySelector('summary')?.focus({ preventScroll: true });
  }, []);
  useLayoutEffect(() => {
    if (sticky.current && (live(session) || wasLive.current || following.current)) jumpToLatest();
    else if (anchor.current?.node.isConnected && scroller.current) {
      scroller.current.scrollTop += anchor.current.node.getBoundingClientRect().top - anchor.current.top;
    }
    if (wasLive.current && !live(session))
      setCompletion(`Worker ${stateLabel(session).toLowerCase()}. Outcome is available at the top.`);
    wasLive.current = live(session);
    rememberPosition();
  }, [session.next, session.answer, session.activity, session.state, rememberPosition, session, jumpToLatest]);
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
  }, [commandTarget, items, onCommand]);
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
  }, [items, selected, onCommand, jumpToLatest]);
  async function stop() {
    if (stopping || disconnected) return;
    setStopping(true);
    try {
      const result = await api.stop(session.session_id);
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
  return (
    <div className="session-view">
      <header className="session-header">
        <div className="header-text">
          <a className="back meta" href="#/">
            ← Overview
          </a>
          <h1>{sessionTitle(session)}</h1>
          <div className="meta">
            <StatusPill row={session} /> · Started by
            <span title={session.owner_label}> {ownerLabel(session.owner_label)}</span>
          </div>
          <ul className="header-problems warn">
            {(allProblems ? session.problems : session.problems.slice(0, 3)).map((problem) => (
              <li key={problem} title={problem}>
                {reasonLabel(problem)}
              </li>
            ))}
            {session.problems.length > 3 && (
              <li>
                <button type="button" aria-expanded={allProblems} onClick={() => setAllProblems((value) => !value)}>
                  {allProblems ? 'Show less' : `+${session.problems.length - 3} more`}
                </button>
              </li>
            )}
          </ul>
          <p
            className="meta"
            title={`${session.harness} / ${session.actual_model || session.model}; ${session.effort}`}
          >
            <Icon name="model" />
            {modelLabel(session)} · {session.effort} effort · <Tokens row={session} />
          </p>
        </div>
        <div className="header-actions">
          {live(session) && (
            <a className="button" href={`#/watch/${session.session_id}`}>
              Watch
            </a>
          )}
          <button
            type="button"
            className="[&_.icon]:mr-0!"
            aria-label="Info"
            title="Info"
            aria-expanded={info}
            onClick={() => setInfo((value) => !value)}
          >
            <Icon name="read" />
          </button>
          {live(session) && (
            <button
              type="button"
              className="stop"
              disabled={disconnected || stopping || session.stop_requested}
              onClick={() => void stop()}
            >
              <Icon name="stop" />
              {stopping ? 'Sending stop…' : session.stop_requested ? 'Stop requested' : 'Stop'}
            </button>
          )}
        </div>
      </header>
      <div role="status" aria-live="polite">
        {stopNotice && <p className="notice">{stopNotice}</p>}
        {completion && <p className="completion-notice">{completion}</p>}
      </div>
      {live(session) && (
        <div className={`status-strip ${quiet >= 120 ? 'silent' : ''}`}>
          <div className="status-top">
            {!disconnected && quiet < 120 && <span className="dot pulse" aria-hidden="true" />}
            <strong title={`${end(session, now) - start(session)} seconds`}>
              {disconnected ? 'Last known state: ' : ''}
              {quiet >= 120
                ? `no activity for ${Math.floor(quiet / 60)} min`
                : session.state === 'launching'
                  ? now - start(session) >= 60
                    ? 'Still starting'
                    : 'Starting worker'
                  : 'Working'}{' '}
              · {elapsed}
            </strong>
            <span className="muted">
              {session.last_activity_at ? (
                <>
                  Last activity <TimeAgo at={session.last_activity_at} now={now} frozen={disconnected} />
                </>
              ) : (
                'No activity has been recorded yet.'
              )}
            </span>
          </div>
          {current && <p className="status-command">running: {current.t}</p>}
          {session.stop_requested && <p>Stop sent. Waiting for the worker to end.</p>}
        </div>
      )}
      <div
        className="conversation"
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
        <div className="reading">
          <Outcome session={session} />
          {info && (
            <section className="info-panel" aria-label="Session information">
              <h2>Session information</h2>
              <p>
                Session ID: {session.session_id} <CopyButton text={session.session_id} label="Copy session ID" />
              </p>
              {session.parent_id && (
                <p>
                  Parent ID: {session.parent_id} <CopyButton text={session.parent_id} label="Copy parent ID" />
                </p>
              )}
              <dl>
                {Object.entries(session)
                  .filter(([key]) => !['activity', 'brief', 'answer', 'turns', 'session_id', 'parent_id'].includes(key))
                  .map(([key, value]) => (
                    <div key={key}>
                      <dt>{name(key.replace(/_/g, ' '))}</dt>
                      <dd>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd>
                    </div>
                  ))}
              </dl>
            </section>
          )}
          <section className="brief">
            <h2 className="eyebrow">The brief</h2>
            <p>{session.brief || 'No brief was recorded.'}</p>
          </section>
          <SessionStrip session={session} now={now} onCommand={onCommand} />
          <Disclosure
            className="shared-detail"
            title="Compare on the shared clock"
            onToggle={(event) => setComparison(event.currentTarget.open)}
          >
            {comparison && <Swimlanes rows={overview.rows} now={now} session={session} onCommand={onCommand} />}
          </Disclosure>
          <section aria-label="Activity story">
            <h2 className="story-heading">Activity</h2>
            <Disclosure className="shortcut-hint" title="?" summaryLabel="Keyboard shortcuts">
              <p>
                <kbd>j</kbd> next command · <kbd>k</kbd> previous · <kbd>f</kbd> next failed · <kbd>End</kbd> latest
              </p>
              <p>Shortcuts pause while typing or selecting text.</p>
            </Disclosure>
            {commandTarget !== undefined &&
              !items.some((item) => item.k === 'command' && String(item.n) === commandTarget) && (
                <p className="notice warn" role="status">
                  Linked command is unavailable in the loaded recording.
                </p>
              )}
            {session.capped && (
              <p className="notice warn">Recording capped. Some activity is unavailable; gaps are unobserved.</p>
            )}
            {!items.length && <p className="muted">No activity has been recorded yet.</p>}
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
          {session.attempts && session.attempts.length > 0 && (
            <section className="spend-table" aria-label="Attempts">
              <table>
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
                  {session.attempts.map((attempt) => (
                    <tr key={JSON.stringify(attempt)}>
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
              </table>
            </section>
          )}
          <TurnChart session={session} />
          <footer className="plain-footer" title={`${end(session, now) - start(session)} seconds`}>
            {session.state === 'done'
              ? `Finished in ${elapsed}`
              : live(session)
                ? `Elapsed ${elapsed}`
                : `${stateLabel(session)} after ${elapsed}`}
            {quiet >= 120 && live(session) && <span>No new activity recorded; the worker may still be running.</span>}
          </footer>
        </div>
      </div>
      {jump && (
        <button type="button" className="jump" onClick={() => jumpToLatest(true)}>
          ↓ Jump to latest <kbd>End</kbd>
        </button>
      )}
    </div>
  );
}
