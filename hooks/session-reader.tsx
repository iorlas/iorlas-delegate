import { paneButton } from './pane-button'
import type { EngineInterface, RenderInput } from 'claude-code'
import type { Row, View } from '../types'
import { count, elapsed, modelName, plain, tailIcon } from './format'
import { tokens } from './theme'
import { paneGrid as grid } from './pane-graphics'

export function sessionReader($: EngineInterface, e: RenderInput<'Pane'>, row: Row, state: View,
  now: number, inset: number, toggle: (part: 'prompt' | 'answer') => Promise<void>,
  more: (part?: 'prompt' | 'answer') => Promise<void>) {
  const { Box, Text } = $.ui.resolve(e)
  const Button = paneButton($, e)
  // Unkeyed anchor inherits the passage/line hover scope; its zero height puts the panel above any block.
  const tooltip = (text: string) => e.surface === 'desktop' && <Box position="absolute" top={0} left={0} right={0} height={0}>
    <Box position="absolute" bottom={0} left={0} right={0} display="none" hover={{ display: 'flex' }}
      backgroundColor="#171c27" padding={1} flexDirection="column">
      <Text color="#eef1f7" maxLines={8} wrap="wrap">{text}</Text>
    </Box>
  </Box>
  const reader = state.reader
  const split = !!reader?.answer.text.trim() && !state.promptOpen && !state.answerOpen
  const passage = (part: 'prompt' | 'answer', name: string) => {
    const page = reader?.[part], open = part === 'prompt' ? state.promptOpen : state.answerOpen
    if (part === 'answer' && !page?.text.trim()) return null
    const content = page?.text || (reader ? `No ${name.toLowerCase()} recorded` : 'Loading…')
    const text = part === 'prompt' ? content.trim() : plain(content)
    return <Box key={`reader:${part}-block`} position="relative" flexDirection="column"
      width={split ? 0 : '100%'} minWidth={0} flexGrow={1} flexShrink={1}>
      <Text weight="semibold">{name}</Text>
      <Button key={`reader:${part}`} plain onPress={() => toggle(part)}>
        <Box minWidth={0} flexDirection="column"><Text maxLines={open ? undefined : 3} wrap="wrap">
          {text}</Text></Box>
      </Button>
      {open && page?.next != null && <Button key={`reader:more-${part}`} plain label={`Show more ${name.toLowerCase()}`}
        onPress={() => more(part)} />}
      {tooltip(text)}
    </Box>
  }
  const figure = (key: string, label: string, value: number | string | null | undefined, suffix?: string, error = false) =>
    <Box key={`figure:${key}`} flexDirection="column" width={0} flexGrow={1} minWidth={0}>
      {value != null && <>
        <Text size="body" weight="semibold" tabular wrap="wrap">{typeof value === 'number' ? count(value) : value}</Text>
        <Text size="caption" dimColor wrap="wrap">{label}{suffix && <Text color={error ? tokens.error : tokens.muted}>{suffix}</Text>}</Text>
      </>}
    </Box>
  const identity = [modelName(row), row.attempts > 1 ? `${row.attempts} attempts` : '', row.session_id.slice(0, 8)]
    .filter(Boolean).join(' · ')
  return <Box key={`detail:${row.session_id}`} flexDirection="column" gap={1}>
    <Box flexDirection="column" paddingLeft={inset} gap={1} minWidth={0}>
      <Box key="reader:passages" flexDirection={split ? 'row' : 'column'} gap={2} minWidth={0} width="100%">
        {passage('prompt', 'Initial prompt')}
        {passage('answer', 'Final answer')}
      </Box>
      <Box key="reader:figures" flexDirection="row" gap={1} minWidth={0}>
        {figure('time', 'time', row.started_at == null ? null : elapsed((row.ended_at ?? now) - row.started_at))}
        {figure('fresh', 'new input', row.tokens.fresh)}
        {figure('cached', 'cached', row.tokens.cached)}
        {figure('output', 'output', row.tokens.out, row.tokens.reasoning == null ? undefined : ` · ${count(row.tokens.reasoning)} reasoning`)}
        {figure('commands', 'commands', row.commands?.total, row.commands ? ` · ${count(row.commands.failed)} failed` : undefined, !!row.commands?.failed)}
      </Box>
    </Box>
    <Box key="reader:timeline" flexDirection="column">
      {([...reader?.items ?? []].sort((a, b) => b.at - a.at || a.id.localeCompare(b.id))).map((item) => {
        const text = item.kind === 'message' ? plain(item.text) : item.text.trim(), time = new Date(item.at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        const content = `${tailIcon(item.kind, e.surface === 'desktop')} ${text}${item.cut ? ' [text capped]' : ''}`
        return <Box key={`timeline:${item.id}`} flexDirection="row" gap={grid.gap}>
          <Box key={`timeline-time:${item.id}`} width={grid.status} flexShrink={0}>
            <Text tabular color={tokens.muted} maxLines={1}>{time}</Text>
          </Box>
          <Box key={`timeline-text:${item.id}`} position="relative" flexDirection="column" width={0} flexGrow={1} minWidth={0}>
            <Text maxLines={1} wrap="truncate-end" color={item.kind === 'error' ? tokens.error : tokens.muted}>{content}</Text>
            {tooltip(content)}
          </Box>
        </Box>
      })}
      {reader && !reader.items.length && <Text dimColor>No messages or commands recorded</Text>}
      {reader?.earlier != null && <Button key="reader:earlier" plain label="Show earlier" onPress={() => more()} />}
    </Box>
    <Box key="reader:identity" paddingLeft={inset} minWidth={0}>
      <Text dimColor wrap="wrap">{identity}</Text>
    </Box>
  </Box>
}
