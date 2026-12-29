import { paneButton } from './pane-button'
import { atom, read, update } from 'claude-code'
import { registerLab } from './lab'
import { tokens } from './theme'
import { paneGrid as grid, limitRing } from './pane-graphics'
import type { EngineInterface, Register, Timer } from 'claude-code'
import type { Feed, Row, View, Reader } from '../types'
import { rowColor, modelAlias, age, working, licenceColor, newTokens, limitCaption, count, paneRows, statusText, ownerLabel } from './format'
import { sessionReader } from './session-reader'
import { paneDisplay, paneFrame, licenceReading } from './pane-display'


const PANE = 'delegate'
// Shape is the persisted value contract: mismatches read the initial value, never migrate old snapshots or view state.
const feed = atom({ plugin: 'iorlas-delegate', key: 'feed' } as const, { snapshot: null, error: false, tick: 0 } as Feed, {
  shape: 'feed-12'
})
const view = atom({ plugin: 'iorlas-delegate', key: 'view' } as const, {
  more: false, finished: 10, timeline: 20, selected: null, licence: null, reader: null, tailSession: null, promptOpen: false, answerOpen: false
} as View, {
  shape: 'view-9'
})
const loadTail = async ($: any, row: Row, before?: number, part?: 'prompt' | 'answer', offset = 0) => {
  const id = row.session_id
  try {
    const argv = ['/bin/sh', `${$.plugin.root}/launch.sh`, 'feed', 'tail', '--session', id]
    if (before != null) argv.push('--before', String(before))
    if (part) argv.push('--part', part, '--offset', String(offset))
    const result = await $.process.run(argv, { env: await $.process.hookEnv(), timeoutMs: 30000 })
    if (result.exitCode || result.isStdoutTruncated) throw Error('reader unavailable')
    const reader: Reader = JSON.parse(result.stdout)
    if (!Array.isArray(reader.items) || !reader.prompt || !reader.answer) throw Error('invalid reader')
    const merge = (old: View): View => {
      if (old.selected !== id) return old
      const previous = old.reader
      const merged = part && previous ? { ...previous, [part]: {
        text: previous[part].text + reader[part].text, next: reader[part].next } } : before != null && previous ?
        { ...previous, items: [...previous.items, ...reader.items.filter((r) => !previous.items.some((p) => p.id === r.id))],
          earlier: reader.earlier } : { ...reader,
          prompt: old.promptOpen && previous ? previous.prompt : reader.prompt,
          answer: old.answerOpen && previous && old.tailSession === `${id}:${row.state}` ? previous.answer : reader.answer,
          items: old.timeline > 20 && previous ? [...reader.items,
            ...previous.items.filter((p) => !reader.items.some((r) => r.id === p.id))] : reader.items,
          earlier: old.timeline > 20 && previous ? previous.earlier : reader.earlier }
      return { ...old, timeline: before != null ? old.timeline + 20 : old.timeline, reader: merged, tailSession: `${id}:${row.state}` }
    }
    const held = await read($, view)
    if (JSON.stringify(held) !== JSON.stringify(merge(held))) await update($, view, merge)
  } catch { /* Keep the last usable reader on transient process failures. */ }
}

