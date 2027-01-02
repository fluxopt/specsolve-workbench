/**
 * A chart as a Python script of its own, for a paper or a talk: what somebody would change is at the top, and the numbers
 * are at the end. It asks neither the workbench nor the model for anything.
 *
 * What is drawn, in which order and in what colour is what `chart.tsx` has decided. The script is written for the one chart,
 * so that all that is in it is about that chart.
 */
import type { Cell, Kind, Labels, Row, Tile } from './api'
import { heading, heightOf, laidOut, measured, shade, sizeOf, ticksOf, type Drawable, type Frame } from './chart'
import { label } from './format'
import { isIn, OVER } from './lines'
import { csv } from './save'
import { stepOf } from './steps'
import { nameOf } from './view'

/** How a line over a chart is dashed in Python, in the order of `lines.ts`. */
const DASHES = ['-', '--', ':']
/** The width of a figure and the most it is high, in cm, as a page has room for, and how many pixels of a tile are one of them. */
const [WIDTH, HIGHEST, PIXELS] = [17, 24, 40]
/** How wide a letter is, in cm, and the most series that a legend names. */
const [LETTER, NAMED] = [0.15, 30]

/** Whether there is a script for *tile*. A map and a Sankey are laid out by the page alone. */
export const hasScript = ({ mark }: Tile) => !['table', 'map', 'sankey'].includes(mark)

/** *css* as a light page has it, in a notation that matplotlib reads. */
function hex(css: string): string {
  const probe = Object.assign(document.createElement('i'), { className: 'paper' })
  probe.style.color = css
  document.body.append(probe)
  const brush = new OffscreenCanvas(1, 1).getContext('2d')!
  brush.fillStyle = getComputedStyle(probe).color
  probe.remove()
  brush.fillRect(0, 0, 1, 1)
  return `#${[...brush.getImageData(0, 0, 1, 1).data.slice(0, 3)].map((one) => one.toString(16).padStart(2, '0')).join('')}`
}

