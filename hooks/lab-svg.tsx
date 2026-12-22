import type { EngineInterface, RenderInput, RenderElement } from 'claude-code'
import { badgeSamples } from './svg-badge'
import { barSamples, gaugeSamples } from './svg-gauge'
import { palette } from './svg-kit'
import type { GalleryGroup } from './svg-kit'
import { miscSamples } from './svg-misc'
import { mixSamples } from './svg-mix'
import { motionSamples } from './svg-motion'
import { sparkSamples } from './svg-spark'
import { timelineSamples } from './svg-timeline'
import { verdictSamples } from './svg-verdict'

export const svgGroups: GalleryGroup[] = [
  { id: 'S1', label: 'Limit gauges', samples: gaugeSamples },
  { id: 'S2', label: 'Limit bars', samples: barSamples },
  { id: 'S3', label: 'Token spend · 24 hours', samples: sparkSamples },
  { id: 'S4', label: 'Working / live pulse', samples: motionSamples },
  { id: 'S5', label: 'Operations · 30 ticks', samples: timelineSamples },
  { id: 'S6', label: 'Status badges / chips', samples: badgeSamples },
  { id: 'S7', label: 'Verdict banner art', samples: verdictSamples },
  { id: 'S8', label: 'Token mix', samples: mixSamples },
  { id: 'S9', label: 'Miscellany', samples: miscSamples }
]

export function renderSvgLab($: EngineInterface, e: RenderInput<'Pane'>): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  const drawGroup = (group: GalleryGroup) => {
    try {
      const panels = ['S1', 'S2', 'S6'].includes(group.id) ? [false, true] : [false]
      return <Box key={`svg-group:${group.id}`} flexDirection="column" gap="sm" marginTop="lg">
        <Text size="heading" weight="bold">{group.id} · {group.label}</Text>
        {panels.map((dark) => <Box key={`${group.id}:${dark}`} flexDirection="column" gap="sm"
          backgroundColor={dark ? palette.ink : undefined} padding="sm">
          {panels.length > 1 && <Text color={dark ? palette.inactive : 'text'}>{dark ? 'Dark panel' : 'Default background'}</Text>}
          <Box flexDirection="row" flexWrap="wrap" gap="md">{group.samples.map((item, i) => {
            const id = `${group.id}${String.fromCharCode(97 + i)}`
            const alt = `${id} · ${item.caption}`
            let drawing: RenderElement
            if (e.surface === 'terminal') drawing = <Text dimColor>{alt}</Text>
            else {
              const { Svg } = $.ui.resolve(e)
              drawing = <Svg source={item.build()} alt={alt} width={item.width} height={item.height}
                isInteractive={item.interactive} />
            }
            return <Box key={`${id}:${dark}`} flexDirection="column" gap="xs">
              <Text size="caption" color={dark ? palette.inactive : 'text'}>{alt}</Text>{drawing}
            </Box>
          })}</Box>
        </Box>)}
      </Box>
    } catch { return <Text color="error">Sample failed: {group.id}</Text> }
  }
  return <Box flexDirection="column" marginTop="lg">
    <Text size="title" weight="bold">SVG</Text>
    <Text dimColor>Fixed fake data · compare lettered variants · hover points and ticks for details</Text>
    {svgGroups.map(drawGroup)}
  </Box>
}
