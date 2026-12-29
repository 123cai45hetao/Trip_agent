import type { ItineraryDay, ItineraryItem, TripResult } from '@/types/api'

export interface DayAccent {
  main: string
  deep: string
  soft: string
}

/** DAY1 海盐蓝、DAY2 晴空蓝，多天用鸢尾紫/青绿扩展，一天一色。 */
export const DAY_ACCENTS: DayAccent[] = [
  { main: '#4A6ED2', deep: '#3A59AE', soft: '#EDF0FA' },
  { main: '#52A5E8', deep: '#3C8ACD', soft: '#E8F3FD' },
  { main: '#8A7EE3', deep: '#6F63CE', soft: '#F1EFFC' },
  { main: '#20A486', deep: '#15866E', soft: '#E2F5EF' },
]

export function dayAccent(dayIndex: number): DayAccent {
  return DAY_ACCENTS[((dayIndex % DAY_ACCENTS.length) + DAY_ACCENTS.length) % DAY_ACCENTS.length]!
}

export function isSpotHead(item?: ItineraryItem | null): boolean {
  return (item?.kind ?? 'spot') === 'spot' && item?.segment !== 'continue'
}

export function getSpots(day?: ItineraryDay | null): ItineraryItem[] {
  return (day?.items ?? []).filter((item) => isSpotHead(item))
}

/** 仅用于给地图圆点和时间轴编号，是行程内的展示序号，不是业务统计。 */
export function spotNumberBefore(days: ItineraryDay[], dayIndex: number): number {
  let total = 0
  for (let i = 0; i < dayIndex && i < days.length; i += 1) total += getSpots(days[i]).length
  return total
}

export function spotNumberAt(days: ItineraryDay[], dayIndex: number, itemIndex: number): number | null {
  const items = days[dayIndex]?.items ?? []
  if (!isSpotHead(items[itemIndex]) || itemIndex < 0) return null
  let number = spotNumberBefore(days, dayIndex)
  for (let i = 0; i <= itemIndex; i += 1) {
    if (isSpotHead(items[i])) number += 1
  }
  return number
}

export function dayTabMeta(day?: ItineraryDay | null): string {
  if (!day) return ''
  const parts: string[] = []
  const spots = getSpots(day).length
  if (spots) parts.push(`${spots} 站`)
  if (day.total_km != null && Number.isFinite(day.total_km)) parts.push(`${Number(day.total_km.toFixed(1))} km`)
  return parts.join(' · ')
}

export function resultDays(result?: TripResult | null): ItineraryDay[] {
  return result?.itinerary?.days ?? []
}

export function resultSpotCount(result?: TripResult | null): number | null {
  if (!result) return null
  return result.itinerary?.totals?.spot_count ?? null
}
