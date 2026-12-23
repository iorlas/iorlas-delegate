import { atom, read, update } from 'claude-code'
import { registerLab } from './lab'
import { tokens, palette } from './theme'
import { r5Grid as grid, tokenBar, tokenLegend, limitRing, tooltipBelow } from './pane-graphics'
import type { Register, Timer } from 'claude-code'
import type { Feed, Row, View, Tail } from '../types'
import { appearance, relative, age, working, licenceColor, dimensions, strip,
  spendColor, ownerName, rowDetail, rowStatus, modelName, tokenSummary, count, tabFor, groups, tailIcon, unread, tailSvg } from './format'

const PANE = 'delegate'
// Shape is the persisted value contract: mismatches read the initial value, never migrate old snapshots or view state.
const feed = atom({ plugin: 'iorlas-delegate', key: 'feed' } as const, { snapshot: null, error: false, tick: 0 } as Feed, {
  shape: 'feed-12'
})
const view = atom({ plugin: 'iorlas-delegate', key: 'view' } as const, {
  tab: null, folded: {}, more: false, selected: null, licence: null, lane: null, tail: [], tailSession: null
} as View, {
  shape: 'view-7'
})
const tick = atom({ plugin: 'iorlas-delegate', key: 'tick' } as const, 0)
const tabs = ['Live', 'Needs you', 'Earlier'] as const

const loadTail = async ($: any, row: Row) => {
  const id = row.session_id
  let items: Tail[] = []
  try {
    const result = await $.process.run(['/bin/sh', `${$.plugin.root}/launch.sh`, 'feed', 'tail', '--session', id],
      { env: await $.process.hookEnv(), timeoutMs: 30000 })
    if (!result.exitCode && !result.isStdoutTruncated) items = JSON.parse(result.stdout)
  } catch { /* Missing activity remains a usable empty tail. */ }
  await update($, view, (old) => old.selected === id ? { ...old,
    tail: Array.isArray(items) ? items : [], tailSession: `${id}:${row.state}` } : old)
}

