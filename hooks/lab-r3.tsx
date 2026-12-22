import type { EngineInterface, RenderInput, RenderElement } from 'claude-code'
import { detailSpark, labDrawing } from './lab-overlay'
import { palette, lanes, limits, sample, svg } from './svg-kit'
import type { GalleryGroup, Sample } from './svg-kit'
import { mixR3Samples } from './svg-r3-mix'
import { tokenBar } from './svg-mix'
import { banner, bannerR3Samples } from './svg-r3-verdict'
import { limitCard, limitR3Samples, thinLimit } from './svg-r3-limits'
import { motionR3Samples, newRowFade, pulseDrawing, pulseSpeeds } from './svg-r3-motion'
import { opsStripe, rowR3Samples, rowVariants, statusPill } from './svg-r3-rows'
import { sessionRows } from './svg-r2-rows'

export const r3Groups: GalleryGroup[] = [
  { id: 'R3a', label: 'Muted token mix', samples: mixR3Samples },
  { id: 'R3b', label: 'Calm banners · three states', samples: bannerR3Samples },
  { id: 'R3c', label: 'Dense rows · all five states', samples: rowR3Samples },
  { id: 'R3d', label: 'Limit cards · four treatments', samples: limitR3Samples },
  { id: 'R3e', label: 'Whole pane · 680px', samples: [] },
  { id: 'R3f', label: 'Motion · state speed / one-shot / arrival', samples: motionR3Samples }
]
export const r3UtilitySamples: Sample[] = [detailSpark, sample('Operations', 120, 14, opsStripe),
  sample('80 × 8 row mix', 80, 8, () => tokenBar(80, 8)),
  ...lanes.flatMap((name, i) => [sample(`${name} thin limit`, 145, 8, () => thinLimit(i)),
    ...[0, 1, 2, 3].map((style) => sample(`${name} card ${style}`, 160, 112, () => limitCard(i, style)))]),
  ...sessionRows.slice(0, 5).map((row) => sample(`Pill ${row.state}`, 84, 32, () => statusPill(row.state, true, 32)))]

