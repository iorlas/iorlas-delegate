import { atom, read, update } from 'claude-code'
import type { Register, Timer } from 'claude-code'
import type { Feed, Row, View } from '../types'
import { compact, cost, elapsed, relative, timestamp, tokens } from './format'

const PANE = 'delegate'
const feed = atom({ plugin: 'iorlas-delegate', key: 'feed' } as const, { snapshot: null, error: false } as Feed, { shape: 'feed-2' })
const view = atom({ plugin: 'iorlas-delegate', key: 'view' } as const,
  { groups: {}, older: {}, selected: null } as View, { shape: 'view-1' })
const groupKey = (r: Row) => JSON.stringify([r.host, r.parent_id ?? r.owner_label])
const sections = ['ACTIVE', 'NEEDS ATTENTION', 'RECENT'] as const
const appearance = (r: Row) => r.failed ? { glyph: '✕', color: 'error' as const } :
  r.issues ? { glyph: '!', color: 'warning' as const } : r.state === 'done' ? { glyph: '✓', color: 'success' as const } :
  r.state === 'queued' || r.state === 'launching' ? { glyph: '◌', color: 'warning' as const } :
  { glyph: '●', color: r.section === 'ACTIVE' ? 'claude' as const : 'warning' as const }

export const register: Register = on => {
  let timer: Timer | undefined
  let generation = 0
  let busy = false
  const stop = () => { timer?.cancel(); timer = undefined; generation++ }
  on('ui.open', { id: PANE }, async ($, e, next) => {
    const opened = await next(e)
    if (!opened.value?.isPlaced || timer) return opened
    const current = ++generation
    const refresh = async () => {
      if (busy) return
      busy = true
      try {
        const result = await $.process.run(['/bin/sh', `${$.plugin.root}/launch.sh`, 'feed', 'snapshot'], { env: await $.process.hookEnv(), timeoutMs: 30000 })
        if (result.exitCode || result.isStdoutTruncated) throw Error('snapshot unavailable')
        const snapshot = JSON.parse(result.stdout)
        if (snapshot.type !== 'snapshot' || !Array.isArray(snapshot.rows) || !Array.isArray(snapshot.corrupt)) throw Error('invalid snapshot')
        if (current === generation) await update($, feed, () => ({ snapshot, error: false }))
      } catch {
        if (current === generation) await update($, feed, old => ({ ...old, error: true }))
      } finally { busy = false }
    }
    timer = $.clock.every(3000, refresh)
    await refresh()
    return opened
  })
  on('ui.close', { id: PANE }, async (_, e, next) => { const closed = await next(e); if (!closed?.deny) stop(); return closed })
  on('session.end', async (_, e, next) => { stop(); return next(e) })
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'delegate-pane', description: 'Show Delegate sessions' })
    if (e.surface === 'desktop' && e.isInteractive) await $.ui.open({ id: PANE, title: 'Delegate' })
    return next(e)
  })
  on('command.run', { command: 'delegate-pane' }, async $ => {
    await $.ui.open({ id: PANE, title: 'Delegate', focus: true })
    return { text: 'Delegate pane opened.' }
  })
  on('ui.key', { component: 'Pane', requestId: PANE, key: 'escape' }, async ($, e, next) => {
    if (!(await read($, view)).selected) return next(e)
    await update($, view, old => ({ ...old, selected: null }))
    return {}
  })
  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const { snapshot: snap, error } = await read($, feed)
    const state = await read($, view)
    const rows = snap?.rows ?? []
    const groups = new Map<string, Row[]>()
    for (const row of rows) {
      const key = groupKey(row)
      if (!groups.has(key)) groups.set(key, [])
      groups.get(key)!.push(row)
    }
    const select = (id: string) => update($, view, old => ({ ...old, selected: old.selected === id ? null : id }))
    const worker = e.props.bodyColumns >= 78
    const time = e.props.bodyColumns >= 44
    const renderRow = (r: Row) => {
      const style = appearance(r)
      const selected = state.selected === r.session_id
      return <Box flexDirection="column">
        <Button key={r.session_id} plain onPress={() => select(r.session_id)}><Box flexDirection="column">
          <Box flexDirection="row" gap={1}>
            <Box flexGrow={1} flexShrink={1} minWidth={0}><Text wrap="truncate-end" maxLines={1} weight={selected ? 'semibold' : 'regular'}>{selected ? '▾ ' : ''}{r.title || r.session_id.slice(0, 8)}</Text></Box>
            <Box width={16} flexShrink={0}><Text color={style.color}>{style.glyph} {r.issues ? 'done · issues' : r.state}</Text></Box>
            {worker && <Box width={22} flexShrink={0}><Text dimColor wrap="truncate-end" maxLines={1}>{r.harness ?? '?'} / {r.actual_model || r.model || 'default'}</Text></Box>}
            {time && <Box width={9} flexShrink={0} alignItems="flex-end"><Text dimColor tabular>{r.section === 'ACTIVE' ? r.started_at == null && r.created_at == null ? '—' : elapsed(snap!.now - (r.started_at ?? r.created_at!)) : relative(r.ended_at ?? r.updated_at ?? r.created_at, snap!.now)}</Text></Box>}
          </Box>
          <Text dimColor tabular wrap="truncate-end" maxLines={1}>{tokens(r.tokens)} · {cost(r.cost_usd)}</Text>
        </Box></Button>
        {selected && <Box flexDirection="column" borderStyle="round" borderColor={style.color} padding={1}>
          <Text color={style.color}>{style.glyph} {r.state} · {r.harness ?? '—'} / {r.actual_model || r.model || 'default'}</Text>
          <Text dimColor>Requested alias: {r.requested || '—'} · ID {r.session_id.slice(0, 8)}</Text>
          <Text tabular>Started {timestamp(r.started_at)} · ended {timestamp(r.ended_at)}</Text>
          <Text tabular>Duration {r.started_at == null || r.ended_at == null && r.section !== 'ACTIVE' ? '—' : elapsed((r.ended_at ?? snap!.now) - r.started_at)}</Text>
          <Text tabular>{tokens(r.tokens)} · {compact(r.tokens.reasoning)} reasoning{r.usage_incomplete ? ' · incomplete' : ''}</Text>
          <Text tabular>Cost {cost(r.cost_usd)} · {r.cost_source}</Text>
          {r.problems.slice(0, 5).map(problem => <Text color="warning">{problem}</Text>)}
          <Text dimColor>Verification: {r.verification_text || '—'}</Text>
          <Text dimColor>Esc or click again to close</Text>
          <Button key={`close:${r.session_id}`} plain label="Close details" onPress={() => select(r.session_id)} />
        </Box>}
      </Box>
    }
    return <Box flexDirection="column" mono gap={1}>
      <Text weight="semibold">{rows.length} sessions · {rows.filter(r => r.state === 'running').length} running · {rows.filter(r => r.section === 'NEEDS ATTENTION').length} needs you</Text>
      {error && <Text color="error">Updates unavailable · retrying every 3s</Text>}
      {!snap && !error && <Text dimColor>Loading Delegate sessions…</Text>}
      {snap?.rows.length === 0 && <Text dimColor>No Delegate sessions yet.</Text>}
      {!!snap?.corrupt.length && <Text dimColor>{snap.corrupt.length} session records could not be read</Text>}
      {[...groups].map(([key, members]) => {
        const running = members.filter(r => r.state === 'running').length
        const failed = members.filter(r => r.failed).length
        const done = members.filter(r => r.state === 'done').length
        const open = state.groups[key] ?? members.some(r => r.state === 'running' || r.failed)
        return <Box flexDirection="column">
          <Button key={`group:${key}`} plain onPress={() => update($, view, old => ({ ...old, groups: { ...old.groups, [key]: !open } }))}>
            <Text weight="semibold" wrap="truncate-end" maxLines={1}>{open ? '▾' : '▸'} {members[0]!.owner_label || 'Unknown owner'} · {running} running · {failed} failed · {done} done</Text>
          </Button>
          {sections.map(section => {
            const all = members.filter(r => r.section === section).sort((a, b) =>
              (section === 'ACTIVE' ? (a.created_at ?? 0) - (b.created_at ?? 0) :
                (b.ended_at ?? b.updated_at ?? b.created_at ?? 0) - (a.ended_at ?? a.updated_at ?? a.created_at ?? 0)) || a.session_id.localeCompare(b.session_id))
            const visible = all.filter((r, i) => r.failed || open && (section !== 'RECENT' || state.older[key] || i < 5))
            const hidden = all.length - visible.length
            return visible.length > 0 && <Box flexDirection="column">
              <Text dimColor>{section} · {all.length}</Text>
              {visible.map(renderRow)}
              {open && section === 'RECENT' && hidden > 0 && <Button key={`older:${key}`} plain label={`+${hidden} older`} onPress={() => update($, view, old => ({ ...old, older: { ...old.older, [key]: true } }))} />}
            </Box>
          })}
        </Box>
      })}
      <Text dimColor>Click or Tab then Enter to inspect · arrows scroll · refreshes every 3s</Text>
    </Box>
  })
}