const quoted = (text: string) => (/['\\\p{C}]/u.test(text) ? JSON.stringify(text) : `'${text}'`)
/** A label as the script reads it from its numbers, in which one that is missing is empty. */
const literal = (kind: Kind, one: Cell) => (kind === 'number' && typeof one === 'number' ? String(one) : quoted(one === null ? '' : String(one)))
/** *text* between three quotes, where a backslash and three quotes would be something else. */
const block = (text: string) => text.replaceAll('\\', '\\\\').replaceAll('"""', '""\\"')

function dict(entries: [string, string][]): string {
  const some = entries.map(([key, value]) => `${key}: ${value}`)
  return some.join(', ').length < 90 ? `{${some.join(', ')}}` : `{\n${some.map((one) => `    ${one},\n`).join('')}}`
}

/** The names beside an axis as a dictionary. Of labels that are in no order of size it has all, and the script their order from it. */
function ticked(frame: Frame, column: string, labels: Cell[], most: number) {
  const kind = frame.columns[column]!
  const isListed = kind === 'text' || labels.some((one, at) => at > 0 && one! < labels[at - 1]!)
  const named: (readonly [Cell, string])[] = isListed
    ? labels.map((one) => [one, label(one, stepOf(frame.tile, column))])
    : [...ticksOf(frame, column, labels, most)].map(([one, name]) => [kind === 'number' ? Number(one) : one, name])
  return { names: dict(named.map(([one, name]) => [literal(kind, one), quoted(name)])), isListed, letters: named.reduce((sum, [, name]) => sum + name.length + 2, 0) }
}

/** The numbers that are drawn, and under them those of the lines over them, which every panel has of its own. */
function numbersOf(frame: Frame, rows: Row[], panels: Cell[], used: string[]): string {
  const { tile, columns, along, value, lines } = frame
  const over = panels.flatMap((panel) =>
    lines.flatMap(({ name, rows }) => rows.filter((row) => isIn(row, tile.facet, panel)).map((row) => ({ [along]: row[along]!, ...(tile.facet && { [tile.facet]: panel }), [value]: row.value!, [OVER]: name }))),
  )
  const kept = Object.fromEntries([...used, ...(lines.length > 0 ? [OVER] : [])].map((name) => [name, columns[name] ?? 'text']))
  return csv({ columns: kept, rows: [...rows, ...over] }).replaceAll('\r\n', '\n')
}

interface Asked {
  tile: Tile
  table: Drawable
  labels: Labels
  compared: string
  /** The name of the file that it will be. */
  file: string
  /** What it is of and where it is from, a line each. */
  about: string[]
}

/** What every part of the script asks of the chart. */
function planned({ tile: asked, table, labels, compared }: Asked) {
  const { frame, sorted, panels } = laidOut(asked, table, labels, compared)
  const { tile, columns, along, value, sideways, steps } = frame
  const isCells = tile.mark === 'cells'
  const isBars = tile.mark === 'bar' || tile.mark === 'grouped'
  const color = isCells ? null : tile.color
  /** Whether each label has a place of its own along the axis. Else it is a number, a time or a duration, which is its own place. */
  const isPlaced = isCells || isBars || columns[along] === 'text'
  return {
    ...frame, frame, rows: sorted, panels, color, isCells, isBars, isPlaced,
    isStacked: tile.mark === 'bar' || tile.mark === 'area',
    isTime: !isPlaced && columns[along] === 'time',
    /** The axis that the labels are on, and the one that the numbers are on. */
    axes: sideways ? (['y', 'x'] as const) : (['x', 'y'] as const),
    /** The columns that are drawn by. */
    used: [...new Set([tile.facet, color, isCells ? tile.y : null, along, value].filter((one) => one !== null))],
    ticks: tile.duration || (!isPlaced && columns[along] === 'time') ? null : ticked(frame, along, steps, sideways ? 40 : isPlaced ? 12 : 8),
    down: isCells ? ticked(frame, tile.y!, frame.down, 40) : null,
    /** How many panels are beside each other. */
    across: Math.min(panels.length, 3),
  } // prettier-ignore
}
type Plan = ReturnType<typeof planned>

/** What somebody would change, each by a name of its own. */
function settings(plan: Plan): string[] {
  const { frame, tile, columns, along, value, panels, kinds, lines, low, high, color, colour, sideways, isCells, axes, ticks, down, across, around, durationUnit } = plan
  const scale = (column: string) => (tile.duration ? durationUnit : columns[column] === 'number' && stepOf(tile, column) !== '.hour' ? column : '')
  const names = { [axes[0]]: scale(along), [axes[1]]: isCells ? scale(tile.y!) : measured(frame) } as Record<'x' | 'y', string>
  const height = Math.min(HIGHEST, (heightOf(frame, panels.length) / PIXELS) * Math.ceil(panels.length / across))
  const size = sizeOf(frame)
  /** An end of the axis that the tile leaves open is at 0 where nothing is beyond that, and up to the numbers else. */
  const end = (at: 0 | 1, found: number) => tile.axis?.[at] ?? (isCells || (found === 0 && low !== high) ? found : 'None')
  const range = isCells && around ? [-size, size] : [end(0, low), end(1, high)]
  const ramp = around ? [-size, -size / 2, 0, size / 2, size] : [low, (low + high) / 2, high]
  const series: [string, string, string][] =
    color === null ? [[quoted(value), tile.show === null ? value : nameOf(tile.show), value]] : kinds.map((one) => [literal(columns[color]!, one), label(one, stepOf(tile, color)), String(one)])
  return [
    `TITLE = ${quoted(tile.title)}`,
    `X_LABEL, Y_LABEL = ${quoted(names.x)}, ${quoted(names.y)}`,
    ...(isCells ? [`COLOR_LABEL = ${quoted(measured(frame))}`] : []),
    `WIDTH, HEIGHT = ${WIDTH}, ${Math.round(height * 2) / 2}  # in cm`,
    "KINDS = ['pdf', 'svg', 'png']",
    `RANGE = (${range.join(', ')})  # where the ${isCells ? 'colours start and end' : 'axis starts and ends. None leaves it to the numbers'}`,
    ...(sideways && color === null ? [`FORMAT = '{:,.${Math.max(high, -low) >= 1000 ? 0 : 2}f}'  # of the number at each bar`] : []),
    '',
    '# What each label is called, in the order that they are drawn in. One that is taken out is not drawn.',
    ...(tile.facet === null ? [] : [`PANELS = ${dict(panels.map((one) => [literal(columns[tile.facet!]!, one), quoted(heading(tile.facet!, { [tile.facet!]: one }, tile))]))}`]),
    ...(isCells ? [] : [`SERIES = ${dict(series.map(([one, name, kind]) => [one, `(${quoted(name)}, '${hex(colour(kind))}')`]))}`]),
    ...(lines.length > 0 ? [`LINES = ${dict(lines.map(({ name }, nth) => [quoted(name), `(${quoted(name)}, '${DASHES[nth]}')`]))}`] : []),
    ...(ticks ? [`${axes[0].toUpperCase()}_TICKS = ${ticks.names}`] : []),
    ...(down ? [`Y_TICKS = ${down.names}`] : []),
    ...(isCells ? ['', "# The name of one that matplotlib has does as well, such as 'viridis'.", `COLORS = LinearSegmentedColormap.from_list('', [${ramp.map((one) => `'${hex(shade(frame, one))}'`).join(', ')}])`] : []),
    '',
    'STYLE = {',
    "    'font.family': 'sans-serif',",
    "    'font.sans-serif': ['Arial', 'Helvetica', 'DejaVu Sans'],",
    "    'font.size': 8,",
    "    'figure.titlesize': 9,",
    "    'axes.titlesize': 8,",
    "    'axes.spines.top': False,",
    "    'axes.spines.right': False,",
    `    'axes.grid': ${isCells ? 'False' : 'True'},`,
    `    'axes.grid.axis': '${axes[1]}',`,
    "    'axes.axisbelow': True,",
    "    'grid.color': '#e3e3df',",
    "    'grid.linewidth': 0.5,",
    "    'lines.linewidth': 1.2,",
    "    'lines.markersize': 3,",
    "    'legend.frameon': False,",
    "    'savefig.dpi': 300,",
    "    'pdf.fonttype': 42,  # letters stay letters, as journals ask",
    "    'svg.fonttype': 'none',",
    '}',
  ]
}

/** What the function that draws a panel is given beside its rows: the labels that have a place, in order. */
const given = ({ isPlaced, isCells }: Plan) => [...(isPlaced ? ['steps'] : []), ...(isCells ? ['down'] : [])]

/** The figure: its numbers, its panels, and what stands around them. */
function main(plan: Plan): string[] {
  const { tile, columns, along, value, color, kinds, lines, sideways, isCells, isPlaced, isStacked, isTime, axes, used, ticks, down } = plan
  const text = [...used, ...(lines.length > 0 ? [OVER] : [])].filter((one) => one !== value && columns[one] !== 'number' && !(isTime && one === along))
  const order = (column: string, isListed: boolean, side: string) => (isListed ? `[*${side.toUpperCase()}_TICKS]` : `sorted(rows[${quoted(column)}].unique())`)
  const draw = (rows: string) => `${isCells ? 'image = ' : ''}draw(${['ax', rows, ...given(plan)].join(', ')})`
  const [first, all] = tile.facet === null ? ['ax', 'ax'] : ['axes[0, 0]', 'axes']
  return [
    'plt.rcParams.update(STYLE)',
    `text = ${dict(text.map((one) => [quoted(one), 'str']))}`,
    `rows = pd.read_csv(io.StringIO(NUMBERS), dtype=text${isTime ? `, parse_dates=[${quoted(along)}]` : ''}, keep_default_na=False)`,
    ...(isPlaced ? [`steps = ${order(along, ticks!.isListed, axes[0])}`] : []),
    ...(down ? [`down = ${order(tile.y!, down.isListed, 'y')}`] : []),
    'size = (WIDTH / 2.54, HEIGHT / 2.54)',
    ...(tile.facet === null
      ? ["fig, ax = plt.subplots(figsize=size, layout='constrained')", draw('rows'), 'ax.set(xlabel=X_LABEL, ylabel=Y_LABEL)']
      : [
          'across = min(len(PANELS), 3)',
          'fig, axes = plt.subplots(',
          "    -(-len(PANELS) // across), across, figsize=size, sharex=True, sharey=True, squeeze=False, layout='constrained'",
          ')',
          'for ax, (panel, name) in zip(axes.flat, PANELS.items()):',
          `    ${draw(`rows[rows[${quoted(tile.facet)}] == panel]`)}`,
          '    ax.set(title=name, xlabel=X_LABEL)',
          '    ax.tick_params(labelbottom=True)',
          'for ax in axes[:, 0]:',
          '    ax.set_ylabel(Y_LABEL)',
          'for ax in axes.flat[len(PANELS) :]:',
          '    ax.set_visible(False)',
        ]),
    ...(isCells ? [`fig.colorbar(image, ax=${all}, label=COLOR_LABEL)`] : [`${first}.set_${axes[1]}lim(RANGE)`]),
    ...(sideways ? [`${first}.invert_yaxis()`] : []),
    ...((color !== null && kinds.length <= NAMED) || lines.length > 0
      ? [
          `handles, names = ${first}.get_legend_handles_labels()`,
          'entries = dict(zip(names, handles))',
          `fig.legend(entries.values(), entries.keys(), loc='outside right upper'${isStacked && !sideways ? ', reverse=True' : ''})`,
        ]
      : []),
    "fig.suptitle(TITLE, x=0.01, ha='left')",
    'for kind in KINDS:',
    "    fig.savefig(Path(__file__).with_suffix(f'.{kind}'))",
  ]
}

/** One panel: what is drawn in it, the lines over that, and the names beside its axes. */
function draw(plan: Plan): string[] {
  const { tile, lines, low, high, sideways, isCells, isPlaced, isTime, isBars, axes, ticks, across } = plan
  const [side] = axes
  const names = (which: string, labels: string, more = '') => `ax.set_${which}ticks([${labels}.index(one) for one in ${which.toUpperCase()}_TICKS], ${which.toUpperCase()}_TICKS.values()${more})`
  const turned = !sideways && ticks !== null && ticks.letters * LETTER > (0.8 * WIDTH) / across ? ', rotation=90' : isBars ? ', rotation=0' : ''
  const lined = lines.length > 0
  return [
    ...(lined ? [`over, rows = rows[rows[${quoted(OVER)}] != ''], rows[rows[${quoted(OVER)}] == '']`] : []),
    ...(isPlaced && !isCells && (tile.mark === 'line' || lined) ? ['at = {step: place for place, step in enumerate(steps)}'] : []),
    ...marks(plan),
    ...(lined ? overlaid(plan) : []),
    ...(!isCells && low <= 0 && high >= 0 ? [`ax.ax${sideways ? 'v' : 'h'}line(0, color='gray', linewidth=0.6)`] : []),
    ...(isPlaced ? [names(side, 'steps', turned)] : []),
    ...(isTime ? [`locator = AutoDateLocator(minticks=3, maxticks=${Math.floor(12 / across)})`, 'ax.xaxis.set(major_locator=locator, major_formatter=ConciseDateFormatter(locator))'] : []),
    ...(!isPlaced && ticks ? [`ax.set_xticks([*X_TICKS], X_TICKS.values()${turned})`] : []),
    ...(isCells ? [names('y', 'down'), 'return image'] : []),
  ]
}

/** Where the rows of the variable *rows* are along the axis. */
const placed = ({ along, isPlaced }: Plan, rows: string) => `${rows}[${quoted(along)}]${isPlaced ? '.map(at)' : ''}`

/** The lines over a chart. Over bars that each have a name, a line is a piece at each. */
function overlaid(plan: Plan): string[] {
  const { columns, along, value, isBars } = plan
  const [x, y] = [placed(plan, 'one'), `one[${quoted(value)}]`]
  const isPieces = isBars && columns[along] === 'text'
  return [
    'for line, (name, dash) in LINES.items():',
    `    one = over[over[${quoted(OVER)}] == line]`,
    isPieces ? `    ax.hlines(${y}, ${x} - 0.4, ${x} + 0.4, color='black', linestyle=dash, label=name)` : `    ax.plot(${x}, ${y}, color='black', linestyle=dash, label=name)`,
  ]
}

/** The mark of the tile, as matplotlib draws it. */
function marks(plan: Plan): string[] {
  const { tile, along, value, color, steps, sideways, isStacked, isPlaced, isBars, isCells, axes } = plan
  const x = quoted(along)
  if (isCells)
    return [
      `table = rows.pivot(index=${quoted(tile.y!)}, columns=${x}, values=${quoted(value)}).reindex(index=down, columns=steps)`,
      "image = ax.imshow(table, cmap=COLORS, vmin=RANGE[0], vmax=RANGE[1], aspect='auto', interpolation='nearest')",
    ]
  if (tile.mark === 'line') {
    const [rows, y] = color === null ? ['rows', 'one[series]'] : [`rows[rows[${quoted(color)}] == series]`, `one[${quoted(value)}]`]
    const isDotted = !tile.duration && steps.length <= 12
    return [
      'for series, (name, color) in SERIES.items():',
      `    one = ${rows}`,
      tile.duration ? `    ax.step([0, *one[${x}]], [*${y}[:1], *${y}], where='pre', color=color, label=name)` : `    ax.plot(${placed(plan, 'one')}, ${y}, color=color, label=name${isDotted ? ", marker='o'" : ''})`,
      ...(isDotted ? [] : ['ax.margins(x=0)']),
    ]
  }
  const wide = color === null ? `rows.set_index(${x})` : `rows.set_index([${x}, ${quoted(color)}])[${quoted(value)}].unstack()`
  const table = `table = ${wide}.reindex(${isPlaced ? 'index=steps, ' : ''}columns=[*SERIES])`
  if (isBars)
    return [
      table,
      'names, colors = zip(*SERIES.values())',
      'bars = table.set_axis(names, axis=1).plot',
      `bars.bar${sideways ? 'h' : ''}(ax=ax, stacked=${isStacked ? 'True' : 'False'}, width=0.75, color=colors, edgecolor='white', linewidth=0.5, legend=False)`,
      `ax.grid(False, axis='${axes[0]}')`,
      ...(sideways && color === null ? ['ax.bar_label(ax.containers[0], fmt=FORMAT, padding=3)', 'ax.margins(x=0.15)'] : []),
    ]
  return [
    table,
    `x = ${isPlaced ? 'range(len(steps))' : 'table.index'}`,
    'for half in (table.clip(lower=0), table.clip(upper=0)):',
    '    top = half.fillna(0).cumsum(axis=1)',
    '    for series, (name, color) in SERIES.items():',
    '        ax.fill_between(x, top[series] - half[series], top[series], color=color, linewidth=0, label=name)',
    'ax.margins(x=0)',
  ]
}

/** The script of a tile, which `uv run` draws with the packages of today, whenever it runs. */
export function scriptOf(asked: Asked): string {
  const plan = planned(asked)
  const inside = (some: string[]) => some.map((one) => `    ${one.replaceAll('\n', '\n    ')}`)
  return [
    '# /// script',
    '# requires-python = ">=3.11,<3.16"',
    '# dependencies = ["matplotlib>=3.10", "pandas>=2.2"]',
    '#',
    '# [tool.uv]',
    `# exclude-newer = "${new Date().toISOString().slice(0, 19)}Z"`,
    '# ///',
    `"""${block([asked.tile.title || 'A chart', '', `\`uv run ${asked.file}\` draws it beside this file, as a PDF, an SVG and a PNG.`, '', ...asked.about].join('\n'))}`,
    '"""',
    '',
    'import io',
    'from pathlib import Path',
    '',
    'import matplotlib.pyplot as plt',
    'import pandas as pd',
    ...(plan.isCells ? ['from matplotlib.colors import LinearSegmentedColormap'] : []),
    ...(plan.isTime ? ['from matplotlib.dates import AutoDateLocator, ConciseDateFormatter'] : []),
    '',
    ...settings(plan),
    '',
    '',
    'def main():',
    ...inside(main(plan)),
    '',
    '',
    `def draw(${['ax', 'rows', ...given(plan)].join(', ')}):`,
    ...inside(draw(plan)),
    '',
    '',
    `NUMBERS = """\\\n${block(numbersOf(plan.frame, plan.rows, plan.panels, plan.used))}"""`,
    '',
    "if __name__ == '__main__':",
    '    main()',
    '',
  ].join('\n')
}
