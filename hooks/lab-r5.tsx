import type { EngineInterface, RenderElement, RenderInput } from 'claude-code'
import { labDrawing } from './lab-overlay'
import { palettes, tokens } from './theme'
import type { Scheme } from './theme'
import { lanes, limits, ring, sample, svg } from './svg-kit'
import { projections } from './svg-r3-limits'
import { opsStripe } from './svg-r3-rows'
import { sessionRows } from './svg-r2-rows'
import { tokenSegments, tokenLabels } from './svg-mix'

// Box dimensions are character cells; two cells leave at least 12px at the app's standard type sizes.
// Every fixed column refuses shrink. Only the title takes the remaining width.
export const r5Grid = { inset: 1, gap: 2, height: 2, status: 11, model: 6, tokens: 12, age: 4 } as const
const tokenValues = [42000, 28000, 16000, 9000, 5000]
export const r5Rows = sessionRows.slice(0, 5).map((row, i) => ({ ...row, tokens: tokenValues[i]!,
  title: i === 1 ? 'Inspect limits and verify that a deliberately long title stays within its column' : row.title }))
const maxTokens = Math.max(...r5Rows.map((row) => row.tokens))
const tokenWidth = 48
const count = (value: number) => `${Math.round(value / 1000)}k`
const total = r5Rows.reduce((sum, row) => sum + row.tokens, 0)
const pressured = limits.map((used, i) => used >= 80 || projections[i]! >= 100 ? i : -1).filter((i) => i >= 0)
export const r5Verdict = `${r5Rows.filter((row) => row.state === 'failed').length} failed · ` +
  `${r5Rows.filter((row) => row.state === 'attention').length} needs review · ` +
  pressured.map((i) => `${lanes[i]} ${limits[i]}% used / projected ${projections[i]}%`).join(' · ')
export const r5TokenBar = (value: number) => {
  const width = Math.max(0, Math.min(tokenWidth, Number.isFinite(value) ? value / maxTokens * tokenWidth : 0))
  // Keep a full-size SVG slot so short bars cannot move the count column. Pad vertically to the text line.
  return svg(tokenSegments(width, 8, palettes.dark.mix, 8), tokenWidth, 24)
}
export const r5Ring = (index: number) => svg(ring(18, 18, 15, limits[index]!,
  pressured.includes(index) ? palettes.dark.error : palettes.dark.mix[0]!, 3), 36, 36)

