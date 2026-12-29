import { styles } from './styles';
import { Table } from './ui/Table';
import { duration, stateLabel, stateWord, name, sessionTitle, reasonLabel, modelDisplay,
  plural, exact, exactTime, groupLabel, tokenText } from './humanize';
import { Disclosure } from './ui/Disclosure';
import { StatusPill } from './ui/StatusPill';
import { CopyButton } from './ui/CopyButton';
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { Activity, Overview, Session } from './types';
import { api } from './api';
import { activityKey, conversations, end, failed, live, start, steps } from './model';
import { CommandRow, SafeMarkdown, SessionStrip, TurnChart, Usage } from './components';
const Message = memo(function Message({ item }: { item: Activity }) {
  // biome-ignore lint/a11y/noNoninteractiveTabindex: Focus exposes the message copy action.
  return <article id={`activity-${activityKey(item)}`} className="message my-6" tabIndex={0}>
    <SafeMarkdown text={item.t}/><div className="message-copy"><CopyButton text={item.t} label="Copy message"/></div>
  </article>;
});
function Answer({ text, recorded = false }: { text: string; recorded?: boolean }) {
  return <article className="result mb-6">
    <div className="mb-4 flex items-center justify-between gap-3"><h2>{recorded ? 'Recorded answer' : 'Answer'}</h2>
      <CopyButton text={text} label="Copy answer" visible/></div><SafeMarkdown text={text}/>
  </article>;
}
function Outcome({ session }: { session: Session }) {
  if (live(session)) return null;
  const reason = session.problems[0] || session.attempts?.at(-1)?.reason;
  // biome-ignore lint/a11y/noNoninteractiveTabindex: Deep links focus the terminal evidence.
  return <section id="terminal-error" tabIndex={-1} className="mb-6 grid gap-3" aria-label="Terminal outcome">
    {session.state !== 'done' && <p>{reason || 'No outcome detail was recorded.'}</p>}
    {session.answer ? <Answer text={session.answer} recorded={session.state !== 'done'}/>
      : <p className="text-dim">No closing answer was recorded.</p>}
    {session.state !== 'done' && <p>Ask your calling agent to retry or continue.</p>}
  </section>;
}
function Info({ session: s, overview, close }: { session: Session; overview: Overview; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.showModal();
    return () => { dialog.current?.close(); previous?.focus({ preventScroll: true }); };
  }, []);
  const conversation = conversations([...overview.rows.filter(row => row.session_id !== s.session_id), s])
    .find(group => group.workers.some(row => row.session_id === s.session_id))!;
  const fields = {
    Identity: { 'Session ID': <>{s.session_id} <CopyButton text={s.session_id} label="Copy session ID"/></>,
      Conversation: conversation.label,
      'Launcher ID': conversation.id && <>{conversation.id} <CopyButton text={conversation.id} label="Copy launcher ID"/></>,
      'Host session ID': s.host_session_id && <>{s.host_session_id}
        <CopyButton text={s.host_session_id} label="Copy host session ID"/></>, Host: s.host, Role: groupLabel(s.role, 'role') },
    Execution: { Harness: `${s.harness} ${s.harness_version || ''}`,
      Advisory: s.harness_update?.upgrade || s.harness_update?.pinned
        || (s.harness_update?.behind ? 'Update available' : null),
      'Requested model': s.requested, 'Actual model': s.actual_model || 'Unknown (execution unverified)',
      Effort: name(s.effort), Sandbox: s.sandbox,
      Started: exactTime(start(s)), Ended: s.ended_at == null ? null : exactTime(s.ended_at) },
    Usage: { Tokens: s.tokens && tokenText(s.tokens, exact),
      Completeness: s.usage_incomplete === true ? 'Incomplete (lower bound)' : s.usage_incomplete === false ? 'Complete' : 'Unknown' },
    Recording: { Directory: s.session_dir, Transcript: s.transcript.path || s.transcript.unavailable,
      Capped: s.capped ? 'Yes' : 'No' },
  };
  return <dialog ref={dialog} className="session-info" aria-label="Session information" onClose={close}>
    <header className="sticky top-0 flex items-center justify-between border-b bg-muted p-4"><h2>Session information</h2>
      <button type="button" onClick={close}>Close</button></header>
    <div className="p-4">
      {Object.entries(fields).filter(([group]) => group !== 'Usage' || s.tokens).map(([group, values]) =>
        <section key={group} className="my-6"><h2 className="mb-3">{group}</h2>
        <dl>{Object.entries(values).filter(([, value]) => value != null).map(([label, value]) =>
          <div key={label} className="info-field">
          <dt className="text-xs text-dim">{label}</dt><dd className="wrap-anywhere">{value || 'Unknown'}</dd></div>)}</dl></section>)}
      <Disclosure title="Raw fields"><pre>{JSON.stringify(s, null, 2)}</pre></Disclosure>
    </div>
  </dialog>;
}
export function SessionView({ session, overview, now, disconnected, commandTarget, back = '#/' }: {
  session: Session; overview: Overview; now: number; disconnected: boolean; commandTarget?: string; back?: string;
}) {
  const [info, setInfo] = useState(false), [confirmStop, setConfirmStop] = useState(false);
  const [stopSent, setStopSent] = useState(false), [stopping, setStopping] = useState(false);
  const [stopNotice, setStopNotice] = useState(''), [jump, setJump] = useState(false), [selected, setSelected] = useState<number>();
  const stopLock = useRef(false), stopWarning = useRef(false), resolvedTarget = useRef<string | undefined>(undefined);
  const scroller = useRef<HTMLDivElement>(null), sticky = useRef(live(session)), following = useRef(false);
  const wasLive = useRef(live(session)), [completion, setCompletion] = useState('');
  const readThrough = useRef(session.next), nodes = useRef<Element[]>([]);
  const anchor = useRef<{ node: Element; top: number } | null>(null);
  const rememberPosition = () => {
    const el = scroller.current;
    if (!el) return;
    const top = el.getBoundingClientRect().top;
    let low = 0, high = nodes.current.length;
    while (low < high) {
      const mid = (low + high) >>> 1;
      if (nodes.current[mid]!.getBoundingClientRect().bottom <= top) low = mid + 1; else high = mid;
    }
    const node = nodes.current[low];
    anchor.current = node ? { node, top: node.getBoundingClientRect().top } : null;
  };
  const items = useMemo(() => {
    const story = steps(session.activity), lastMessage = story.reduce((last, item, i) => item.k === 'message' ? i : last, -1);
    return story.filter((item, i) => !(i === lastMessage && session.answer && item.t.trim() === session.answer.trim()));
  }, [session.activity, session.answer]);
  const targetItem = commandTarget === 'latest' ? items.at(-1)
    : items.find(item => item.k === 'command' && (commandTarget === 'denied' ? item.reason === 'denied'
      : commandTarget === 'failed' ? failed(item) : String(item.n) === commandTarget));
  const current = items.filter(i => i.k === 'command' && i.s === 'running').at(-1);
  const unseen = jump && live(session) ? steps(session.activity.filter(item => item.n >= readThrough.current && item.t.trim())).length : 0;
  const quiet = now - (session.last_activity_at ?? start(session)), elapsed = duration(end(session, now) - start(session));
  const jumpToLatest = (explicit = false) => {
    if (explicit) following.current = true;
    const el = scroller.current;
    if (el) { el.scrollTop = el.scrollHeight; sticky.current = true; readThrough.current = session.next; setJump(false); }
  };
  const onCommand = (item: Activity) => {
    sticky.current = false; following.current = false; setJump(true); setSelected(item.n);
    const el = document.getElementById(`activity-${activityKey(item)}`);
    if (el instanceof HTMLDetailsElement) el.open = true;
    el?.scrollIntoView?.({ block: 'center', behavior: 'instant' });
    el?.querySelector('summary')?.focus({ preventScroll: true });
  };
// biome-ignore lint/correctness/useExhaustiveDependencies: Anchor only when evidence changes.
  useLayoutEffect(() => {
    const completed = wasLive.current && !live(session);
    if (sticky.current && !completed && !info && !window.getSelection()?.toString()
      && (live(session) || following.current)) jumpToLatest();
    else if (anchor.current?.node.isConnected && scroller.current) {
      scroller.current.scrollTop += anchor.current.node.getBoundingClientRect().top - anchor.current.top;
    }
    if (completed) {
      sticky.current = false; following.current = false;
      setCompletion(`Worker ${stateLabel(session).toLowerCase()}. Outcome is available at the top.`);
    }
    wasLive.current = live(session);
    nodes.current = [...scroller.current!.querySelectorAll('.brief, .metrics, .command, .message, .result')];
    rememberPosition();
  }, [session.next, session.answer, session.activity, session.state]);
// biome-ignore lint/correctness/useExhaustiveDependencies: Resolve incoming identity once when evidence arrives.
  useLayoutEffect(() => {
    if (commandTarget === undefined) { resolvedTarget.current = undefined; return; }
    if (resolvedTarget.current === commandTarget || info) return;
    const item = targetItem;
    if (item) {
      onCommand(item);
      if (item.k === 'message') document.getElementById(`activity-${activityKey(item)}`)?.focus({ preventScroll: true });
      resolvedTarget.current = commandTarget;
    } else if (commandTarget === 'error' || commandTarget === 'policy') {
      const el = document.getElementById(commandTarget === 'error' ? 'terminal-error' : 'policy-findings');
      if (el instanceof HTMLDetailsElement) el.open = true;
      el?.scrollIntoView?.({ block: 'center' });
      (el?.querySelector('summary') ?? el)?.focus({ preventScroll: true });
      if (el) resolvedTarget.current = commandTarget;
    }
  }, [commandTarget, items, info]);
// biome-ignore lint/correctness/useExhaustiveDependencies: Read current evidence and inspector state.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const editing = event.target instanceof Element && event.target.closest('input, textarea, select, [contenteditable]');
      if (info || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || editing || window.getSelection()?.toString()) return;
      if (event.key === 'End') { event.preventDefault(); jumpToLatest(true); return; }
      if (!['j', 'k', 'f'].includes(event.key)) return;
      const commands = items.filter(item => item.k === 'command'), focused = document.activeElement?.closest('.command');
      const index = commands.findIndex(item => focused ? focused.id === `activity-${activityKey(item)}` : item.n === selected);
      const target = event.key === 'f'
        ? [...commands.slice(index + 1), ...commands.slice(0, index + 1)].find(failed)
        : commands[index < 0 ? (event.key === 'k' ? commands.length - 1 : 0)
          : Math.max(0, Math.min(commands.length - 1, index + (event.key === 'j' ? 1 : -1)))];
      if (target) { event.preventDefault(); onCommand(target); }
    };
    addEventListener('keydown', onKey); return () => removeEventListener('keydown', onKey);
  }, [items, selected, info]);
  async function stop() {
    if (stopLock.current || stopSent || session.stop_requested || disconnected || !live(session)) return;
    stopLock.current = true; setStopping(true);
    try {
      const result = await api.stop(session.session_id); setStopSent(true);
      stopWarning.current = !!result.survivors.length || result.uncertain;
      setStopNotice(result.survivors.length
        ? `Stop sent, but ${plural(result.survivors.length, 'process', 'processes')} survived: ${result.survivors.join(', ')}.`
        : result.uncertain ? 'Stop sent, but the processes could not be verified.' : 'Stop sent. Waiting for the worker to end.');
    } catch (error) { setStopNotice(`Stop failed: ${error instanceof Error ? error.message : 'unknown error'}`); }
    finally { stopLock.current = false; setStopping(false); }
  }
  return <div className="session flex min-h-0 flex-1 flex-col">
    <header className="shrink-0 border-b px-4 py-3"><div className="mx-auto max-w-[880px]">
      <div className="flex items-start gap-2"><a href={back} aria-label={back === '#/history' ? 'Back to History' : 'Overview'}
        title="Back" className="shrink-0 p-1">←</a><h1 className="min-w-0 flex-1">{sessionTitle(session)}</h1>
        <div className="session-actions flex shrink-0 items-center gap-2 text-xs">
          {live(session) && <a className="p-2" title="Watch" aria-label="Watch" href={`#/watch/${session.session_id}`}>Watch</a>}
          <button type="button" aria-label="Info" title="Info" aria-expanded={info} onClick={() => setInfo(true)}>Info</button>
          {!session.read_only && <>{live(session) && <button type="button" className="text-destructive"
            disabled={disconnected || stopping || stopSent || session.stop_requested}
            onClick={event => { if (event.detail < 2) setConfirmStop(true); }}>
            {stopping ? 'Sending stop…' : stopSent || session.stop_requested ? 'Stop requested' : 'Stop'}</button>}
          {live(session) && confirmStop && !stopSent && !session.stop_requested && <span className="flex gap-2">
            <button type="button" disabled={disconnected || stopping} onClick={() => void stop()}>Stop?</button>
            <button type="button" onClick={() => setConfirmStop(false)}>Cancel</button></span>}</>}
        </div></div>
      <div className={`mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 ${styles.meta}`}><StatusPill row={session}/>
        <span title={`${end(session, now) - start(session)} seconds`}>{elapsed}</span>
        <span className="session-model">
          {modelDisplay(session.actual_model || session.model, session.harness)}</span>
        <Usage row={session}/>
        {live(session) && quiet >= 120
          && <span className="text-warning">{disconnected && 'Last known: '}No activity for {duration(quiet)}</span>}
        {session.lane_name && <span className="wrap-anywhere">Lane: {session.lane_name} · Route: {session.route || 'Unknown'}</span>}
        {session.harness_version && <span title={session.harness_update?.upgrade || undefined}>
          {session.harness} {session.harness_version}
          {session.harness_update?.pinned ? ` · pinned ${session.harness_update.pinned}`
            : session.harness_update?.behind && ' · behind'}</span>}
      </div></div></header>
    <div role="status" aria-live="polite"><span className="sr-only">{completion}</span>
      {stopNotice && (live(session) || stopWarning.current) && <p className={styles.notice}>{stopNotice}</p>}</div>
    <div className="conversation min-h-0 flex-1 overflow-auto overscroll-contain px-4 py-6 [overflow-anchor:none]"
      ref={scroller} onScroll={() => {
        const el = scroller.current;
        if (el) {
          sticky.current = (live(session) || following.current) && el.scrollHeight - el.scrollTop - el.clientHeight < 60;
          if (sticky.current) readThrough.current = session.next;
          setJump(live(session) ? !sticky.current : el.scrollTop > 0); rememberPosition();
        }
      }}><div className="reading mx-auto w-full max-w-[880px]">
      <Outcome session={session}/>
      {commandTarget === 'policy' && <Disclosure id="policy-findings" title="Policy findings" open>
        <pre>{session.problems.filter(p => p.startsWith('command policy findings:')).join('\n')}</pre></Disclosure>}
      <Disclosure className="brief mb-4 py-2" title="Brief"><p className="mt-2 whitespace-pre-wrap wrap-anywhere">
        {session.brief || 'No brief was recorded.'}</p></Disclosure>
      <Disclosure className="metrics mb-6 pb-3 text-xs" title="Timing and metrics">
        <SessionStrip session={session} now={now} onCommand={onCommand}/>
        {!!session.attempts?.length && <Table label="Attempts"><caption>Every attempt</caption><thead><tr>
          {['Harness', 'Model', 'State', 'Reason', 'Tokens'].map(label => <th key={label} scope="col">{label}</th>)}
        </tr></thead><tbody>{session.attempts.map((attempt, i) => <tr
          /* biome-ignore lint/suspicious/noArrayIndexKey: Recorded order. */ key={i}>
          <td>{name(attempt.harness)}</td><td title={attempt.model}>{modelDisplay(attempt.model, attempt.harness)}</td>
          <td title={attempt.state}>{stateWord(attempt.state)}</td>
          <td title={attempt.reason ?? undefined}>{reasonLabel(attempt.reason)}</td>
          <td>{tokenText(attempt.tokens)}
            {attempt.usage_incomplete === true ? ' · incomplete (lower bound)' : ''}</td></tr>)}</tbody></Table>}
        <TurnChart session={session}/>
      </Disclosure>
      <section aria-label="Activity story"><h2 className="mr-3 mb-3 inline-block">Activity</h2>
        <Disclosure className="mb-3 inline-block text-xs" title="Keyboard shortcuts" summaryLabel="Keyboard shortcuts">
          <p><kbd>j</kbd> next command · <kbd>k</kbd> previous · <kbd>f</kbd> next failed · <kbd>End</kbd> latest</p>
