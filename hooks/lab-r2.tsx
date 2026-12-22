import type { EngineInterface, RenderInput, RenderElement } from 'claude-code'
import { palette } from './svg-kit'
import type { GalleryGroup, Sample } from './svg-kit'
import { mixOverlay, mixR2Samples } from './svg-r2-mix'
import { motionR2Samples } from './svg-r2-motion'
import { overlaySamples } from './svg-r2-overlays'
import type { Overlay } from './svg-r2-overlays'
import { rowDrawings, sessionRows } from './svg-r2-rows'
import { calmSamples, pairSamples } from './svg-r2-verdict'

export const r2Groups: GalleryGroup[] = [
  { id: 'T', label: 'Tooltip overlays', samples: overlaySamples },
  { id: 'U', label: 'Token mix family', samples: mixR2Samples },
  { id: 'V', label: 'Muted / alert pairs + calm verdicts', samples: [...pairSamples, ...calmSamples] },
  { id: 'W', label: 'Advanced motion', samples: motionR2Samples },
  { id: 'X', label: 'Combined session rows', samples: [] }
]

export function renderR2Lab($: EngineInterface, e: RenderInput<'Pane'>): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  const drawing = (item: Sample) => {
    if (e.surface === 'terminal') return <Text dimColor>{item.caption} (SVG unavailable)</Text>
    const { Svg } = $.ui.resolve(e)
    return <Svg source={item.build()} alt={item.caption} width={item.width} height={item.height}
      isInteractive={item.interactive} />
  }
  const overlay = (item: Overlay, id: string) => {
    if (e.surface === 'terminal') return drawing(item)
    // Svg establishes the pixel size. Weighted rows/columns share that exact footprint.
    const ys = [...new Set(item.hits.map((h) => h.y))].sort((a, b) => a - b)
    let cursorY = 0
    return <Box key={`${id}:chart`} position="relative" alignSelf="flex-start" flexShrink={0}>
      {drawing(item)}
      <Box position="absolute" top={0} bottom={0} left={0} right={0} flexDirection="column" gap={0}>
        {ys.flatMap((y) => {
          const hits = item.hits.filter((h) => h.y === y), height = hits[0]!.height, gap = y - cursorY
          cursorY = y + height
          let previousX = 0
          return [<Box height={0} flexGrow={gap} flexShrink={0} />,
            <Box key={`${id}:y:${y}`} flexDirection="row" gap={0} height={0} flexGrow={height} flexShrink={0}>
              {hits.flatMap((hit, i) => {
                const gapX = hit.x - previousX
                previousX = hit.x + hit.width
                const edge = hit.x + hit.width / 2 > item.width / 2
                return [<Box width={0} flexGrow={gapX} flexShrink={0} />,
                  <Box key={`${id}:slot:${y}:${i}`} position="relative" width={0} flexGrow={hit.width} flexShrink={0}>
                    <Box key={`${id}:hit:${y}:${i}`} position="absolute" top={0} bottom={0} left={0} right={0}>
                      <Box position="absolute" top={0} bottom={0} left={0} right={0} borderStyle="single"
                        borderColor={palette.inactive} borderDimColor display={item.alignment ? 'flex' : 'none'}
                        hover={{ ...(item.alignment ? {} : { display: 'flex' as const }),
                          borderColor: palette.accent, borderDimColor: false }} />
                      <Box position="absolute" top={item.below ? undefined : 0} bottom={item.below ? 0 : undefined}
                        left={0} right={0} height={0}>
                        <Box position="absolute" top={item.below ? 0 : undefined} bottom={item.below ? undefined : 0}
                          left={edge ? undefined : 0} right={edge ? 0 : undefined} width={16} display="none"
                          hover={{ display: 'flex' }} borderStyle="round" backgroundColor="subtle" padding="xs">
                          <Text size="caption">{hit.detail}</Text>
                        </Box>
                      </Box>
                    </Box>
                  </Box>]
              })}
              <Box width={0} flexGrow={item.width - previousX} flexShrink={0} />
            </Box>]
        })}
        <Box height={0} flexGrow={item.height - cursorY} flexShrink={0} />
      </Box>
    </Box>
  }
  const rows = () => <Box flexDirection="column" gap="md">{sessionRows.map((row, i) =>
    <Box key={`X:${i}`} position="relative" flexDirection="column" gap="xs" padding={row.airy ? 'md' : 'xs'}
      borderStyle="round" borderColor="subtle" hover={{ backgroundColor: 'subtle' }}>
      <Text size="caption">{`X${i + 1} · ${row.airy ? 'Airy' : 'Dense'}${row.detail ? ' · hover for detail' : ''}`}</Text>
      <Box flexDirection="row" flexWrap="wrap" alignItems="center" gap={row.airy ? 'md' : 'xs'}>
        <Box borderStyle="round" borderColor={row.state === 'failed' ? 'error' : row.state === 'attention' ? 'warning' : 'inactive'}>
          <Text size="caption">{row.state}</Text>
        </Box>
        <Text weight="semibold">{row.title}</Text><Text dimColor>{row.model}</Text>
        {rowDrawings.map((item) => <Box key={`X:${i}:${item.caption}`}>{drawing(item)}</Box>)}
        <Text dimColor>{row.age}</Text>
      </Box>
      {row.detail && <Box position="absolute" top={3} left={0} display="none" hover={{ display: 'flex' }}
        borderStyle="round" backgroundColor="subtle" padding="sm" flexDirection="column">
        <Text size="caption">Review result · 24-hour token detail</Text>{drawing(overlaySamples[0]!)}
      </Box>}
    </Box>)}</Box>
  const group = (entry: GalleryGroup) => {
    try {
      return <Box key={`R2:${entry.id}`} flexDirection="column" marginTop="lg" gap="sm">
        <Text size="heading" weight="bold">{entry.id} · {entry.label}</Text>
        {entry.id === 'X' ? rows() : <Box flexDirection="row" flexWrap="wrap" gap="md">
          {entry.samples.map((item, i) => <Box key={`${entry.id}:${i}`} flexDirection="column" gap="xs">
            <Text size="caption">{`${entry.id}${i + 1} · ${item.caption}`}</Text>
            {entry.id === 'T' ? overlay(overlaySamples[i]!, `T${i}`) : entry.id === 'U' && i === 0
              ? overlay(mixOverlay, 'U0') : drawing(item)}
          </Box>)}
        </Box>}
      </Box>
    } catch { return <Text color="error">Sample failed: R2 {entry.id}</Text> }
  }
  return <Box flexDirection="column" marginTop="lg">
    <Text size="title" weight="bold">R2</Text>
    <Text dimColor>Fixed fake data · hover T1 then outlined T2 · T6 checks every heat cell</Text>
    <Text dimColor>SMIL demo loops · captions describe product reduced-motion behavior; SMIL cannot read that preference</Text>
    {r2Groups.map(group)}
  </Box>
}
