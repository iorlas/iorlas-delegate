import type { EngineInterface, RenderInput, RenderElement } from 'claude-code'
import type { GalleryGroup } from './svg-kit'
import { mixOverlay, mixR2Samples } from './svg-r2-mix'
import { motionR2Samples } from './svg-r2-motion'
import { overlaySamples } from './svg-r2-overlays'
import { labDrawing } from './lab-overlay'
import { rowDrawings, sessionRows } from './svg-r2-rows'
import { calmSamples, pairSamples } from './svg-r2-verdict'

export const r2Groups: GalleryGroup[] = [
  { id: 'T', label: 'Tooltip overlays', samples: overlaySamples },
  { id: 'U', label: 'Token mix family', samples: mixR2Samples },
  { id: 'V', label: 'Muted / alert pairs + calm verdicts', samples: [...pairSamples, ...calmSamples] },
  { id: 'W', label: 'Advanced motion', samples: motionR2Samples },
  { id: 'X', label: 'Combined session rows', samples: [] }
]

export function renderR2Lab($: EngineInterface, e: RenderInput<'Pane'>, showHits: boolean, setHits: () => Promise<void>): RenderElement {
  const { Box, Text, Button } = $.ui.resolve(e)
  const { drawing, overlay, detail } = labDrawing($, e)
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
      {row.detail && detail()}
    </Box>)}</Box>
  const group = (entry: GalleryGroup) => {
    try {
      return <Box key={`R2:${entry.id}`} flexDirection="column" marginTop="lg" gap="sm">
        <Text size="heading" weight="bold">{entry.id} · {entry.label}</Text>
        {entry.id === 'X' ? rows() : <Box flexDirection="row" flexWrap="wrap" gap="md">
          {entry.samples.map((item, i) => <Box key={`${entry.id}:${i}`} flexDirection="column" gap="xs">
            <Text size="caption">{`${entry.id}${i + 1} · ${item.caption}`}</Text>
            {entry.id === 'T' && i === 5 && <Button key="heat:hits" label={showHits ? 'Hide hit areas' : 'Show hit areas'}
              onPress={setHits} />}
            {entry.id === 'T' ? overlay({ ...overlaySamples[i]!,
              alignment: i === 5 ? showHits : overlaySamples[i]!.alignment }, `T${i}`) : entry.id === 'U' && i === 0
              ? overlay(mixOverlay, 'U0') : drawing(item)}
          </Box>)}
        </Box>}
      </Box>
    } catch { return <Text color="error">Sample failed: R2 {entry.id}</Text> }
  }
  return <Box flexDirection="column" marginTop="lg">
    <Text size="title" weight="bold">R2</Text>
    <Text dimColor>Fixed fake data · hover T1 then outlined T2 · T6 hit areas off by default</Text>
    <Text dimColor>SMIL demo loops · captions describe product reduced-motion behavior; SMIL cannot read that preference</Text>
    {r2Groups.map(group)}
  </Box>
}
