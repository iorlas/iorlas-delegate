import type { EngineInterface, RenderElement, RenderInput } from 'claude-code'
import { palettes, tokens } from './theme'
import type { Scheme } from './theme'
import { labDrawing } from './lab-overlay'
import { circle, lanes, limits, ring, sample, svg, text } from './svg-kit'
import { banner } from './svg-r3-verdict'
import { limitCard, projections, thinLimit } from './svg-r3-limits'
import { opsStripe, statusPill } from './svg-r3-rows'
import { mixR3Samples, tokenBarOverlay } from './svg-r3-mix'
import { overlaySamples } from './svg-r2-overlays'
import { sessionRows } from './svg-r2-rows'

export const compactLimit = (index: number) => {
  const p = palettes.dark, used = limits[index]!
  const color = projections[index]! >= 100 ? p.error : used >= 80 ? p.warning : p.mix[0]!
  return svg(ring(18, 18, 15, used, color, 3) + circle(18, 18, 11, p.ink) +
    text(used < 10 ? 11 : 8, 21, `${used}%`, p.paper, 9), 36, 36)
}

export function renderR4Lab($: EngineInterface, e: RenderInput<'Pane'>, showHits: boolean,
  setHits: () => Promise<void>): RenderElement {
  const { Box, Text, Button } = $.ui.resolve(e)
  if (e.surface === 'terminal') return <Box flexDirection="column" marginTop="lg" gap="sm">
    <Text size="title" weight="bold">R4</Text>
    <Text color={tokens.muted}>Paired theme previews (SVG unavailable on terminal)</Text>
    <Text color={tokens.text}>Done · working (pulse) · failed (red bar) · stopped · attention</Text>
    <Text color={tokens.text}>Layouts 1 / 3 / 4 · banner and cards / thin limits / compact ring strip</Text>
    {lanes.map((name, i) => <Text key={`R4:fallback:${i}`} color={tokens.text}>
      {name} {limits[i]}% · projected {projections[i]}%</Text>)}
  </Box>
  const { drawing, overlay } = labDrawing($, e)
  const draw = (caption: string, width: number, height: number, build: () => string) =>
    drawing(sample(caption, width, height, build))
  // A 12px SVG spacer gives the requested pixel gap; Box spacing is in character cells.
  const rows = (scheme: Scheme, id: string) => {
    const p = palettes[scheme]
    return <Box flexDirection="column" gap="xs">
      <Box flexDirection="row" justifyContent="space-between" backgroundColor={p.band} paddingX="xs">
        <Text color={p.text} size="caption" weight="semibold">Pane refinement</Text>
        <Text color={p.muted} size="caption">100k tokens</Text>
      </Box>
      {sessionRows.slice(0, 5).map((row, i) => <Box key={`${id}:${scheme}:row:${i}`} flexDirection="row"
        alignItems="center" gap={0}>
        {draw(`${row.state} status`, 84, 32, () => statusPill(row.state, 32, scheme))}
        <Box flexGrow={1} minWidth={0}><Text color={p.text} size="caption" maxLines={1} wrap="truncate-end">
          {row.title}</Text></Box>
        <Box width={7}><Text size="caption" color={p.muted}>{row.model}</Text></Box>
        {draw('30 operations · red failures', 120, 14, opsStripe)}
        {overlay(tokenBarOverlay(), `${id}:${scheme}:row:${i}:mix`)}
        {draw('12px age gap', 12, 1, () => svg('', 12, 1))}
        <Box width={5} alignItems="flex-end"><Text size="caption" color={p.muted}>{row.age}</Text></Box>
      </Box>)}
    </Box>
  }
  const cards = (style = 0) => <Box flexDirection="row" gap="xs">
    {lanes.map((name, i) => <Box key={`R4:card:${style}:${i}`}>
      {draw(`${name} limit · projected ${projections[i]}%`, 160, 112, () => limitCard(i, style))}
    </Box>)}
  </Box>
  const strip = (scheme: Scheme) => <Box flexDirection="row" gap="sm" backgroundColor={palettes[scheme].band}>
    {lanes.map((name, i) => <Box key={`R4:strip:${i}`} flexDirection="row" alignItems="center" gap="xs">
      {draw(`${name} compact limit`, 36, 36, () => compactLimit(i))}
      <Text size="caption" color={palettes[scheme].text}>{name}</Text>
    </Box>)}
  </Box>
  const assembly = (layout: number, scheme: Scheme) => {
    const p = palettes[scheme]
    return <Box flexDirection="column" gap="sm">
      {layout === 1 ? <>
        {draw('Two results unread · banner', 680, 84, () => banner('watch', false, 680))}
        {cards()}
        <Box flexDirection="row" gap="sm">{['Now 3', 'Needs you 1', 'Earlier 19'].map((label) =>
          <Box backgroundColor={p.band} paddingX="sm"><Text size="caption" color={p.text}>{label}</Text></Box>)}</Box>
      </> : <>
        <Text color={p.text} size="caption" weight="semibold">Two results unread · limits have headroom</Text>
        {layout === 4 ? strip(scheme) : <Box flexDirection="row" gap="sm">
          {lanes.map((name, i) => <Box key={`R4:thin:${i}`} flexDirection="column" gap="xs">
            <Text size="caption" color={p.muted}>{name} {limits[i]}%</Text>
            {draw(`${name} thin limit`, 145, 8, () => thinLimit(i))}
          </Box>)}
        </Box>}
      </>}
      {rows(scheme, `layout:${layout}`)}
    </Box>
  }
  const pair = (id: string, label: string, build: (scheme: Scheme) => RenderElement) => {
    try {
      return <Box key={`R4:${id}`} flexDirection="column" gap="sm" marginTop="lg">
        <Text size="heading" color={tokens.text}>{label}</Text>
        <Box flexDirection="row" flexWrap="wrap" gap="md">
          {(['light', 'dark'] as const).map((scheme) => <Box key={`R4:${id}:${scheme}`}
            backgroundColor={palettes[scheme].surface} borderColor={palettes[scheme].border} borderStyle="round"
            padding="sm" flexDirection="column" gap="sm" alignSelf="flex-start">
            <Text size="caption" weight="bold" color={palettes[scheme].text}>{scheme === 'light' ? 'Light preview' : 'Dark preview'}</Text>
            {build(scheme)}
          </Box>)}
        </Box>
      </Box>
    } catch { return <Text color="error">Sample failed: R4 {id}</Text> }
  }
  return <Box flexDirection="column" marginTop="lg">
    <Text size="title" weight="bold">R4</Text>
    <Text color={tokens.muted}>Pane scheme is not detectable or forceable per render · paired fixed previews</Text>
    {pair('rows', 'R4 · Status, age spacing and token legend', (scheme) => rows(scheme, 'states'))}
    {pair('limits', 'R4 · Limits · centered, side and small rings', () => <Box flexDirection="column" gap="sm">
      {cards()}{cards(2)}{cards(1)}
    </Box>)}
    {[1, 3, 4].map((layout) => pair(`assembly:${layout}`, `R4 · Layout ${layout}`, (scheme) => assembly(layout, scheme)))}
    {pair('charts', 'R4 · Donut centers and heatmap tooltips', (scheme) => <Box flexDirection="column" gap="sm">
      {drawing(mixR3Samples[1]!)}{drawing(mixR3Samples[2]!)}
      <Button key={`R4:heat:hits:${scheme}`} label={showHits ? 'Hide hit areas' : 'Show hit areas'} onPress={setHits} />
      {overlay({ ...overlaySamples[5]!, alignment: showHits }, `R4:heat:${scheme}`)}
    </Box>)}
  </Box>
}