let timer: Timer | undefined
let generation = 0
let busy = false
let latest: Feed | undefined
let refresh: (() => Promise<void>) | undefined
const stop = () => {
  timer?.cancel()
  timer = undefined
  generation++
}
const start = async ($: EngineInterface) => {
  if (timer) return
  const current = ++generation
  const openedAt = (await $.clock.now()) / 1000
  const visit = await $.store.get('pane-visit') as { since: number; last: number } | null
  const since = visit ? openedAt - visit.last >= 1800 ? visit.last : visit.since : openedAt - 86400
  const recordVisit = async () => { await $.store.set('pane-visit', { since, last: (await $.clock.now()) / 1000 }) }
  await recordVisit()
  latest = await read($, feed)
  const publish = async () => {
    if (current !== generation) return
    const clock = (await $.clock.now()) / 1000
    const old = await read($, feed), state = await read($, view)
    const sample = latest ?? old
    if (paneDisplay(sample, state, clock) === paneDisplay(old, state, old.tick)) return
    const { now, stale } = paneFrame(sample, clock)
    await update($, feed, () => ({ snapshot: sample.snapshot ? { ...sample.snapshot, now } : null,
      error: stale, tick: clock }))
  }
  refresh = async () => {
    if (busy) return
    busy = true
    try {
      const seen = ((await $.store.get('pane-ack')) ?? {}) as Record<string, boolean>
      const argv = ['/bin/sh', `${$.plugin.root}/launch.sh`, 'feed', 'snapshot', '--since', String(since),
        '--ack', Object.keys(seen).join(',')]
      const usage = await $.session.usage().catch(() => null)
      if (usage) argv.push('--usage', `${usage.context?.percent ?? ''}:`)
      for (const w of usage?.rateLimits ?? []) {
        const reset = Date.parse(w.resetsAt ?? '') / 1000
        if (['five_hour', 'seven_day'].includes(w.kind) && Number.isFinite(reset))
          argv.push('--limit', `claude:${w.kind}:${w.percentUsed}:${reset}`)
      }
      const result = await $.process.run(argv, {
        env: await $.process.hookEnv(),
        timeoutMs: 30000
      })
      if (result.exitCode || result.isStdoutTruncated) throw Error('snapshot unavailable')
      const snapshot = JSON.parse(result.stdout)
      if (
        snapshot.type !== 'snapshot' || !Array.isArray(snapshot.rows) ||
        !Array.isArray(snapshot.limits) || !Array.isArray(snapshot.licences) ||
        !snapshot.verdict || !snapshot.blind
      )
        throw Error('invalid snapshot')
      if (current === generation) {
        const sampledTick = (await $.clock.now()) / 1000
        latest = { snapshot, error: false, tick: sampledTick }
        await publish()
      }
    } catch {
      if (current === generation) {
        latest = { ...await read($, feed), error: true }
        await publish()
      }
    } finally {
      busy = false
    }
  }
  let seconds = 0
  timer = $.clock.every(1000, async () => {
    if (current !== generation) return
    if (++seconds % 3 === 0) {
      await recordVisit()
      await refresh?.()
      const state = await read($, view), data = await read($, feed)
      const row = data.snapshot?.rows.find((r) => r.session_id === state.selected)
      if (row && (working(row) || state.tailSession !== `${row.session_id}:${row.state}`)) await loadTail($, row)
    }
    await publish()
  })
  await refresh?.()
}

