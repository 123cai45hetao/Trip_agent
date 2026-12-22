import type {
  Anchor,
  ItineraryDay,
  ItineraryItem,
  ItineraryMap,
  ReturnLeg,
  ShareItineraryDay,
  ShareResult,
  ShareSnapshot,
  TripConstraints,
  TripResult,
  Weather,
} from '@/types/api'
import { buildTripTitle } from '@/domain/format'
import { resolveUsableMap } from '@/domain/mapData'

/**
 * 分享页只吃这一份公开白名单快照。
 * 只保留行程才能看懂的内容：日期与同行人、每天的安排、天气。
 * 回复、提醒、来源、预算、住宿（含酒店名/地址）、检索词和知识库都不进入快照。
 */

function publicAnchor(anchor?: Anchor | null): Anchor | null {
  // 保留“这里有住宿锚点”的事实（用于“从住宿出发/回住宿”），但不保留任何酒店信息。
  return anchor ? { poi_id: null, name: '', address: '' } : null
}

function publicLeg(leg?: ReturnLeg | null): ReturnLeg | null {
  if (!leg) return null
  return {
    mode: leg.mode ?? null,
    travel_min: leg.travel_min ?? null,
    travel_km: leg.travel_km ?? null,
    arrive: leg.arrive ?? null,
  }
}

function publicItem(item: ItineraryItem): ItineraryItem {
  return {
    kind: item.kind,
    segment: item.segment ?? null,
    name: item.name,
    arrive: item.arrive ?? null,
    leave: item.leave ?? null,
    stay_min: item.stay_min ?? null,
    travel_mode: item.travel_mode ?? null,
    travel_min: item.travel_min ?? null,
    travel_km: item.travel_km ?? null,
    reason: item.reason ?? null,
    evidence_ids: Array.isArray(item.evidence_ids) ? [...item.evidence_ids] : [],
  }
}

function publicDay(day: ItineraryDay): ShareItineraryDay {
  return {
    day: day.day,
    date: day.date ?? null,
    start_time: day.start_time ?? null,
    end_time: day.end_time ?? null,
    total_travel_min: day.total_travel_min ?? null,
    total_km: day.total_km ?? null,
    items: (day.items ?? []).map(publicItem),
    start_anchor: publicAnchor(day.start_anchor),
    end_anchor: publicAnchor(day.end_anchor),
    return_leg: publicLeg(day.return_leg),
    unplaced: Array.isArray(day.unplaced) ? [...day.unplaced] : [],
  }
}

function publicWeather(weather?: Weather | null): Weather {
  return {
    text: weather?.text ?? null,
    temp_min: weather?.temp_min ?? null,
    temp_max: weather?.temp_max ?? null,
    rain_prob: weather?.rain_prob ?? null,
    sunrise: weather?.sunrise ?? null,
    sunset: weather?.sunset ?? null,
  }
}

function publicConstraints(constraints: TripConstraints): ShareResult['constraints'] {
  return {
    city: constraints.city ?? null,
    days: constraints.days ?? null,
    start_date: constraints.start_date ?? null,
    party: constraints.party ?? null,
  }
}

/**
 * 分享的是后端校验过的腾讯地图坐标与折线，不在浏览器里重新算路。
 * 即使后端已把住宿统一命名，这里仍再脱敏一次，避免将来 provider 改名把酒店带出去。
 */
function publicMap(map?: ItineraryMap | null): ItineraryMap | null {
  const usable = resolveUsableMap(map)
  if (!usable) return null
  return {
    ...usable,
    places: usable.places.map((place) =>
      place.kind === 'lodging' ? { ...place, name: '住宿' } : place,
    ),
  }
}

export function buildPublicResult(result: TripResult): ShareResult {
  const constraints = result.constraints ?? result.itinerary?.constraints ?? {}
  const weather: Record<string, Weather> = {}
  for (const [date, item] of Object.entries(result.weather ?? {})) weather[date] = publicWeather(item)
  const map = publicMap(result.itinerary?.map)
  return {
    constraints: publicConstraints(constraints),
    itinerary: {
      totals: result.itinerary?.totals ? { ...result.itinerary.totals } : undefined,
      days: (result.itinerary?.days ?? []).map(publicDay),
      ...(map ? { map } : {}),
    },
    weather,
  }
}

export function buildShareSnapshot(threadId: string, result: TripResult, savedAt = Date.now()): ShareSnapshot {
  return {
    version: 1,
    threadId,
    savedAt,
    title: buildTripTitle(result).title,
    data: buildPublicResult(result),
  }
}