export function renderR5Lab($: EngineInterface, e: RenderInput<'Pane'>): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  const { drawing, tooltip } = labDrawing($, e)
  const preview = (scheme: Scheme) => {
    try {
      const p = palettes[scheme]
      const totalText = `${count(total)} tokens`
      return <Box key={`R5:preview:${scheme}`} width="100%" flexDirection="column"
        backgroundColor={p.surface} borderStyle="round" borderColor={p.border}>
        <Box paddingX={r5Grid.inset} paddingY={1} flexDirection="column" gap={1}>
          <Text color={p.text} size="caption" weight="bold">{scheme === 'light' ? 'R5 · Light preview' : 'R5 · Dark preview'}</Text>
          <Box key={`R5:verdict:${scheme}`} width="100%"><Text color={p.text} size="caption">{r5Verdict}</Text></Box>
          <Box key={`R5:strip:${scheme}`} width="100%" flexDirection="row" gap={r5Grid.gap}>
            {lanes.map((name, i) => <Box key={`R5:limit:${scheme}:${i}`} width={0} minWidth={0} flexGrow={1}
              flexShrink={1} flexDirection="row" alignItems="center" gap={1}>
              <Box position="relative" flexShrink={0}>
                {drawing(sample(`${name} limit ring`, 36, 36, () => r5Ring(i)))}
                <Box position="absolute" top={0} bottom={0} left={0} right={0} alignItems="center" justifyContent="center">
                  <Text color={p.text} size="caption" tabular>{limits[i]}%</Text>
                </Box>
              </Box>
              <Box minWidth={6} flexShrink={0} flexDirection="column">
                <Text color={p.text} size="caption" weight="semibold">{name}</Text>
                <Text color={pressured.includes(i) ? p.failed : p.muted} size="caption" maxLines={1}>
                  → {projections[i]}%</Text>
              </Box>
            </Box>)}
          </Box>
          <Box key={`R5:legend:${scheme}`} width="100%" flexDirection="row" gap={r5Grid.gap} alignItems="center">
            <Text color={p.muted} size="caption">Tokens</Text>
            {tokenLabels.map((label, i) => <Box key={`R5:legend:${scheme}:${i}`} flexDirection="row" gap={.5} alignItems="center">
              <Box width={1} height={.5} backgroundColor={p.mix[i]} />
              <Text color={p.muted} size="caption">{label}</Text>
            </Box>)}
          </Box>
          <Box gap={0} flexDirection="column" width="100%">
            <Box key={`R5:group:${scheme}`} flexDirection="row" justifyContent="space-between" width="100%"
              height={r5Grid.height} alignItems="center" backgroundColor={p.band}>
              <Text color={p.text} size="caption" weight="semibold">Pane refinement</Text>
              <Text color={p.muted} size="caption" tabular>{totalText}</Text>
            </Box>
            {r5Rows.map((row, i) => <Box key={`R5:scope:${scheme}:${i}`} position="relative" width="100%">
              {row.state === 'failed' && <Box position="absolute" left={-1} top={.25} bottom={.25}
                width={.25} backgroundColor={p.failed} />}
              <Box key={`R5:row:${scheme}:${i}`} width="100%" height={r5Grid.height} flexDirection="row"
                gap={r5Grid.gap} alignItems="center">
                <Box key={`R5:cell:${scheme}:${i}:status`} width={r5Grid.status} height={r5Grid.height} flexShrink={0}
                  flexDirection="column" justifyContent="center">
                  <Text color={p[row.state as 'done' | 'working' | 'failed' | 'stopped' | 'attention']} size="caption"
                    maxLines={1}>● {row.state}</Text>
                </Box>
                <Box key={`R5:cell:${scheme}:${i}:title`} width={0} minWidth={0} flexGrow={1} flexShrink={1} overflow="hidden">
                  <Text color={p.text} size="caption" maxLines={1} wrap="truncate-end">{row.title}</Text>
                </Box>
                <Box key={`R5:cell:${scheme}:${i}:model`} width={r5Grid.model} flexShrink={0}>
                  <Text color={p.muted} size="caption" maxLines={1}>{row.model}</Text>
                </Box>
                <Box key={`R5:cell:${scheme}:${i}:tokens`} width={r5Grid.tokens} flexShrink={0} flexDirection="row"
                  gap={r5Grid.gap} alignItems="center" justifyContent="space-between">
                  <Box height={r5Grid.height} justifyContent="center" flexDirection="column" flexShrink={0}>
                    {drawing(sample(`${count(row.tokens)} tokens`, tokenWidth, 24, () => r5TokenBar(row.tokens)))}
                  </Box>
                  <Box width={3} flexShrink={0} alignItems="flex-end">
                    <Text color={p.text} size="caption" tabular>{count(row.tokens)}</Text>
                  </Box>
                </Box>
                <Box key={`R5:cell:${scheme}:${i}:age`} width={r5Grid.age} flexShrink={0} alignItems="flex-end">
                  <Text color={p.muted} size="caption" maxLines={1} tabular>{row.age}</Text>
                </Box>
              </Box>
              {tooltip([row.title, `${row.model} · ${count(row.tokens)} tokens · ${row.age}`, '30 operations · red marks failures'],
                { top: i < 3 ? r5Grid.height : undefined, bottom: i >= 3 ? r5Grid.height : undefined, right: 0, width: 48 },
                sample('Operations · hover detail only', 120, 14, opsStripe))}
            </Box>)}
          </Box>
        </Box>
      </Box>
    } catch { return <Text color="error">Sample failed: R5 {scheme}</Text> }
  }
  if (e.surface === 'terminal') return <Box key="R5" flexDirection="column" gap="sm">
    <Text size="heading" weight="bold">R5 · Layout 4</Text>
    <Text color={tokens.text}>{r5Verdict}</Text>
    <Text color={tokens.muted}>Aligned token rows (SVG unavailable on terminal)</Text>
    {r5Rows.map((row, i) => <Text key={`R5:fallback:${i}`} color={tokens.text}>
      {row.state} · {row.title} · {row.model} · {count(row.tokens)} · {row.age}</Text>)}
  </Box>
  return <Box key="R5" flexDirection="column" gap="sm" marginBottom="lg">
    <Text size="heading" weight="bold">R5 · Layout 4</Text>
    <Box key="R5:previews" flexDirection="column" gap="md" width="100%">
      {preview('light')}{preview('dark')}
    </Box>
  </Box>
}
