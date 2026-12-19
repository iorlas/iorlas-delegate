import { atom, read, update } from 'claude-code'
import type { Register, Timer } from 'claude-code'
import type { Feed, Row, View } from '../types'
import {
  appearance,
  compact,
  cost,
  counts,
  elapsed,
  relative,
  timestamp,
  tokens,
  working,
  shownTokens,
  dashboard,
  pressingLimit,
  limitLine,
  dimensions,
  timeline,
  timelineRows,
  ownerName,
  rowDetail,
  attentionKey
} from './format'

const PANE = 'delegate'
// Shape is the persisted value contract: mismatches read the initial value, never migrate old snapshots or view state.
const feed = atom({ plugin: 'iorlas-delegate', key: 'feed' } as const, { snapshot: null, error: false, tick: 0 } as Feed, {
  shape: 'feed-6'
})
const view = atom({ plugin: 'iorlas-delegate', key: 'view' } as const, { groups: {}, older: {}, selected: null, tab: 'Sessions' } as View, {
  shape: 'view-3'
})
const groupKey = (r: Row) => JSON.stringify([r.host, r.parent_id ?? r.owner_label])
const tick = atom({ plugin: 'iorlas-delegate', key: 'tick' } as const, 0)
const sections = [
  ['NEEDS ATTENTION', 'NEEDS YOU'],
  ['ACTIVE', 'WORKING'],
  ['RECENT', 'COMPLETED']
] as const