export const register: Register = (on) => {
  registerLab(on)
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
        const usage = await $.session.usage().catch(() => null)
        if (usage) argv.push('--usage', `${usage.context?.percent ?? ''}:${usage.cost?.usd ?? ''}`)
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
          !snapshot.verdict || !snapshot.blind || !snapshot.spend || !snapshot.activity
        )
          throw Error('invalid snapshot')
        if (current === generation) {
          const sampledTick = (await $.clock.now()) / 1000
          await update($, feed, () => ({ snapshot, error: false, tick: sampledTick }))
          await update($, view, (old) => {
            const selected = snapshot.rows.find((r: Row) => r.session_id === old.selected)
            return selected ? { ...old, tab: tabFor(selected) } : old
          })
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
      if (++seconds % 3 === 0) {
        await refresh?.()
        const state = await read($, view), data = await read($, feed)
        const row = data.snapshot?.rows.find((r) => r.session_id === state.selected)
        if (row && (working(row) || state.tailSession !== `${row.session_id}:${row.state}`)) await loadTail($, row)
      }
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
    await $.command.register({ name: 'delegate-lab', description: 'Show static Delegate design samples' })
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
    const { Box, Text, Button, Svg } = $.ui.resolve(e)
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
      if (row && (row.failed || unread(row) || row.verification_text.includes('rejected'))) {
        // Compare-and-set preserves inspections made by another open Claude session.
        while (true) {
          const held = await $.store.get('pane-ack', { isVersioned: true })
          const value = { ...((held.value as Record<string, boolean>) ?? {}), [row.session_id]: true }
          if ((await $.store.set('pane-ack', value, { ifVersion: held.version })).isSet) break
        }
      }
      await update($, view, (old) => ({ ...old, selected: old.selected === id ? null : id,
        tab: row ? tabFor(row) : old.tab, folded: { ...old.folded, [row?.parent_id ?? 'unknown']: false },
        tail: [], tailSession: null, lane: null }))
      if (state.selected !== id && row) await loadTail($, row)
      await refresh?.()
    }
    const members = rows.filter((r) => tabFor(r) === (state.tab ?? snap?.default_tab ?? 'Live'))
    const visibleRows = groups(members, sessionId).flatMap((g) => state.folded[g.id] ? [] :
      [...g.rows.filter(working), ...g.rows.filter((r) => !working(r))])
    const renderRow = (r: Row) => {
      const style = appearance(r, e.surface === 'desktop')
      const selected = state.selected === r.session_id
      const detail = rowDetail(r, now)
      const below = tooltipBelow(visibleRows.indexOf(r), visibleRows.length)
      return <Box key={`scope:${r.session_id}`} position="relative" flexDirection="column" paddingLeft={grid.inset}>
          <Button key={r.session_id} plain onPress={() => select(r.session_id)}>
            <Box key={`row:${r.session_id}`} flexDirection="row" gap={grid.gap} height={grid.height}
              width="100%" alignItems="center">
              <Box width={grid.status} height={grid.height} flexShrink={0} justifyContent="center">
                <Text color={style.color === 'muted' ? tokens.muted : style.color} size="caption" maxLines={1} wrap="truncate-end">{style.glyph} {rowStatus(r)}</Text></Box>
              <Box width={0} minWidth={0} flexGrow={1} flexShrink={1} overflow="hidden">
                <Text maxLines={1} wrap="truncate-end" color={selected ? tokens.accent : tokens.text}>
                  {r.title || r.session_id.slice(0, 8)}</Text></Box>
              <Box width={grid.model} flexShrink={0}>
                <Text color={tokens.muted} maxLines={1} wrap="truncate-end">{modelName(r)}</Text></Box>
              <Box width={grid.tokens} flexShrink={0} flexDirection="row" gap={1} alignItems="center">
                {e.surface === 'desktop' ? <Svg source={tokenBar(r.tokens)} alt={tokenSummary(r)} width={48} height={24}
                  isInteractive={false} /> : <Text color={tokens.muted} maxLines={1} wrap="truncate-end">{tokenSummary(r)}</Text>}
                {e.surface === 'desktop' && <Text color={tokens.text} tabular maxLines={1} wrap="truncate-end">
                  {r.tokens.in == null && r.tokens.out == null ? '? / ?' : count(r.tokens.in == null ? r.tokens.out : r.tokens.in + (r.tokens.out ?? 0))}</Text>}
              </Box>
              <Box width={grid.age} flexShrink={0} alignItems="flex-end">
                <Text color={tokens.muted} tabular maxLines={1} wrap="truncate-end">
                  {age(working(r) ? r.started_at : r.ended_at ?? r.updated_at ?? r.created_at, now)}</Text></Box>
            </Box></Button>
          {e.surface === 'desktop' && <Box position="absolute" display="none"
            hover={{ display: 'flex' }} top={below ? grid.height : undefined} bottom={below ? undefined : grid.height}
            left={0} right={0} borderStyle="round" borderColor={tokens.border} backgroundColor={tokens.surface}
            paddingX={1} flexDirection="column">
            <Text color={tokens.text}>{r.title}</Text>
            <Text color={tokens.muted}>{r.state} · {modelName(r)} · {tokenSummary(r)}</Text>
            <Text color={tokens.muted}>fresh {count(r.tokens.fresh)} · cached {count(r.tokens.cached)} · reasoning {count(r.tokens.reasoning)}</Text>
            <Text color={tokens.muted}>{detail.activity} · {detail.metadata}</Text>
            {r.commands && <Text color={tokens.muted}>{r.commands.total} commands · {r.commands.failed} failed</Text>}
            {r.problems.map((problem) => <Text color={tokens.warning}>{problem}</Text>)}
            <Text color={tokens.muted}>{r.verification_text}</Text>
          </Box>}
          {selected && (
            <Box flexDirection="column" paddingLeft={2}>
              {e.surface === 'terminal' && <Text color={tokens.muted}>{tokenSummary(r)} · {modelName(r)} · {detail.activity}</Text>}
              {state.tail.length ? e.surface === 'desktop' ?
                <Svg source={tailSvg(state.tail, now)} alt="Recent activity" width={680} height={state.tail.length * 22} /> :
                state.tail.map((item) => <Text dimColor>
                {tailIcon(item.kind, e.surface === 'desktop')} {item.text.length > 90 ? item.text.slice(0, 89) + '…' : item.text}
                {' · '}{relative(item.at, now)}
              </Text>) : <Text dimColor>{r.current || 'no activity recorded'}</Text>}
              <Text dimColor>{(r.tokens.fresh ?? r.tokens.out ?? r.tokens.cached) != null &&
                `fresh ${count(r.tokens.fresh)} · out ${count(r.tokens.out)} · cached ${count(r.tokens.cached)} · `}Esc closes</Text>
            </Box>)}
        </Box>
    }
    const renderSessions = () => {
      try {
        return (
          <Box flexDirection="column">
            <Box flexDirection="row" gap={2}>{tabs.map((tab) => {
              const active = (state.tab ?? snap?.default_tab ?? 'Live') === tab
              const n = rows.filter((r) => tab === 'Live' ? working(r) : tabFor(r) === tab).length
              return <Button key={`tab:${tab}`} plain
                onPress={() => update($, view, (old) => ({ ...old, tab, selected: null, tail: [], tailSession: null }))}>
                <Box backgroundColor={active ? 'claude' : undefined} borderStyle={active ? 'round' : undefined}
                  borderColor="claude" paddingX={1}>
                  <Text weight={active ? 'semibold' : 'regular'} dimColor={!active}>
                    {tab === 'Live' ? 'Now' : tab}{n || tab !== 'Live' ? ` · ${n}` : ''}
                  </Text>
                </Box></Button>
            })}</Box>
            <Box flexDirection="row" flexWrap="wrap" gap={1}>
              <Text color={tokens.muted} size="caption">Tokens</Text>
              {tokenLegend.map((label, i) => <Box flexDirection="row" gap={.5} alignItems="center">
                <Box width={1} height={.5} backgroundColor={palette.mix[i]} />
                <Text color={tokens.muted} size="caption">{label}</Text></Box>)}
            </Box>
            {groups(members, sessionId).map((group) => <Box flexDirection="column" marginTop={1}>
              <Button key={`group:${group.id}`} plain onPress={() => update($, view, (old) => ({ ...old,
                folded: { ...old.folded, [group.id]: !old.folded[group.id] } }))}>
                <Box backgroundColor={tokens.band}><Text weight="semibold">{group.own ? e.surface === 'desktop' ? '🏠 ' : '* ' : ''}
                  {ownerName(group.rows[0], sessionId)}
                  {group.rows.some(working) ? ` · ${group.rows.filter(working).length} working` : ''}
                  {group.own && !stale && snap?.session_usage?.context_percent != null &&
                    <Text color={snap.session_usage.context_color}> · ctx {snap.session_usage.context_percent}%</Text>}
                  {group.own && !stale && snap?.session_usage?.cost_usd != null &&
                    <Text dimColor> · ~${snap.session_usage.cost_usd.toFixed(2)}</Text>}
                  {' '}{state.folded[group.id] ? '▸' : '▾'}</Text></Box>
              </Button>
              {!state.folded[group.id] && <>
                {group.rows.filter(working).map(renderRow)}
                {group.rows.some((r) => r.section === 'Since you left') && <Text dimColor size="caption">
                  Finished since you left · {group.rows.filter((r) => r.section === 'Since you left').length}</Text>}
                {group.rows.filter((r) => !working(r)).map(renderRow)}</>}
            </Box>)}
          </Box>
        )
      } catch {
        return null
      }
    }
    const renderLicences = () => {
      try {
        const licences = snap?.licences ?? []
        const sources = [...new Set([...licences.map((p) => p.source), ...(snap?.limits ?? []).map((p) => p.source)])]
        const detail = licences.find((p) => p.source === state.licence)
        return <Box flexDirection="column">
          <Box flexDirection="row" flexWrap="wrap" gap={2}>
            {sources.map((source) => {
              const licence = licences.find((p) => p.source === source)
              const limits = snap?.limits.filter((p) => p.source === source) ?? []
              return <Button key={`licence:${source}`} plain
                onPress={() => update($, view, (old) => ({ ...old, licence: old.licence === source ? null : source }))}>
                <Box flexDirection="column">
                  {(limits.length ? limits : [null]).map((limit) => {
                    const known = !stale && limit?.fresh
                    const pressured = !!known && (limit.used_pct >= 80 || (limit.projected_pct ?? 0) >= 100)
                    return <Box flexDirection="row" gap={1} alignItems="center">
                      {e.surface === 'desktop' && <Box position="relative" flexShrink={0}>
                        <Svg source={limitRing(known ? limit.used_pct : null, pressured, true)}
                          alt={`${source} ${limit?.name ?? 'limit'} ${known ? limit.used_pct + '%' : 'unknown'}`}
                          width={36} height={36} isInteractive={false} />
                      </Box>}
                      <Box flexDirection="column" width={16} flexShrink={0}>
                        <Text color={licence ? licenceColor(licence) : tokens.muted} maxLines={1} wrap="truncate-end">
                          {licence?.name ?? source}</Text>
                        <Text color={pressured ? tokens.error : tokens.muted} maxLines={1} wrap="truncate-end" size="caption">
                          {limit ? `${limit.name} · ${known ? limit.used_pct + '%' : '?'} → ${known && limit.projected_pct != null ? limit.projected_pct + '%' : '?'}` : 'No limit data'}</Text>
                      </Box>
                    </Box>
                  })}
                </Box></Button>
            })}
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
        if (!activity.lanes.length) return null
        const lanes = spend.harnesses.filter((p) => state.lane === 'other'
          ? !['codex', 'claude', 'glm', 'grok'].includes(p.harness) : p.harness === state.lane)
        const label = (lane: typeof activity.lanes[number]) => {
          const p = spend.harnesses.find((p) => p.harness === lane.harness)
          return <Button key={`lane:${lane.harness}`} plain
            onPress={() => update($, view, (old) => ({ ...old, lane: old.lane === lane.harness ? null : lane.harness }))}>
            <Text weight="semibold" color={p ? spendColor(p) : 'muted'}>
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
        const attention = rows.filter((r) => r.section === 'Needs you' && !r.stop_requested)
        const failed = attention.filter((r) => r.failed).length
        const counts = [[failed, 'failed'], [attention.length - failed, 'needs review']] as const
        const prefix = counts.filter(([n, label]) => n > 0 &&
          !new RegExp(`\\b${n} ${label}\\b`, 'i').test(verdict?.headline ?? ''))
          .map(([n, label]) => `${n} ${label}`).join(' · ')
        return verdict ? <Box flexDirection="column" paddingX={grid.inset}>
          <Text size="caption" weight="semibold"
            color={{ problem: tokens.error, watch: tokens.warning, working: tokens.accent, clear: tokens.success, blind: tokens.muted }[verdict.level]}>
            {(e.surface === 'desktop' ? { problem: '🔴', watch: '🟡', working: '🟠', clear: '🟢', blind: '⚪' } :
              { problem: '✕', watch: '!', working: '…', clear: '✓', blind: '○' })[verdict.level]} {verdict.level !== 'blind' && prefix && `${prefix} · `}{verdict.headline}
          </Text>
          {verdict.reasons.length > 0 && <Button key="reasons" plain label={`${state.more ? '▾' : '▸'} ${verdict.reasons.length} more`}
            onPress={() => update($, view, (old) => ({ ...old, more: !old.more }))} />}
          {state.more && verdict.reasons.map((reason, i) => reason.session_id ?
            <Button key={`reason:${i}`} plain label={reason.text} onPress={() => select(reason.session_id!)} /> :
            <Text dimColor>{reason.text}</Text>)}
        </Box> : <Text dimColor>Loading Delegate sessions…</Text>
      } catch {
        return <Text dimColor>{e.surface === 'desktop' ? '⚪' : '○'} {snap?.blind.headline}</Text>
      }
    }
    return (
      <Box flexDirection="column" gap={1}>
        <Box flexDirection="column">
          {renderVerdict()}
          {renderLicences()}
          {renderActivity()}
        </Box>
        {renderSessions()}
      </Box>
    )
  })
}
