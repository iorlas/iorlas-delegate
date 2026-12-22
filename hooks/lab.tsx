import type { BoxProps, ButtonProps, On, RenderElement, ThemeKey } from 'claude-code'
import type { Row, Spend } from '../types'
import { strip, tailIcon } from './format'
import { renderSvgLab } from './lab-svg'

const PANE = 'delegate-lab'
const sizes = ['caption', 'footnote', 'body', 'heading', 'title'] as const
const weights = ['regular', 'medium', 'semibold', 'bold'] as const
const themes = ['text', 'inverseText', 'inactive', 'subtle', 'suggestion', 'remember', 'success', 'error', 'warning',
  'merged', 'claude', 'permission', 'planMode', 'autoAccept', 'promptBorder', 'bashBorder', 'ide', 'diffAdded',
  'diffRemoved', 'diffAddedDimmed', 'diffRemovedDimmed', 'diffAddedWord', 'diffRemovedWord'] as const satisfies readonly ThemeKey[]
const colours = [...themes, 'muted', 'surface-0', 'surface-1', 'surface-2', 'surface-3', 'border', 'text-muted',
  'text-secondary', 'bg-danger', 'bg-warning', 'bg-success', 'bg-accent', 'fill-accent']
const borders = ['single', 'double', 'round', 'bold', 'singleDouble', 'doubleSingle', 'classic', 'arrow', 'dashed', 'quote']
const spaces = ['xs', 'sm', 'md', 'lg', 'xl', 1, 2] as const
const fills = ['subtle', 'promptBorder', 'diffAddedDimmed', 'surface-2']
const tabs = ['Live', 'Needs you', 'Earlier']
const metrics = { runs: 19, fresh: 20000, out: 1000, new: 21000, hit: 97, median_fresh: 1000,
  new_per_run: 1105, commands_known: 19 }
const spend: Spend = { day: metrics, week: metrics, new: 21000, hit: 97, new_per_run: 1105,
  level: 0, pair: '19 runs · 21k new', note: '', harnesses: [] }
const row: Row = { session_id: 'lab-run', parent_id: 'lab', host: null, owner_label: 'Lab', title: 'Static sample run',
  state: 'done', attempts: 1, reason: '', stuck: false, alert: { level: 'good', why: null }, section: 'Earlier',
  failed: false, issues: false, harness: 'claude', model: 'sonnet', actual_model: null, requested: null,
  created_at: 100, started_at: 100, ended_at: 700, updated_at: 700,
  tokens: { in: 20000, cached: 0, out: 1000, reasoning: null, fresh: 20000, new: 21000 },
  cost_usd: null, cost_source: '', usage_incomplete: false, problems: [], verification_text: '' }