export const register: Register = (on) => {
  let timer: Timer | undefined
  let generation = 0
  let busy = false
  let nativeLimits = false
  const stop = () => {
    timer?.cancel()
    timer = undefined
    generation++
  }
  on('ui.open', { id: PANE }, async ($, e, next) => {
    const opened = await next(e)
    if (!opened.value?.isPlaced || timer) return opened
    const current = ++generation
    let hasCodex = false
    let limitsBusy = false
    const refreshLimits = async () => {
      if (!nativeLimits || !hasCodex || limitsBusy || current !== generation) return
      limitsBusy = true
      try {
        await $.process.run(['/bin/sh', `${$.plugin.root}/launch.sh`, 'feed', 'limits', '--refresh'], {
          env: await $.process.hookEnv(), timeoutMs: 15000
        })
      } catch {
        // Collection is optional; the snapshot's observation timestamp continues to show staleness.
      } finally {
        limitsBusy = false
      }
    }
    const refresh = async () => {
      if (busy) return
      busy = true
      try {
        const result = await $.process.run(['/bin/sh', `${$.plugin.root}/launch.sh`, 'feed', 'snapshot'], {
          env: await $.process.hookEnv(),
          timeoutMs: 30000
        })
        if (result.exitCode || result.isStdoutTruncated) throw Error('snapshot unavailable')
        const snapshot = JSON.parse(result.stdout)
        if (
          snapshot.type !== 'snapshot' || !Array.isArray(snapshot.rows) ||
          !Array.isArray(snapshot.limits) || !Array.isArray(snapshot.corrupt)
        )
          throw Error('invalid snapshot')
        if (current === generation) {
          hasCodex = snapshot.limits.some((limit: { source: string }) => limit.source === 'codex')
          const sampledTick = (await $.clock.now()) / 1000
          await update($, feed, () => ({ snapshot, error: false, tick: sampledTick }))
        }
      } catch {
        if (current === generation) await update($, feed, (old) => ({ ...old, error: true }))
      } finally {
        busy = false
      }
    }
    let seconds = 0
    timer = $.clock.every(1000, async () => {
      const currentTime = (await $.clock.now()) / 1000
      if (current !== generation) return
      await update($, tick, () => currentTime)
      if (++seconds % 3 === 0) await refresh()
      if (seconds % 300 === 0) void refreshLimits()
    })
    await refresh()
    void refreshLimits()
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
    nativeLimits = e.surface === 'desktop' || e.surface === 'terminal'
    await $.command.register({ name: 'delegate-pane', description: 'Show Delegate sessions' })
    if (e.surface === 'desktop' && e.isInteractive) await $.ui.open({ id: PANE, title: 'Delegate' })
    return next(e)
  })
  on('command.run', { command: 'delegate-pane' }, async ($) => {
    await $.ui.open({ id: PANE, title: 'Delegate', focus: true })
    return { text: 'Delegate pane opened.' }
  })
  on('ui.key', { component: 'Pane', requestId: PANE, key: 'escape' }, async ($, e, next) => {
    if (!(await read($, view)).selected) return next(e)
    await update($, view, (old) => ({ ...old, selected: null }))
    return {}
  })
  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const { snapshot: snap, error, tick: sampledTick } = await read($, feed)
    const frame = await read($, tick)
    const now = (snap?.now ?? 0) + Math.max(0, frame - sampledTick)
    const state = await read($, view)
    const seen = ((await $.store.get('pane-seen')) ?? {}) as Record<string, boolean>
    const sessionId = await $.session.id()
    const rows = (snap?.rows ?? []).map((r) =>
      r.section === 'NEEDS ATTENTION' && seen[attentionKey(r)] ? { ...r, section: 'RECENT' as const } : r
    )
    const quiet = !!snap && rows.length > 0 && !rows.some((r) => working(r) || r.section === 'NEEDS ATTENTION')
    const finished = rows.reduce<number | null>((last, r) => (r.ended_at == null ? last : Math.max(last ?? r.ended_at, r.ended_at)), null)
    const select = async (id: string) => {
      const row = rows.find((r) => r.session_id === id)
      if (row?.section === 'NEEDS ATTENTION') {
        // Compare-and-set preserves inspections made by another open Claude session.
        while (true) {
          const held = await $.store.get('pane-seen', { isVersioned: true })
          const value = { ...((held.value as Record<string, boolean>) ?? {}), [attentionKey(row)]: true }
          if ((await $.store.set('pane-seen', value, { ifVersion: held.version })).isSet) break
        }
      }
      await update($, view, (old) => ({ ...old, selected: old.selected === id ? null : id }))
    }
    const renderRow = (r: Row) => {
      const style = appearance(r, now, e.surface === 'desktop')
      const selected = state.selected === r.session_id
      const detail = rowDetail(r, now)
      return (
        <Box flexDirection="column" paddingY="xs">
          <Button key={r.session_id} plain onPress={() => select(r.session_id)}>
            <Box flexDirection="column">
              <Box flexDirection="row" gap={1}>
                <Text color={style.color}>
                  {style.glyph}
                  {r.attempts > 1 ? (e.surface === 'desktop' ? ' 🔁' : ' ↻') : ''}
                </Text>
                <Box flexGrow={1} flexShrink={1} minWidth={0}>
                  <Text wrap="truncate-end" maxLines={1} weight={selected ? 'semibold' : 'regular'}>
                    {selected ? '▾ ' : ''}
                    {r.title || r.session_id.slice(0, 8)}
                  </Text>
                </Box>
                <Text color={working(r) ? style.color : undefined} dimColor={!working(r)} tabular>
                  {working(r)
                    ? r.started_at == null
                      ? '—'
                      : elapsed(now - r.started_at)
                    : relative(r.ended_at ?? r.updated_at ?? r.created_at, now)}
                </Text>
              </Box>
              <Box flexDirection="row">
                {detail.activity && (
                  <Text color={working(r) ? style.color : undefined} dimColor={!working(r)} tabular wrap="truncate-end" maxLines={1}>
                    {detail.activity}
                  </Text>
                )}
                <Text dimColor tabular wrap="truncate-end" maxLines={1}>
                  {detail.activity ? ' · ' : ''}{detail.metadata}
                </Text>
              </Box>
            </Box>
          </Button>
          {selected && (
            <Box flexDirection="column" borderStyle="round" borderColor={style.color} padding={1}>
              <Text color={style.color}>
                {style.glyph} {r.state} · {r.harness ?? '—'} / {r.actual_model || r.model || 'default'}
              </Text>
              <Text dimColor>
                Attempts: {r.attempts} · Requested alias: {r.requested || '—'} · ID {r.session_id.slice(0, 8)}
              </Text>
              <Text tabular>
                Started {timestamp(r.started_at)} · ended {timestamp(r.ended_at)}
              </Text>
              <Text tabular>
                Duration{' '}
                {r.started_at == null || (r.ended_at == null && !working(r)) ? '—' : elapsed((r.ended_at ?? now) - r.started_at)}
              </Text>
              <Text tabular>
                {tokens(r.tokens)} · {compact(r.tokens.reasoning)} reasoning{r.usage_incomplete ? ' · incomplete' : ''}
              </Text>
              <Text tabular>
                Cost {cost(r.cost_usd)} · {r.cost_source}
              </Text>
              {r.problems.slice(0, 5).map((problem) => (
                <Text color="warning">{problem}</Text>
              ))}
              <Text dimColor>Verification: {r.verification_text || '—'}</Text>
              <Text dimColor>Esc or click again to close</Text>
              <Button key={`close:${r.session_id}`} plain label="Close details" onPress={() => select(r.session_id)} />
            </Box>
          )}
        </Box>
      )
    }
    const renderSessions = () => {
      try {
        const groups = new Map<string, Row[]>()
        for (const row of rows) {
          const key = groupKey(row)
          if (!groups.has(key)) groups.set(key, [])
          groups.get(key)!.push(row)
        }
        return (
          <Box flexDirection="column">
            {[...groups].map(([key, members]) => {
              const open =
                state.groups[key] ??
                members.some(
                  (r) =>
                    r.parent_id === sessionId || r.state === 'running' || r.section === 'NEEDS ATTENTION' || r.session_id === state.selected
                )
              return (
                <Box flexDirection="column">
                  <Button
                    key={`group:${key}`}
                    plain
                    onPress={() => update($, view, (old) => ({ ...old, groups: { ...old.groups, [key]: !open } }))}
                  >
                    <Text weight="semibold" wrap="truncate-end" maxLines={1}>
                      {open ? '▾' : '▸'} {ownerName(members[0]!, sessionId)} · {counts(members)}
                    </Text>
                  </Button>
                  {sections.map(([section, label]) => {
                    const all = members
                      .filter((r) => r.section === section)
                      .sort(
                        (a, b) =>
                          (section === 'ACTIVE'
                            ? (a.created_at ?? 0) - (b.created_at ?? 0)
                            : (b.ended_at ?? b.updated_at ?? b.created_at ?? 0) - (a.ended_at ?? a.updated_at ?? a.created_at ?? 0)) ||
                          a.session_id.localeCompare(b.session_id)
                      )
                    const visible = all.filter(
                      (r, i) =>
                        r.session_id === state.selected ||
                        r.section === 'NEEDS ATTENTION' ||
                        (open && (section !== 'RECENT' || state.older[key] || i < 5))
                    )
                    const hidden = all.length - visible.length
                    return (
                      visible.length > 0 && (
                        <Box flexDirection="column">
                          <Text dimColor>
                            {label} · {all.length}
                          </Text>
                          {visible.map(renderRow)}
                          {open && section === 'RECENT' && hidden > 0 && (
                            <Button
                              key={`older:${key}`}
                              plain
                              label={`+${hidden} older`}
                              onPress={() => update($, view, (old) => ({ ...old, older: { ...old.older, [key]: true } }))}
                            />
                          )}
                        </Box>
                      )
                    )
                  })}
                </Box>
              )
            })}
          </Box>
        )
      } catch {
        return <Text color="error">Sessions unavailable</Text>
      }
    }
    const renderWidgets = () => {
      try {
        const limits = snap?.limits ?? []
        const limit = pressingLimit(limits)
        if (e.surface !== 'desktop')
          return (
            <Box flexDirection="column">
              <Text>
                {counts(rows)} · Tokens (shown set, in + out): {shownTokens(rows)}
              </Text>
              {limit && <Text dimColor={limit.stale}>{limitLine(limit)}</Text>}
            </Box>
          )
        const { Svg } = $.ui.resolve(e)
        const source = dashboard(rows, now, limits)
        return <Svg source={source} alt={`Delegate · ${counts(rows)} · tokens in + out, shown set`} {...dimensions(source)} isInteractive />
      } catch {
        return <Text color="error">Widgets unavailable</Text>
      }
    }
    const renderTimeline = () => {
      try {
        const items = timelineRows(rows)
        const source = timeline(rows, now)
        return (
          <Box flexDirection="column">
            {e.surface === 'desktop'
              ? (() => {
                  const { Svg } = $.ui.resolve(e)
                  return <Svg source={source} alt="Session timeline · up to 8 lanes" {...dimensions(source)} isInteractive />
                })()
              : items.slice(0, 8).map((r) => (
                  <Text>
                    {appearance(r, now).glyph} {r.title || r.session_id.slice(0, 8)} · {timestamp(r.started_at)} →{' '}
                    {r.state === 'running' ? 'now' : timestamp(r.ended_at)}
                  </Text>
                ))}
            {items.length > 8 && <Text dimColor>+{items.length - 8} more sessions · see Sessions</Text>}
            {items.length < rows.length && <Text dimColor>{rows.length - items.length} sessions without observed start/end omitted</Text>}
            {!items.length && <Text dimColor>No observed intervals yet.</Text>}
          </Box>
        )
      } catch {
        return <Text color="error">Timeline unavailable</Text>
      }
    }
    return (
      <Box flexDirection="column" gap={1}>
        {renderWidgets()}
        <Box flexDirection="row" gap={1}>
          {(['Sessions', 'Timeline'] as const).map((tab) => (
            <Button key={`tab:${tab}`} onPress={() => update($, view, (old) => ({ ...old, tab }))}>
              <Text weight={state.tab === tab ? 'semibold' : 'regular'} color={state.tab === tab ? 'claude' : undefined}>
                {tab}
              </Text>
            </Button>
          ))}
        </Box>
        {quiet && <Text dimColor>All quiet{finished == null ? '' : ` · last session finished ${relative(finished, now)}`}</Text>}
        {error && <Text color="error">Updates unavailable · retrying every 3s</Text>}
        {!snap && !error && <Text dimColor>Loading Delegate sessions…</Text>}
        {snap?.rows.length === 0 && <Text dimColor>No Delegate sessions yet.</Text>}
        {!!snap?.corrupt.length && <Text dimColor>{snap.corrupt.length} session records could not be read</Text>}
        {state.tab === 'Timeline' ? renderTimeline() : renderSessions()}
        {state.tab === 'Sessions' && <Text dimColor>Click a session to inspect</Text>}
      </Box>
    )
  })
}