export const register: Register = (on) => {
  registerLab(on)
  on('ui.open', { id: PANE }, async ($, e, next) => {
    const opened = await next(e)
    if (opened.value?.isPlaced) await start($)
    return opened
  })
  on('ui.close', { id: PANE }, async (_, e, next) => {
    const closed = await next(e)
    if (!closed?.deny) stop()
    return closed
  })
  on('session.end', async (_, e, next) => {
    stop()
    return next(e)
  })
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'delegate-pane', description: 'Show Delegate sessions' })
    await $.command.register({ name: 'delegate-lab', description: 'Show static Delegate design samples' })
    // Reload cancels module timers but preserves the host's pane placement.
    if ((await $.ui.panes()).some((pane) => pane.id === PANE && pane.isPlaced)) await start($)
    else if (e.surface === 'desktop' && e.isInteractive) await $.ui.open({ id: PANE, title: 'Delegate' })
    return next(e)
  })
  on('command.run', { command: 'delegate-pane' }, async ($) => {
    await $.ui.open({ id: PANE, title: 'Delegate' })
    return { text: 'Delegate pane opened.' }
  })
  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Svg } = $.ui.resolve(e)
    const Button = paneButton($, e)
    // Polls renew freshness even when identical visible values need no state publication.
    const published = await read($, feed), data = latest ?? published, snap = data.snapshot
    const clock = (await $.clock.now()) / 1000
    const { stale, blind, now } = paneFrame(data, clock)
    const state = await read($, view)
    const sessionId = await $.session.id()
    const rows = snap?.rows ?? []
    const verdict = stale ? snap?.blind ?? { level: 'blind' as const, reasons: [],
      headline: `No fresh data · as of ${new Date(clock * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
    } : snap?.verdict
    const select = async (id: string) => {
      const row = rows.find((r) => r.session_id === id)
      if (state.selected === id && row && (row.failed || row.verification_text.includes('rejected'))) {
        // Acknowledge on close so an older failure cannot leave the capped list while its reader is open.
        // Compare-and-set preserves inspections made by another open Claude session.
        while (true) {
          const held = await $.store.get('pane-ack', { isVersioned: true })
          const value = { ...((held.value as Record<string, boolean>) ?? {}), [row.session_id]: true }
          if ((await $.store.set('pane-ack', value, { ifVersion: held.version })).isSet) break
        }
      }
      await update($, view, (old) => ({ ...old, selected: old.selected === id ? null : id,
        reader: null, timeline: 20, tailSession: null, promptOpen: false, answerOpen: false }))
      if (state.selected !== id && row) await loadTail($, row)
      await refresh?.()
    }
    const listing = paneRows(rows, state.finished)
    const renderRow = (r: Row) => {
      const selected = state.selected === r.session_id
      return <Box key={`scope:${r.session_id}`} flexDirection="column">
          <Button key={r.session_id} plain onPress={() => select(r.session_id)}>
            <Box key={`row:${r.session_id}`} flexDirection="row" gap={grid.gap} height={e.surface === 'terminal' ? 1 : grid.height}
              width="100%" alignItems="center">
              <Box width={grid.status} height={e.surface === 'terminal' ? 1 : grid.height} flexShrink={0} flexDirection="column" justifyContent="center" alignItems="flex-start">
                <Text color={rowColor(r)} size="caption" maxLines={1} wrap="truncate-end">{statusText(r)}</Text></Box>
              <Box width={0} minWidth={0} flexGrow={1} flexShrink={1} overflow="hidden">
                <Text maxLines={1} wrap="truncate-end" color={selected ? tokens.accent : tokens.text}>
                  {r.parent_id !== sessionId && <Text color={tokens.muted}>[{ownerLabel(r)}] </Text>}
                  {r.title || r.session_id.slice(0, 8)}</Text></Box>
              <Box width={grid.model} flexShrink={0}>
                <Text color={tokens.muted} maxLines={1} wrap="truncate-end">{modelAlias(r)}</Text></Box>
              <Box key={`token-count:${r.session_id}`} width={grid.tokens} flexShrink={0}
                flexDirection="column" alignItems="flex-end"><Text color={tokens.text} tabular maxLines={1} wrap="truncate-end">
                  {newTokens(r) == null ? '' : count(newTokens(r))}</Text></Box>
              <Box width={grid.age} flexShrink={0} flexDirection="column" alignItems="flex-end">
                <Text color={tokens.muted} tabular maxLines={1} wrap="truncate-end">
                  {age(working(r) ? r.started_at : r.ended_at ?? r.updated_at ?? r.created_at, now)}</Text></Box>
            </Box></Button>
          {selected && sessionReader($, e, r, state, now, grid.status + grid.gap,
            async (part) => { await update($, view, (old) => part === 'prompt' ?
              { ...old, promptOpen: !old.promptOpen } : { ...old, answerOpen: !old.answerOpen }) },
            async (part) => { await loadTail($, r, part ? undefined : state.reader?.earlier ?? undefined,
              part, part ? state.reader?.[part].next ?? 0 : 0) })}

        </Box>
    }
    const firstSection = listing.running.length ? 'Running' : listing.attention.length ? 'Needs you' : 'Finished'
    const heading = (name: string) => <Box key={`section:${name}`} flexDirection="row" gap={1} paddingTop={1} alignItems="center">
      <Box minWidth={0} flexGrow={1}><Text weight="semibold">{name}</Text></Box>
      {name === firstSection && !blind && snap?.session_usage?.context_percent != null &&
        <Box key="chat-context"><Text size="caption" color={snap.session_usage.context_color === 'muted' ? tokens.muted : snap.session_usage.context_color ?? tokens.muted}>
          this chat {snap.session_usage.context_percent}% full</Text></Box>}
    </Box>
    const renderSessions = () => <Box key="sessions" flexDirection="column">
      {listing.running.length > 0 && heading('Running')}
      {listing.running.map(renderRow)}
      {listing.attention.length > 0 && heading('Needs you')}
      {listing.attention.map(renderRow)}
      {listing.ended.length > 0 && heading('Finished')}
      {listing.ended.map(renderRow)}
      {listing.hidden > 0 && <Button key="show-finished" plain label={`Show ${listing.hidden} more`}
        onPress={() => update($, view, (old) => ({ ...old, finished: old.finished + listing.hidden }))} />}
    </Box>
    const renderLicences = () => {
      try {
        const reading = (source: string) => licenceReading(snap, source, stale)
        const licences = [...snap?.licences ?? []].sort((a, b) => Number(!!reading(b.source)) - Number(!!reading(a.source)))
        const detail = licences.find((p) => p.source === state.licence && reading(p.source))
        return <Box key="limits" flexDirection="column" width="100%" minWidth={0}>
          <Box key="limit-slots" flexDirection="row" flexWrap="nowrap" gap={1}>
            {licences.map((licence) => {
              const limit = reading(licence.source)
              const pressured = !!limit && (limit.used_pct >= 100 || (limit.projected_pct ?? 0) >= 100)
              return <Box key={`limit-slot:${licence.source}`} width={0} flexGrow={1} minWidth={0} minHeight={e.surface === 'desktop' ? 5 : 3}>
                <Button key={`licence:${licence.source}`} plain
                onPress={() => update($, view, (old) => ({ ...old,
                  licence: !limit || old.licence === licence.source ? null : licence.source }))}>
                <Box width="100%" minWidth={0} flexDirection="column" alignItems="flex-start">
                  {e.surface === 'desktop' ? <Svg source={limitRing(limit?.used_pct ?? null, pressured, true)}
                    alt={`${licence.name} ${limit ? limit.used_pct + '%' : 'no data'}`}
                    width={36} height={36} isInteractive={false} /> :
                    <Text color={tokens.muted}>{limit ? limit.used_pct + '%' : '–'}</Text>}
                  <Text color={limit ? licenceColor(licence) : tokens.muted} size="caption" maxLines={1}>{licence.name}</Text>
                  <Box key={`limit-caption:${licence.source}`}><Text color={pressured ? tokens.error : tokens.muted} size="caption" maxLines={1} wrap="truncate-end">{limitCaption(limit, now)}</Text></Box>
                </Box>
                </Button>
              </Box>
            })}
          </Box>
          {detail && <Text color={licenceColor(detail)}>{detail.detail}</Text>}
        </Box>
      } catch {
        return null
      }
    }
    const renderVerdict = () => {
      try {
        return verdict && ['problem', 'watch', 'blind'].includes(verdict.level) ? <Box key="verdict" flexDirection="column">
          <Text size="caption" weight="semibold"
            color={{ problem: tokens.error, watch: tokens.warning, working: tokens.accent, clear: tokens.success, blind: tokens.muted }[verdict.level]}>
            {(e.surface === 'desktop' ? { problem: '🔴', watch: '🟡', working: '🟠', clear: '🟢', blind: '⚪' } :
              { problem: '✕', watch: '!', working: '…', clear: '✓', blind: '○' })[verdict.level]} {verdict.headline}
          </Text>
          {verdict.reasons.length > 0 && <Button key="reasons" plain label={`${state.more ? '▾' : '▸'} ${verdict.reasons.length} more`}
            onPress={() => update($, view, (old) => ({ ...old, more: !old.more }))} />}
          {state.more && verdict.reasons.map((reason, i) => reason.session_id ?
            <Button key={`reason:${i}`} plain label={reason.text} onPress={() => select(reason.session_id!)} /> :
            <Text dimColor>{reason.text}</Text>)}
        </Box> : !snap ? <Text dimColor>Loading Delegate sessions…</Text> : null
      } catch {
        return <Text dimColor>{e.surface === 'desktop' ? '⚪' : '○'} {snap?.blind.headline}</Text>
      }
    }
    return (
      <Box key="pane-layout" flexDirection="column" gap={1} paddingX={grid.inset}>
        <Box flexDirection="column">
          {snap?.machine_status && <Text size="caption" dimColor>{snap.machine_status}</Text>}
          {renderVerdict()}
          {renderLicences()}
        </Box>
        {renderSessions()}
      </Box>
    )
  })
}
