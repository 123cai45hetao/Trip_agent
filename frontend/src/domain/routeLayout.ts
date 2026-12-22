import type { ItineraryDay } from '@/types/api'
import { dayAccent, spotNumberBefore, type DayAccent } from './itinerary'

/**
 * 路线示意的纯排版算法。
 *
 * 后端没有给景点经纬度，所以这里只按「第几天、第几个景点」放到固定的插画坐标上，
 * 连线的唯一含义是行程先后顺序；它不是地图投影，不能用来估算真实方位或距离。
 */

export const ROUTE_VIEWBOX = { width: 600, height: 760 } as const

export interface Point {
  x: number
  y: number
}

export interface RouteMarker {
  key: string
  dayIndex: number
  itemIndex: number
  spotIndex: number
  number: number
  name: string
  point: Point
  color: string
  accent: DayAccent
}

export interface RoutePath {
  dayIndex: number
  color: string
  accent: DayAccent
  d: string
  markers: RouteMarker[]
}

const COORD_POOLS: readonly (readonly Point[])[] = [
  [
    { x: 122, y: 560 },
    { x: 206, y: 622 },
    { x: 318, y: 586 },
    { x: 234, y: 496 },
    { x: 112, y: 466 },
    { x: 372, y: 666 },
    { x: 164, y: 690 },
    { x: 300, y: 720 },
  ],
  [
    { x: 376, y: 206 },
    { x: 468, y: 278 },
    { x: 424, y: 374 },
    { x: 328, y: 314 },
    { x: 518, y: 168 },
    { x: 540, y: 356 },
    { x: 292, y: 236 },
    { x: 462, y: 430 },
  ],
  [
    { x: 132, y: 212 },
    { x: 232, y: 272 },
    { x: 156, y: 340 },
    { x: 294, y: 176 },
    { x: 328, y: 390 },
    { x: 98, y: 316 },
    { x: 250, y: 438 },
    { x: 370, y: 300 },
  ],
]

export function markerPoint(dayIndex: number, spotIndex: number): Point {
  const pool = COORD_POOLS[((dayIndex % COORD_POOLS.length) + COORD_POOLS.length) % COORD_POOLS.length]!
  const base = pool[spotIndex % pool.length]!
  const epoch = Math.floor(dayIndex / COORD_POOLS.length)
  const wrap = Math.floor(spotIndex / pool.length)
  const dx = (epoch ? 16 + epoch * 3 : 0) + (wrap ? 12 + wrap * 4 : 0)
  const dy = (epoch ? 12 + epoch * 3 : 0) + (wrap ? 10 + wrap * 3 : 0)
  return {
    x: Math.min(ROUTE_VIEWBOX.width - 34, Math.max(28, base.x + dx)),
    y: Math.min(ROUTE_VIEWBOX.height - 56, Math.max(42, base.y + dy)),
  }
}

const round = (value: number): number => Math.round(value * 100) / 100

/** Catmull-Rom 转三次贝塞尔，画一条经过所有编号点的平滑「顺序线」。 */
export function smoothPath(points: Point[]): string {
  if (points.length === 0) return ''
  const first = points[0]!
  if (points.length === 1) return `M ${round(first.x)} ${round(first.y)}`
  if (points.length === 2) {
    const second = points[1]!
    return `M ${round(first.x)} ${round(first.y)} L ${round(second.x)} ${round(second.y)}`
  }
  let d = `M ${round(first.x)} ${round(first.y)}`
  for (let i = 0; i < points.length - 1; i += 1) {
    const p0 = points[Math.max(0, i - 1)]!
    const p1 = points[i]!
    const p2 = points[i + 1]!
    const p3 = points[Math.min(points.length - 1, i + 2)]!
    const c1 = { x: p1.x + (p2.x - p0.x) / 6, y: p1.y + (p2.y - p0.y) / 6 }
    const c2 = { x: p2.x - (p3.x - p1.x) / 6, y: p2.y - (p3.y - p1.y) / 6 }
    d += ` C ${round(c1.x)} ${round(c1.y)}, ${round(c2.x)} ${round(c2.y)}, ${round(p2.x)} ${round(p2.y)}`
  }
  return d
}

export function buildRoute(days: ItineraryDay[]): RoutePath[] {
  return days.map((day, dayIndex) => {
    const accent = dayAccent(dayIndex)
    const baseNumber = spotNumberBefore(days, dayIndex)
    const markers: RouteMarker[] = []
    let spotCounter = 0
    ;(day.items ?? []).forEach((item, itemIndex) => {
      if ((item.kind ?? 'spot') !== 'spot' || item.segment === 'continue') return
      const spotIndex = spotCounter
      spotCounter += 1
      markers.push({
        key: `${dayIndex}-${itemIndex}`,
        dayIndex,
        itemIndex,
        spotIndex,
        number: baseNumber + spotCounter,
        name: item.name,
        point: markerPoint(dayIndex, spotIndex),
        color: accent.main,
        accent,
      })
    })
    return {
      dayIndex,
      color: accent.main,
      accent,
      d: smoothPath(markers.map((marker) => marker.point)),
      markers,
    }
  })
}

export function truncateMapLabel(name: string, max = 9): string {
  const text = name.trim()
  if ([...text].length <= max) return text
  return `${[...text].slice(0, max - 1).join('')}…`
}

export function markerLabelOnLeft(marker: Pick<RouteMarker, 'point'>): boolean {
  return marker.point.x > 440
}
