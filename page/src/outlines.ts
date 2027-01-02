/** The shapes of a map. The file of a map has them as they stand here, so each of them needs d3-geo and nothing else. */
import { geoAzimuthalEqualArea, geoCentroid, geoCircle, geoDistance } from 'd3-geo'

/**
 * The part of the globe that has *places*, flat, with areas as they are and north up at its middle.
 *
 * It shows a hundred kilometres around a single place, because one point alone has no size to fit. What is farther from
 * the middle than the corners are is left out before it is flat, so a map of a country does not work through the world.
 */
export function flat(places: [number, number][], width: number, height: number, margin: number) {
  const all = { type: 'MultiPoint' as const, coordinates: places }
  const [east, north] = geoCentroid(all)
  const middle: [number, number] = Number.isNaN(east) ? [places[0]![0] + 90, 0] : [east, north]
  const inset = Math.max(0, Math.min(margin, Math.min(width, height) / 2 - 1))
  const near = geoCircle().center(middle).radius(1)()
  const projection = geoAzimuthalEqualArea()
    .rotate([-middle[0], -middle[1]])
    .precision(0)
    .fitExtent([[inset, inset], [width - inset, height - inset]], { type: 'GeometryCollection', geometries: [all, near] }) // prettier-ignore
  const corners = [0, width].flatMap((x) => [0, height].map((y) => projection.invert!([x, y])!))
  const far = (Math.max(...corners.map((one) => geoDistance(middle, one))) / Math.PI) * 180 * 1.05
  return projection.clipAngle(Math.min(far, 179.999)).clipExtent([[0, 0], [width, height]]) // prettier-ignore
}

/**
 * An arrow from one place to another, *wide* pixels wide, that stops short of the dots at its ends.
 *
 * *side* moves it off the line between them: 1 to its right and -1 to its left, so that two directions lie beside each other.
 */
export function arrow([ax, ay]: [number, number], [bx, by]: [number, number], wide: number, side: number) {
  const far = Math.hypot(bx - ax, by - ay)
  const [ux, uy] = [(bx - ax) / far, (by - ay) / far]
  const gap = Math.min(7, far / 4)
  const at = (along: number, off: number) => [ax + ux * along - uy * (off + side * (wide / 2 + 1)), ay + uy * along + ux * (off + side * (wide / 2 + 1))]
  const [start, tip] = [gap, far - gap]
  const barb = wide / 2 + 3.5
  const neck = Math.max(start, tip - barb * 1.5)
  const tail = at(start, -wide / 2)
  return { type: 'Polygon' as const, coordinates: [[tail, at(neck, -wide / 2), at(neck, -barb), at(tip, 0), at(neck, barb), at(neck, wide / 2), at(start, wide / 2), tail]] }
}

/** A slice of a pie at *x* and *y*, from one share of the turn to another, clockwise from the top, a corner each degree. */
export function slice(x: number, y: number, radius: number, from: number, to: number) {
  const count = Math.ceil((to - from) * 360)
  const point = (share: number) => [x + radius * Math.sin(2 * Math.PI * share), y - radius * Math.cos(2 * Math.PI * share)]
  const edge = Array.from({ length: count + 1 }, (_, at) => point(from + ((to - from) * at) / count))
  return { type: 'Polygon' as const, coordinates: [[[x, y], ...edge, [x, y]]] }
}