export function renderR3Lab($: EngineInterface, e: RenderInput<'Pane'>, speed: number,
  setSpeed: (value: number) => Promise<void>): RenderElement {
  const { Box, Text, Button } = $.ui.resolve(e)
  const { drawing, overlay, detail } = labDrawing($, e)
  const draw = (caption: string, width: number, height: number, build: () => string) => drawing(sample(caption, width, height, build))
  // SVG owns pixel dimensions; Boxes use character cells, not CSS pixels.
  const frame = (key: string, width: number, height: number, content: RenderElement) =>
    <Box key={key} position="relative" alignSelf="flex-start" flexShrink={0}>
      {draw('Layout footprint', width, height, () => svg('', width, height))}
      <Box position="absolute" top={0} left={0} right={0} bottom={0}>{content}</Box>
    </Box>
  const row = (index: number, variant: number, narrow = false, prefix = 'row') => {
    const data = sessionRows[index % 5]!, compact = variant === 3, height = compact ? 24 : 32
    return frame(`${prefix}:${variant}:${index}`, narrow ? 480 : 680, height,
      <Box key={`${prefix}:hover:${variant}:${index}`} position="relative" flexDirection="row" gap={0}
        alignItems="center" flexGrow={1} hover={{ backgroundColor: palette.ink }}>
      {variant === 2 && <Box width={.375} height="100%"
        backgroundColor={data.state === 'failed' ? palette.error : palette.inactive} />}
      {draw(`${data.state} status`, 84, height, () => statusPill(data.state, variant === 4, height))}
      <Box flexGrow={1} minWidth={0}><Text maxLines={1} wrap="truncate-end" size="caption">{data.title}</Text></Box>
      {variant !== 1 && !narrow && <Box width={7}><Text size="caption" dimColor>{data.model}</Text></Box>}
      {draw('30 operations · failures marked', 120, 14, opsStripe)}
      {draw('Token mix', 80, 8, () => tokenBar(80, 8))}
      <Box width={4}><Text size="caption" dimColor>{data.age}</Text></Box>
      {variant === 5 && detail()}
    </Box>)
  }
  const cards = (vertical = false, style = 0) => <Box alignSelf="flex-start"
    flexDirection={vertical ? 'column' : 'row'} gap="xs">
    {lanes.map((name, i) => <Box key={`cards:${vertical}:${style}:${name}`}>
      {draw(`${name} ${limits[i]}%`, 160, 112, () => limitCard(i, style))}
    </Box>)}
  </Box>
  const tabs = () => <Box flexDirection="row" gap="sm">
    {['Now 3', 'Needs you 1', 'Earlier 19'].map((label) => <Button key={`r3tab:${label}`} label={label}
      variant="secondary" onPress={() => {}} />)}
  </Box>
  const grouped = (layout: number) => <Box flexDirection="column" gap="xs" alignSelf="flex-start">
    {['Pane refinement', 'Checks'].map((name, group) => <Box key={`assembly:${layout}:group:${group}`} flexDirection="column">
      <Box backgroundColor={palette.ink} paddingX="xs" flexDirection="row" justifyContent="space-between">
        <Text size="caption" weight="semibold">{name}</Text><Text size="caption" dimColor>{group ? '21k' : '100k'} tokens</Text>
      </Box>
      {Array.from({ length: group ? 2 : 3 }, (_, i) => row(group * 3 + i, 4, layout === 1, `assembly:${layout}:${group}`))}
    </Box>)}
  </Box>
  const assembly = (layout: number) => <Box key={`assembly:${layout}`} flexDirection="column" gap="sm" alignSelf="flex-start">
    <Text size="caption">{['1 · V11 + centered rings + status rows + U1 inline mix',
      '2 · V14 + side rail rings + grouped status rows', '3 · V14 verdict + thin limits + compact rows'][layout]}</Text>
    {layout < 2 ? <>
      {draw('Pane verdict', 680, layout === 0 ? 84 : 48, () => banner('watch', layout === 1, 680))}
      {layout === 0 ? <>{cards()}{tabs()}{grouped(layout)}</> :
        <Box flexDirection="row" gap="sm">{cards(true, 2)}
          <Box flexDirection="column" flexGrow={1} minWidth={0} gap="sm">{tabs()}{grouped(layout)}</Box>
        </Box>}
    </> : <Box flexDirection="column" gap="sm">
      <Text size="caption" weight="semibold">Two results unread · limits have headroom</Text>
      <Box flexDirection="row" gap="sm">{lanes.map((name, i) => <Box key={`thin:${name}`} flexDirection="column">
        <Text size="caption" dimColor>{name} {limits[i]}% · {i === 3 ? '1d' : '2d'} reset</Text>
        {draw(`${name} thin limit`, 145, 8, () => thinLimit(i))}
      </Box>)}</Box>
      {sessionRows.slice(0, 5).map((_, i) => row(i, 3, false, 'minimal'))}
    </Box>}
  </Box>
  const renderGroup = (group: GalleryGroup) => {
    try {
      return <Box key={group.id} flexDirection="column" gap="sm" marginTop="lg">
        <Text size="heading" weight="bold">{group.id} · {group.label}</Text>
        {group.id === 'R3c' ? rowVariants.map((caption, variant) => <Box key={`variant:${variant}`} flexDirection="column"
          alignSelf="flex-start" gap="xs"><Text size="caption">{caption}</Text>
          {sessionRows.slice(0, 5).map((_, i) => row(i, variant))}</Box>) : group.id === 'R3e' ?
          [0, 1, 2].map(assembly) : group.id === 'R3d' ?
            [0, 1, 2, 3].map((style) => <Box key={`limits:${style}`} flexDirection="column" gap="xs">
              <Text size="caption">{limitR3Samples[style]!.caption} · all four limits</Text>
              {style === 0 ? <Box flexDirection="row" gap="xs">{lanes.map((_, i) =>
                overlay({ ...limitR3Samples[1]!, build: () => limitCard(i, style),
                  hits: i === 1 ? limitR3Samples[1]!.hits : [] }, `R3limit:${i}`))}</Box> : cards(false, style)}
            </Box>) : <Box flexDirection="row" flexWrap="wrap" gap="md">
            {group.samples.map((item, i) => <Box key={`${group.id}:${i}`} flexDirection="column" gap="xs">
              <Text size="caption">{item.caption}</Text>
              {group.id === 'R3a' ? overlay(mixR3Samples[i]!, `R3mix:${i}`) :
                group.id === 'R3f' && i === 1 ? <Box key="arrival" position="relative" alignSelf="flex-start">
                  {draw('Arrival tint', 680, 32, () => newRowFade())}
                  <Box position="absolute" top={0} left={0}>
                    <Text size="caption">New row · Inspect pane layout · Codex · now</Text>
                  </Box>
                </Box> : drawing(item)}
            </Box>)}
          </Box>}
        {group.id === 'R3f' && <Box flexDirection="row" alignItems="center" gap="sm">
          {draw(`W3 selected speed ${speed}`, 16, 16, () => pulseDrawing(speed))}
          <Text size="caption">W3 state speed: {pulseSpeeds[speed]}</Text>
          {pulseSpeeds.map((label, i) => <Button key={`speed:${i}`} label={label} variant={speed === i ? 'primary' : 'secondary'}
            onPress={() => setSpeed(i)} />)}
        </Box>}
      </Box>
    } catch { return <Text color="error">Sample failed: {group.id}</Text> }
  }
  return <Box flexDirection="column" marginTop="lg">
    <Text size="title" weight="bold">R3</Text>
    <Text dimColor>Muted refinements · fake data · hover segments, columns, tiles, Codex, then detail rows</Text>
    {r3Groups.map(renderGroup)}
  </Box>
}
