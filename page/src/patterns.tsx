/** What tells labels apart beside a colour, or without one: the dash of a line, and the texture of an area and of bars. */
import type { Cell } from './api'

/** How a line is dashed, for each pattern in the order that labels take them. The first is the whole line. */
const DASHES = [undefined, '7 4', '2 3', '9 3 2 3', '15 4']

/** How wide a texture is before it comes again, in pixels. */
const SIZE = 8
/** What is left out of a colour, for each pattern but the first, which is the whole of it. */
const TEXTURES = [
  <path d={`M-2,2L2,-2M0,${SIZE}L${SIZE},0M${SIZE - 2},${SIZE + 2}L${SIZE + 2},${SIZE - 2}`} />,
  <circle cx={SIZE / 2} cy={SIZE / 2} r="1.1" fill="var(--bg)" />,
  <path d={`M0,${SIZE / 2}H${SIZE}`} />,
  <path d={`M0,0L${SIZE},${SIZE}M${SIZE},0L0,${SIZE}`} />,
]

/** The pattern of each of *drawn*, by its place among all there are: that of its place in *every* label, or one that is free if it has none. */
export function patternsOf(drawn: Cell[], every: Cell[] = drawn): Map<string, number> {
  const own = new Map(drawn.map((one) => [one, every.indexOf(one)]))
  const free = DASHES.map((_, at) => at).filter((at) => ![...own.values()].includes(at))
  return new Map([...own].map(([one, at]) => [String(one), at in DASHES ? at : (free.shift() ?? 0)]))
}

export const dashOf = (pattern: number) => DASHES[pattern]
/** What to fill a shape with that lies over the colour, in a page that has the `Textures` of *id*. */
export const textureOf = (id: string, pattern: number) => (pattern === 0 ? 'none' : `url(#${id}-${pattern})`)

/** The textures of one chart, by its *id*. They are in the chart itself, so that a picture of it has them too. */
export const Textures = ({ id }: { id: string }) => (
  <svg className="unseen" aria-hidden="true">
    <defs>
      {TEXTURES.map((one, at) => (
        <pattern key={at} id={`${id}-${at + 1}`} width={SIZE} height={SIZE} patternUnits="userSpaceOnUse">
          <g stroke="var(--bg)" strokeWidth="1.6" fill="none">
            {one}
          </g>
        </pattern>
      ))}
    </defs>
  </svg>
)

/** A *pattern* in a legend, in *color*: a piece of the line, or of the area or the bar. */
export const Swatch = ({ id, pattern, color, isLine }: { id: string; pattern: number; color: string; isLine: boolean }) =>
  isLine ? (
    <svg width="30" height="4" aria-hidden="true">
      <path d="M0,2H30" stroke={color} strokeWidth="2" strokeDasharray={dashOf(pattern)} />
    </svg>
  ) : (
    <svg width="18" height="14" aria-hidden="true">
      {[color, textureOf(id, pattern)].map((fill) => (
        <rect key={fill} width="18" height="14" rx="3" fill={fill} />
      ))}
    </svg>
  )