export const registerLab = (on: On) => {
  on('command.run', { command: PANE }, async ($) => {
    await $.ui.open({ id: PANE, title: 'Delegate lab', focus: true, placement: 'full' })
    return { text: 'Delegate lab opened.' }
  })
  on('ui.render', { component: 'Pane', requestId: PANE }, ($, e) => {
    const { Box, Text, Button, Progress, Markdown, Link, Code } = $.ui.resolve(e)
    const svg = (source: string, alt: string, width: number, height: number) => {
      if (e.surface === 'terminal') return <Text dimColor>{alt} (SVG unavailable)</Text>
      const { Svg } = $.ui.resolve({ ...e, surface: e.surface })
      return <Svg source={source} alt={alt} width={width} height={height} isInteractive />
    }
    const sample = (id: string, draw: () => RenderElement) => {
      let content: RenderElement
      try { content = draw() } catch { content = <Text color="error">Sample failed: {id}</Text> }
      return <Box key={`sample:${id}`} flexDirection="column" gap="xs">
        <Text size="caption" dimColor>{id}</Text>{content}
      </Box>
    }
    const group = (id: string, title: string, draw: () => RenderElement[]) => <Box key={`group:${id}`}
      flexDirection="column" gap="md" marginTop="lg">
      <Text size="heading" weight="bold">{id} · {title}</Text>
      <Box flexDirection="row" flexWrap="wrap" gap="md">{draw()}</Box>
    </Box>
    const verdict = (n: number) => {
      const props: BoxProps = { flexDirection: 'row', gap: 'sm', padding: 'sm', borderColor: 'error',
        borderStyle: n === 5 ? undefined : 'round', position: 'relative',
        backgroundColor: [undefined, undefined, 'diffRemovedDimmed', 'bg-danger', 'error'][n] }
      return <Box {...props}>
        {n === 5 && <Box width={1} backgroundColor="error" />}
        <Box position="relative">
          {n === 6 && <Box position="absolute" top={0} left={0} blur={2} backgroundColor="error"><Text>🔴</Text></Box>}
          <Text size="title">🔴</Text>
        </Box>
        <Box flexDirection="column">
          <Text size="heading" weight="bold" color={n === 4 ? 'inverseText' : 'text'}>Three runs need you</Text>
          <Text size="footnote" color={n === 4 ? 'inverseText' : 'error'}>One failed; two results unread</Text>
        </Box>
      </Box>
    }
    const limit = (variant: number, used: number | null) => {
      const value = used === null ? 'no reading' : `${used}%`
      const projected = used === 76 ? 106 : 0
      return <Box flexDirection="column" width={26} padding="sm" borderStyle="round" borderColor="claude">
        <Text weight="semibold">Claude</Text><Text size="heading" weight="bold" tabular>{value}</Text>
        {variant === 1 && <Box flexDirection="row" height={1}>
          <Box flexGrow={used ?? 0} backgroundColor="claude" />
          <Box flexGrow={Math.max(0, projected - (used ?? 0))} backgroundColor="warning" />
          <Box flexGrow={Math.max(0, 100 - Math.max(used ?? 0, projected))} backgroundColor="subtle" />
        </Box>}
        {variant === 2 && <Progress label="Weekly limit" value={used ?? 0} max={100} color="claude" valueText={value} />}
        <Text size="caption" dimColor tabular>{used === null ? 'No usage available' : `Weekly · on pace ${projected}%`}</Text>
      </Box>
    }
    const table = [['Harness', 'Runs', 'New', 'Cached'], ['Claude', '19', '2.0M', '97%'], ['Codex', '10', '120k', '84%']] as const
    return <Box flexDirection="column" padding="md">
      <Text size="title" weight="bold">Delegate lab</Text>
      <Text tabular>{`bodyColumns=${e.props.bodyColumns} surface=${e.surface}`}</Text>
      {group('A', 'Type', () => [
        ...sizes.flatMap((size) => weights.map((weight) => sample(`A ${size} ${weight}`, () =>
          <Text size={size} weight={weight}>Delegate 012345</Text>))),
        sample('A dim', () => <Text dimColor>Dim text</Text>),
        sample('A italic', () => <Text italic>Italic text</Text>),
        ...[false, true].map((tabular) => sample(`A tabular ${tabular}`, () => <Box flexDirection="column">
          {['111.11', '888.88', '012.34'].map((n) => <Text tabular={tabular}>{n}</Text>)}
        </Box>)),
        sample('A mono', () => <Text mono>Mono 012345</Text>)
      ])}
      {group('B', 'Colour', () => colours.map((color) => sample(`B ${color}`, () => <Box flexDirection="column">
        <Box width={12} height={2} backgroundColor={color} /><Text color={color}>{color}</Text>
      </Box>)))}
      {group('C', 'Borders', () => borders.flatMap((borderStyle) => [false, true].flatMap((borderDimColor) =>
        ['claude', 'error', 'subtle', 'inactive'].flatMap((borderColor) => [false, true].map((filled) =>
          sample(`C ${borderStyle} ${borderColor} dim=${borderDimColor} fill=${filled}`, () =>
            <Box borderStyle={borderStyle} borderColor={borderColor} borderDimColor={borderDimColor}
              backgroundColor={filled ? 'subtle' : undefined} padding="sm"><Text>Border</Text></Box>))))))}
      {group('D', 'Spacing', () => [
        ...spaces.map((padding) => sample(`D padding ${padding}`, () =>
          <Box padding={padding} backgroundColor="subtle"><Text>Inset</Text></Box>)),
        ...spaces.map((gap) => sample(`D gap ${gap}`, () => <Box flexDirection="row" gap={gap}>
          {[1, 2, 3].map((n) => <Box backgroundColor="claude"><Text>{n}</Text></Box>)}
        </Box>))
      ])}
      {group('E', 'Verdict', () => [1, 2, 3, 4, 5, 6].map((n) => sample(`E${n}`, () => verdict(n))))}
      {group('F', 'Limit card', () => [1, 2, 3].flatMap((n) => [0, 76, null].map((used) =>
        sample(`F${n} ${used === null ? 'no reading' : used === 76 ? '76% → 106%' : '0%'}`, () => limit(n, used)))))}
      {group('G', 'Tabs', () => [1, 2, 3].map((n) => sample(`G${n}`, () => <Box flexDirection="row" gap="sm">
        {tabs.map((label, i) => n === 2
          ? <Button onPress={() => {}} key={`G2:${i}`} label={label} variant={i === 0 ? 'primary' : 'secondary'} />
          : <Button onPress={() => {}} key={`G${n}:${i}`} plain label={`${label} ${[26, 3, 12][i]}`}
            hotkey={n === 3 ? String(i + 1) : undefined}>
            <Box padding="sm" backgroundColor={i === 0 ? 'claude' : undefined}>
              <Text color={i === 0 ? 'inverseText' : 'text'} dimColor={i !== 0}>{label} </Text>
              <Text tabular>{[26, 3, 12][i]}</Text>
            </Box></Button>)}
      </Box>)))}
      {group('H', 'Rows', () => [1, 2].flatMap((n) => fills.flatMap((fill) => [false, true].flatMap((selected) =>
        [2, 3].map((width) => sample(`H${n} ${fill} selected=${selected} icon=${width}`, () =>
          <Box key={`H${n}:${fill}:${selected}:${width}`} flexDirection="column" padding="sm"
            backgroundColor={selected ? fill : undefined} hover={{ backgroundColor: fill }}>
            <Button onPress={() => {}} key={`row:H${n}:${fill}:${selected}:${width}`} plain label="✅ Fix pane sonnet 12k 2m ago">
              <Box flexDirection="row" gap="sm">
                <Box width={width} flexShrink={0}><Text>✅</Text></Box>
                <Box width={18}><Text weight="semibold" maxLines={1} wrap="truncate-end">Fix pane</Text></Box>
                <Box width={10}><Text size="footnote" dimColor>sonnet</Text></Box>
                <Box width={7}><Text tabular>12k</Text></Box><Box width={8}><Text tabular dimColor>2m ago</Text></Box>
              </Box>
            </Button>
            {n === 2 && <Text size="footnote" color="warning">Waiting for verification</Text>}
          </Box>))))))}
      {group('I', 'Tooltip', () => [
        sample('I1', () => <Box key="I1" position="relative" padding="sm">
          <Text>Hover here: absolute reveal</Text>
          <Box position="absolute" top={2} left={0} display="none" hover={{ display: 'flex' }}
            borderStyle="round" padding="sm" backgroundColor="subtle"><Text>Weekly resets in 2d</Text></Box>
        </Box>),
        sample('I2', () => <Box position="relative" padding="sm">
          <Button onPress={() => {}} key="I2:trigger" label="Hover here: scope" hover={{ scope: 'lab-tooltip' }} />
          <Box position="absolute" top={2} left={0} display="none" hover={{ scope: 'lab-tooltip', display: 'flex' }}
            borderStyle="round" padding="sm" backgroundColor="subtle"><Text>Scope-linked weekly detail</Text></Box>
        </Box>),
        sample('I3', () => svg('<svg xmlns="http://www.w3.org/2000/svg" width="180" height="40">' +
          '<rect width="180" height="40" fill="#987"><title>Weekly resets in 2d</title></rect></svg>',
          'Hover SVG title', 180, 40))
      ])}
      {group('J', 'Activity', () => [
        sample('J1', () => <Box flexDirection="column" gap="sm">{['Claude', 'Codex'].map((name, lane) =>
          <Box flexDirection="row" gap="xs"><Text>{name}</Text>{Array.from({ length: 24 }, (_, hour) =>
            <Box width={1} height={1} backgroundColor={(hour + lane) % 3 === 0 ? 'claude' : 'subtle'} />)}</Box>)}
        </Box>),
        sample('J2', () => svg(strip([row], { start: 0, end: 86400,
          lanes: [{ harness: 'claude', session_ids: [row.session_id], text: 'Claude' }] }, spend, 86400),
          'Current activity strip (static)', 590, 50))
      ])}
      {group('K', 'Table', () => [
        sample('K1', () => <Box flexDirection="column">{table.map((cells) => <Box flexDirection="row">
          {cells.map((text, i) => <Box width={i === 0 ? 12 : 8}><Text tabular>{text}</Text></Box>)}
        </Box>)}</Box>),
        sample('K2', () => {
          const text = [table[0], ['---', '---:', '---:', '---:'], ...table.slice(1)]
            .map((cells) => `| ${cells.join(' | ')} |`).join('\n')
          return <Markdown text={text} />
        })
      ])}
      {group('L', 'Buttons', () => {
        const variants: [string, Omit<ButtonProps, 'onPress'>][] = [['default', {}], ['plain', { plain: true }],
          ['primary', { variant: 'primary' }], ['secondary', { variant: 'secondary' }],
          ['dimColor', { dimColor: true }], ['hotkey', { hotkey: 'b' }]]
        return [...variants.map(([name, props]) => sample(`L ${name}`, () =>
          <Button onPress={() => {}} key={`L:${name}`} label={name} {...props} />)),
          sample('L card', () => <Button onPress={() => {}} key="L:card" plain label="Card sample">
            <Box borderStyle="round" padding="md"><Text>Card sample</Text></Box></Button>)]
      })}
      {renderSvgLab($, e)}
      {group('M', 'Other', () => [
        sample('M working', () => <Progress label="Working" />),
        sample('M link', () => <Link href="https://example.com" label="Example link" />),
        sample('M code', () => <Code source="uv run --locked pytest -q" language="sh" />),
        sample('M session emoji', () => <Text>🏠 🦊 🐙 🦉 🐝 🐢 🦋 🐬 🦔</Text>),
        sample('M status and action icons', () => <Box flexDirection="row" gap="md">
          <Text>✉️ ⚠️ ⏸ ❌ ⏳ ✅ 🏁 ❔</Text>
          <Text>{['message', 'command', 'read', 'edit', 'search', 'test', 'error', 'final']
            .map((kind) => tailIcon(kind, true)).join(' ')}</Text>
        </Box>)
      ])}
    </Box>
  })
}
