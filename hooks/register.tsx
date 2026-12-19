import { atom, read, update } from 'claude-code'
import type { Register, Timer } from 'claude-code'
import type { Feed } from '../types'

const PANE = 'delegate'
const feed = atom({ plugin: 'iorlas-delegate', key: 'feed' } as const, { snapshot: null, error: false } as Feed, { shape: 'feed-1' })
const group = (r: NonNullable<Feed['snapshot']>['rows'][number]) =>
  ['launching', 'queued', 'running', 'verifying'].includes(r.state) ? 0 : r.state !== 'done' || r.problems.length || r.verification_text.includes('rejected') ? 1 : 2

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
  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    const { snapshot: snap, error } = await read($, feed)
    return <Box flexDirection="column" mono>
      <Text dimColor>All owners · {snap?.rows.length ?? 0} sessions · updated {snap ? new Date(snap.now * 1000).toLocaleTimeString() : 'never'}</Text>
      {error && <Text color="error">Updates unavailable · retrying every 3s</Text>}
      {!snap && !error && <Text dimColor>Loading Delegate sessions…</Text>}
      {snap?.rows.length === 0 && <Text dimColor>No Delegate sessions yet.</Text>}
      {!!snap?.corrupt.length && <Text dimColor>{snap.corrupt.length} session records could not be read</Text>}
      {snap && <Box flexDirection="row" gap={1}><Box width={13}><Text dimColor>STATE</Text></Box><Box flexGrow={1}><Text dimColor>TASK</Text></Box><Box width={22}><Text dimColor>WORKER</Text></Box><Box width={9}><Text dimColor>TIME</Text></Box></Box>}
      {['ACTIVE', 'NEEDS ATTENTION', 'RECENT'].map((label, index) => {
        const rows = (snap?.rows ?? []).filter(r => group(r) === index).sort((a, b) => (index === 0 ? (a.created_at ?? 0) - (b.created_at ?? 0) : (index === 1 ? b.updated_at ?? 0 : b.ended_at ?? 0) - (index === 1 ? a.updated_at ?? 0 : a.ended_at ?? 0)) || a.session_id.localeCompare(b.session_id))
        return rows.length > 0 && <Box flexDirection="column">
          <Text weight="semibold">{label} · {rows.length}</Text>
          {rows.map(r => <Box flexDirection="row" gap={1}>
            <Box width={13} flexShrink={0}><Text color={index === 0 ? 'claude' : index === 2 ? 'success' : ['failed', 'interrupted'].includes(r.state) ? 'error' : 'warning'}>{r.state === 'done' && index === 1 ? 'done · issues' : r.state}</Text></Box>
            <Box flexGrow={1} flexShrink={1}><Text wrap="truncate-end" maxLines={1}>{r.title || r.session_id.slice(0, 8)}</Text></Box>
            <Box width={22} flexShrink={0}><Text wrap="truncate-end" maxLines={1}>{r.harness ?? '?'} / {r.actual_model || r.model || 'default'}</Text></Box>
            <Box width={9} flexShrink={0}><Text dimColor tabular>{r.created_at == null ? '—' : `${Math.max(0, Math.floor((snap!.now - (index === 0 ? r.created_at : r.ended_at ?? r.updated_at ?? r.created_at)) / 60))}m${index === 0 ? '' : ' ago'}`}</Text></Box>
          </Box>)}
        </Box>
      })}
    </Box>
  })
}