</Disclosure>
        {commandTarget !== undefined && !targetItem && !['error', 'policy'].includes(commandTarget)
          && <p className={`${styles.notice} text-warning`} role="status">Linked command is unavailable in the loaded recording.</p>}
        {session.capped && <p className={`${styles.notice} text-warning`}>
          Recording capped. Some activity is unavailable; gaps are unobserved.</p>}
        {!items.length && <p className="text-dim">{live(session) ? 'Waiting for activity.' : 'No activity has been recorded yet.'}</p>}
        {items.map(item => item.k === 'command' ? <CommandRow key={activityKey(item)} item={item} offset={start(session)}
          sessionId={session.session_id} selected={item.n === selected} now={now}/> : <Message key={activityKey(item)} item={item}/>)}
      </section>{live(session) && session.answer && <Answer text={session.answer}/>}
    </div></div>
    {(jump || completion) && <div className="session-follow shrink-0 border-t px-4 py-2 text-xs">
      <div className="mx-auto flex max-w-[880px] items-center justify-between gap-3">
        <code className="min-w-0 flex-1 truncate">{live(session) && current?.t}</code>
        {unseen > 0 && <span role="status" className="shrink-0">{plural(unseen, 'new activity', 'new activities')}</span>}
        <button type="button" onClick={() => {
          if (live(session)) jumpToLatest(true); else { scroller.current!.scrollTop = 0;
            document.getElementById('terminal-error')?.focus({ preventScroll: true });
            sticky.current = false; setCompletion(''); setJump(false); }
        }}>{live(session) ? 'Latest' : 'View result'}</button></div></div>}
    {info && <Info session={session} overview={overview} close={() => setInfo(false)}/>}
  </div>;
}
