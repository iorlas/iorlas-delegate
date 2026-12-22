import type { EngineInterface, RenderInput, RenderElement } from 'claude-code'
import { palette } from './svg-kit'
import type { Sample } from './svg-kit'
import type { Overlay, Hit } from './svg-r2-overlays'
import { sparkLine } from './svg-r2-overlays'
import { path, svg } from './svg-kit'

export const detailSpark = { caption: '24h tokens', width: 288, height: 48,
  build: () => svg(path(sparkLine(280, 40, 4, 4), 'none', `stroke="${palette.accent}" stroke-width="2"`), 288, 48) }

export function labDrawing($: EngineInterface, e: RenderInput<'Pane'>) {
  const { Box, Text } = $.ui.resolve(e)
  const drawing = (item: Sample) => {
    if (e.surface === 'terminal') return <Text dimColor>{item.caption} (SVG unavailable)</Text>
    const { Svg } = $.ui.resolve(e)
    return <Svg source={item.build()} alt={item.caption} width={item.width} height={item.height}
      isInteractive={item.interactive} />
  }
  const overlay = (item: Overlay, id: string) => {
    if (e.surface === 'terminal') return drawing(item)
    const reveal = (hit: Hit, i: number) => {
      const edge = hit.x + hit.width / 2 > item.width / 2
      const available = edge ? hit.x + hit.width : item.width - hit.x
      const cap = item.clamp ? Math.floor(available / 8) : 52
      const below = item.clamp ? hit.y < item.height / 2 : item.below
      return <Box key={`${id}:hit:${i}`} position="relative" height={0} flexGrow={hit.height} flexShrink={0}>
        <Box position="absolute" top={0} bottom={0} left={0} right={0} borderStyle="single"
          borderColor={palette.inactive} borderDimColor display={item.alignment ? 'flex' : 'none'}
          hover={{ ...(item.alignment ? {} : { display: 'flex' as const }),
            borderColor: palette.accent, borderDimColor: false }} />
        <Box position="absolute" top={below ? undefined : 0} bottom={below ? 0 : undefined}
          left={0} right={0} height={0}>
          <Box position="absolute" top={below ? 0 : undefined} bottom={below ? undefined : 0}
            left={edge ? undefined : 0} right={edge ? 0 : undefined} width={Math.min(cap, hit.detail.length + 4)}
            display="none" hover={{ display: 'flex' }} borderStyle="round" borderColor="inactive"
            backgroundColor={palette.ink} padding="sm">
            <Text size="caption" color="text" maxLines={1} wrap="truncate-end">{hit.detail}</Text>
          </Box>
        </Box>
      </Box>
    }
    // Split only between hit bounds: no full-chart transparent siblings intercept another cell.
    const tracks = (hits: Hit[], x: number, y: number, width: number, height: number): RenderElement => {
      if (hits.length <= 1) {
        const hit = hits[0]
        if (!hit) return <Box />
        return <Box flexDirection="row" gap={0} flexGrow={1}>
          <Box width={0} flexGrow={hit.x - x} flexShrink={0} />
          <Box width={0} flexGrow={hit.width} flexShrink={0} flexDirection="column" gap={0}>
            <Box height={0} flexGrow={hit.y - y} flexShrink={0} />
            {reveal(hit, item.hits.indexOf(hit))}
            <Box height={0} flexGrow={y + height - hit.y - hit.height} flexShrink={0} />
          </Box>
          <Box width={0} flexGrow={x + width - hit.x - hit.width} flexShrink={0} />
        </Box>
      }
      for (const axis of ['x', 'y'] as const) {
        const size = axis === 'x' ? 'width' : 'height', start = axis === 'x' ? x : y
        const length = axis === 'x' ? width : height
        const cuts = [...new Set(hits.map((h) => h[axis]))].sort((a, b) =>
          Math.abs(a - start - length / 2) - Math.abs(b - start - length / 2))
        for (const cut of cuts) {
          const before = hits.filter((h) => h[axis] + h[size] <= cut)
          const after = hits.filter((h) => h[axis] >= cut)
          if (!before.length || !after.length || before.length + after.length !== hits.length) continue
          const first = cut - start, second = length - first, horizontal = axis === 'x'
          return <Box flexDirection={horizontal ? 'row' : 'column'} flexGrow={1} gap={0}>
            <Box width={horizontal ? 0 : undefined} height={horizontal ? undefined : 0} flexGrow={first} flexShrink={0}>
              {tracks(before, x, y, horizontal ? first : width, horizontal ? height : first)}
            </Box>
            <Box width={horizontal ? 0 : undefined} height={horizontal ? undefined : 0} flexGrow={second} flexShrink={0}>
              {tracks(after, horizontal ? cut : x, horizontal ? y : cut, horizontal ? second : width,
                horizontal ? height : second)}
            </Box>
          </Box>
        }
      }
      throw Error('Overlay hit rectangles overlap')
    }
    return <Box key={`${id}:chart`} position="relative" alignSelf="flex-start" flexShrink={0}>
      {drawing(item)}
      <Box position="absolute" top={0} bottom={0} left={0} right={0}>
        {tracks(item.hits, 0, 0, item.width, item.height)}
      </Box>
    </Box>
  }

  const detail = () => e.surface === 'terminal' ? <Text dimColor>24h detail (SVG unavailable)</Text> :
    <Box position="absolute" top={0} left={0} right={0} height={0}>
    <Box position="absolute" bottom={0} left={0} width={42} display="none"
      hover={{ display: 'flex' }} borderStyle="round" borderColor="inactive" backgroundColor={palette.ink}
      padding="sm" flexDirection="column" gap={0}>
      {drawing(detailSpark)}
      <Text size="caption" color="text">24h · 100k tokens</Text>
      <Text size="caption" color="text">30 operations · 2 failures</Text>
      <Text size="caption" color="text">Claude · last active 1m ago</Text>
    </Box></Box>
  return { drawing, overlay, detail }
}
