import { atom, read, update } from 'claude-code'
import type { Register, Timer } from 'claude-code'
import type { Feed, Row, View } from '../types'
import {
  appearance,
  elapsed,
  relative,
  timestamp,
  working,
  licencePills,
  licenceColor,
  licenceSvg,
  dimensions,
  strip,
  spendColor,
  ownerName,
  rowDetail,
  modelName
} from './format'

const PANE = 'delegate'
// Shape is the persisted value contract: mismatches read the initial value, never migrate old snapshots or view state.
const feed = atom({ plugin: 'iorlas-delegate', key: 'feed' } as const, { snapshot: null, error: false, tick: 0 } as Feed, {
  shape: 'feed-10'
})
const view = atom({ plugin: 'iorlas-delegate', key: 'view' } as const, {
  earlier: false, selected: null, licence: null, lane: null
} as View, {
  shape: 'view-6'
})
const tick = atom({ plugin: 'iorlas-delegate', key: 'tick' } as const, 0)
const sections = ['Needs you', 'Working', 'Since you left', 'Earlier'] as const

export const register: Register = (on) => {
  let timer: Timer | undefined
  let generation = 0
  let busy = false
  let refresh: (() => Promise<void>) | undefined
  const stop = () => {
    timer?.cancel()
    timer = undefined
    generation++
  }
  on('ui.open', { id: PANE }, async ($, e, next) => {
    const opened = await next(e)
    if (!opened.value?.isPlaced || timer) return opened
    const current = ++generation
    refresh = async () => {
      if (busy) return
      busy = true
      try {
        const clock = (await $.clock.now()) / 1000
        const visit = await $.store.get('pane-visit') as { since: number; last: number } | null
        const since = visit ? clock - visit.last >= 1800 ? visit.last : visit.since : clock - 86400
        const seen = ((await $.store.get('pane-ack')) ?? {}) as Record<string, boolean>
        const argv = ['/bin/sh', `${$.plugin.root}/launch.sh`, 'feed', 'snapshot', '--since', String(since),
          '--ack', Object.keys(seen).join(',')]
        const usage = await $.session.usage()
        for (const w of usage.rateLimits) {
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
          !snapshot.verdict || !snapshot.blind || !snapshot.spend || !snapshot.activity
        )
          throw Error('invalid snapshot')
        if (current === generation) {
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
      if (++seconds % 3 === 0) await refresh?.()
    })
    await refresh?.()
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
    if (e.surface === 'desktop' && e.isInteractive) await $.ui.open({ id: PANE, title: 'Delegate' })
    return next(e)
  })
  on('command.run', { command: 'delegate-pane' }, async ($) => {
    await $.ui.open({ id: PANE, title: 'Delegate', focus: true })
    return { text: 'Delegate pane opened.' }
  })
  on('ui.key', { component: 'Pane', requestId: PANE, key: 'escape' }, async ($, e, next) => {
    const state = await read($, view)
    if (!state.selected && !state.licence && !state.lane) return next(e)
    await update($, view, (old) => ({ ...old, selected: null, licence: null, lane: null }))
    return {}
  })
  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const { snapshot: snap, error, tick: sampledTick } = await read($, feed)
    const frame = await read($, tick)
    const clock = (await $.clock.now()) / 1000
    const stale = error || !!snap && (clock > snap.expires_at || frame - sampledTick > snap.expires_at - snap.now)
    const blind = stale || snap?.verdict.level === 'blind'
    const now = (snap?.now ?? 0) + (blind ? 0 : Math.max(0, frame - sampledTick))
    const visit = await $.store.get('pane-visit') as { since: number; last: number } | null
    await $.store.set('pane-visit', { since: visit ? clock - visit.last >= 1800 ? visit.last : visit.since : clock - 86400,
      last: clock })
    const state = await read($, view)
    const sessionId = await $.session.id()
    const rows = snap?.rows ?? []
    const verdict = stale ? snap?.blind ?? { level: 'blind' as const, reasons: [],
      headline: `No fresh data · as of ${new Date(clock * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
    } : snap?.verdict
    const select = async (id: string) => {
      const row = rows.find((r) => r.session_id === id)
      if (row && (row.failed || row.verification_text.includes('rejected'))) {
        // Compare-and-set preserves inspections made by another open Claude session.
        while (true) {
          const held = await $.store.get('pane-ack', { isVersioned: true })
          const value = { ...((held.value as Record<string, boolean>) ?? {}), [row.session_id]: true }
          if ((await $.store.set('pane-ack', value, { ifVersion: held.version })).isSet) break
        }
      }
      await update($, view, (old) => ({ ...old, selected: old.selected === id ? null : id,
        earlier: old.earlier || row?.section === 'Earlier', lane: null }))
      await refresh?.()
    }
    const renderRow = (r: Row) => {
      const style = appearance(r, e.surface === 'desktop')
      const selected = state.selected === r.session_id
      const detail = rowDetail(r, now)
      return (
        <Box flexDirection="column" paddingY="xs">
          <Button key={r.session_id} plain onPress={() => select(r.session_id)}>
            <Box flexDirection="column">
              <Box flexDirection="row" gap={1}>
                <Text color={r.state === 'done' && style.glyph === '✓' ? 'muted' : style.color}>{style.glyph}</Text>
                <Box flexGrow={1} flexShrink={1} minWidth={0}>
                  <Text wrap="truncate-end" maxLines={1} weight={selected ? 'semibold' : 'regular'}>
                    {selected ? '▾ ' : ''}
                    {r.title || r.session_id.slice(0, 8)}
                  </Text>
                </Box>
                <Text color={style.color} tabular>
                  {working(r)
                    ? r.started_at == null
                      ? '—'
                      : elapsed(now - r.started_at)
                    : relative(r.ended_at ?? r.updated_at ?? r.created_at, now)}
                </Text>
              </Box>
              <Box flexDirection="row">
                {r.parent_id !== sessionId && <Text dimColor>{ownerName(r, sessionId)} · </Text>}
                {detail.activity && (
                  <Text color={style.color} tabular wrap="truncate-end" maxLines={1}>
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
                {r.state} · {r.harness ?? '—'} / {modelName(r)}
              </Text>

              <Text color={style.color} tabular>Started {timestamp(r.started_at)} · ended {timestamp(r.ended_at)}</Text>
              {r.problems.slice(0, 5).map((problem) => (
                <Text color="warning">{problem}</Text>
              ))}
              {r.verification_text && <Text dimColor>{r.verification_text}</Text>}
              <Text dimColor>Esc or click again to close</Text>
              <Button key={`close:${r.session_id}`} plain label="Close details" onPress={() => select(r.session_id)} />
            </Box>
          )}
        </Box>
      )
    }
    const renderSessions = () => {
      try {
        return (
          <Box flexDirection="column">
            {sections.map((section) => {
              const members = rows.filter((r) => r.section === section)
              if (!members.length) return null
              const folded = section === 'Earlier' && !state.earlier
              return <Box flexDirection="column">
                {section === 'Earlier' ? <Button key="earlier" plain
                  label={`${folded ? '▸' : '▾'} Earlier · ${members.length}`}
                  onPress={() => update($, view, (old) => ({ ...old, earlier: !old.earlier }))} /> :
                  <Text color={section === 'Needs you' ? members.some((r) => r.alert.level === 'problem') ? 'error' : 'warning' :
                    section === 'Working' ? 'claude' : 'muted'}>
                    {section} · {members.length}
                  </Text>}
                {!folded && members.map(renderRow)}
              </Box>
            })}
          </Box>
        )
      } catch {
        return null
      }
    }
    const renderLicences = () => {
      try {
        const { visible, hidden } = licencePills(snap?.licences ?? [])
        const suffix = hidden ? `+${hidden} ok` : ''
        const collapsed = snap?.licences.find((p) => !visible.includes(p))?.source ?? null
        const detail = snap?.licences.find((p) => p.source === state.licence)
        if (e.surface !== 'desktop') return <Text>{[...visible.map((p) => p.text), suffix].filter(Boolean).join('   ')}</Text>
        const { Svg } = $.ui.resolve(e)
        const width = (length: number) => Math.floor((680 - (hidden ? 56 : 0)) * length /
          Math.max(1, visible.reduce((sum, p) => sum + p.text.length, 0)))
        return <Box flexDirection="column">
          <Box flexDirection="row">
            {visible.map((p) => <Button key={`licence:${p.source}`} plain label={p.title}
              onPress={() => update($, view, (old) => ({ ...old, licence: old.licence === p.source ? null : p.source }))}>
              <Svg source={licenceSvg(p, width(p.text.length))} alt={p.text} width={width(p.text.length)} height={28} />
            </Button>)}
            {hidden > 0 && <Button key="licence:more" plain label={suffix}
              onPress={() => update($, view, (old) => ({ ...old,
                licence: old.licence === collapsed ? null : collapsed }))} /> }
          </Box>
          {detail && <Text color={licenceColor(detail)}>{detail.detail}</Text>}
        </Box>
      } catch {
        return null
      }
    }
    const renderActivity = () => {
      try {
        if (!snap) return null
        const { activity, spend } = snap
        if (!activity.lanes.length) return <Text dimColor>No runs since {relative(activity.start, activity.end)}</Text>
        const lanes = spend.harnesses.filter((p) => state.lane === 'other'
          ? !['codex', 'claude', 'glm', 'grok'].includes(p.harness) : p.harness === state.lane)
        const label = (lane: typeof activity.lanes[number]) => {
          const p = spend.harnesses.find((p) => p.harness === lane.harness)
          return <Button key={`lane:${lane.harness}`} plain
            onPress={() => update($, view, (old) => ({ ...old, lane: old.lane === lane.harness ? null : lane.harness }))}>
            <Text color={p ? spendColor(p) : 'muted'}>
              {e.surface === 'desktop' ? lane.harness : lane.text + (p ? ` · ${p.pair}` : '')}
            </Text>
          </Button>
        }
        const { Svg } = $.ui.resolve(e)
        const source = strip(rows, activity, spend, now)
        return <Box flexDirection="column">
          {e.surface === 'desktop' ? <Box flexDirection="row">
            <Box flexDirection="column" width={10}><Text dimColor>Activity</Text>{activity.lanes.map(label)}</Box>
            <Svg source={source} alt={`Activity · ${spend.pair}`} {...dimensions(source)} isInteractive />
          </Box> : activity.lanes.map(label)}
          {lanes.map((p) => <Box flexDirection="column">
            <Text color={spendColor(p)}>{p.harness}</Text>
            {p.detail.map((line) => <Text color={spendColor(p)} tabular>{line}</Text>)}
            {p.flags.map((flag) => <Text color="warning">{flag.text}</Text>)}
            <Text dimColor>{spend.note}</Text>
          </Box>)}
        </Box>
      } catch {
        return null
      }
    }
    const renderVerdict = () => {
      try {
        return verdict ? <Box flexDirection="column">
          <Text wrap="truncate-end" maxLines={1}
            color={{ problem: 'error', watch: 'warning', working: 'claude', clear: 'success', blind: 'muted' }[verdict.level]}>
            {({ problem: '🔴', watch: '🟡', working: '🟠', clear: '🟢', blind: '⚪' })[verdict.level]} {verdict.headline}
          </Text>
          {verdict.reasons.slice(0, 3).map((reason, i) => reason.session_id ?
            <Button key={`reason:${i}`} plain label={reason.text} onPress={() => select(reason.session_id!)} /> :
            <Text dimColor>{reason.text}</Text>)}
        </Box> : <Text dimColor>Loading Delegate sessions…</Text>
      } catch {
        return <Text dimColor>⚪ {snap?.blind.headline}</Text>
      }
    }
    return (
      <Box flexDirection="column" gap={1}>
        {renderVerdict()}
        {renderLicences()}
        {renderActivity()}
        {renderSessions()}
      </Box>
    )
  })
}
