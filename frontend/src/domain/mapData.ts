import type { ItineraryMap, MapLeg, MapPlace, MapTravelMode } from '@/types/api'

const TRAVEL_MODES: readonly MapTravelMode[] = ['transit', 'walk', 'drive', 'bicycling']
const LEG_KINDS: readonly MapLeg['kind'][] = ['start', 'between', 'return']

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function isIndex(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

function isText(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

function isCoordinate(lat: unknown, lng: unknown): boolean {
  return isFiniteNumber(lat) && isFiniteNumber(lng) && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180
}

function normalizePlace(raw: unknown): MapPlace | null {
  if (!isRecord(raw)) return null
  const { id, name, lat, lng, day_index: dayIndex, kind } = raw
  if (!isText(id) || !isText(name) || !isIndex(dayIndex)) return null
  if (typeof lat !== 'number' || typeof lng !== 'number' || !isCoordinate(lat, lng)) return null
  if (kind !== 'spot' && kind !== 'lodging') return null

  const itemIndex = kind === 'spot' ? raw.item_index : raw.item_index ?? null
  if (kind === 'spot' && !isIndex(itemIndex)) return null
  if (itemIndex != null && !isIndex(itemIndex)) return null

  return {
    id,
    kind,
    name,
    lat,
    lng,
    day_index: dayIndex,
    item_index: itemIndex,
  }
}

function normalizePolyline(raw: unknown): [number, number][] | null {
  if (!Array.isArray(raw) || raw.length < 2) return null
  const points: [number, number][] = []
  for (const point of raw) {
    if (!Array.isArray(point) || point.length < 2) return null
    const [lat, lng] = point
    if (!isCoordinate(lat, lng)) return null
    points.push([lat, lng])
  }
  return points
}

function normalizeLeg(raw: unknown, places: ReadonlyMap<string, MapPlace>): MapLeg | null {
  if (!isRecord(raw) || !isText(raw.id) || !isText(raw.from_place_id) || !isText(raw.to_place_id)) return null
  if (!isIndex(raw.day_index) || !LEG_KINDS.includes(raw.kind as MapLeg['kind'])) return null
  if (raw.source !== 'tencent' || !TRAVEL_MODES.includes(raw.mode as MapTravelMode)) return null
  if (!isFiniteNumber(raw.duration_min) || raw.duration_min <= 0 || !isFiniteNumber(raw.distance_km) || raw.distance_km < 0) return null

  const from = places.get(raw.from_place_id)
  const to = places.get(raw.to_place_id)
  if (!from || !to || from.day_index !== raw.day_index || to.day_index !== raw.day_index) return null

  const rawItemIndex = raw.to_item_index
  if (rawItemIndex != null && !isIndex(rawItemIndex)) return null
  if (to.kind === 'spot' && rawItemIndex != null && rawItemIndex !== to.item_index) return null

  const polyline = normalizePolyline(raw.polyline)
  if (!polyline) return null

  return {
    id: raw.id,
    day_index: raw.day_index,
    kind: raw.kind as MapLeg['kind'],
    from_place_id: raw.from_place_id,
    to_place_id: raw.to_place_id,
    to_item_index: rawItemIndex ?? null,
    mode: raw.mode as MapTravelMode,
    duration_min: raw.duration_min,
    distance_km: raw.distance_km,
    source: 'tencent',
    polyline,
  }
}

/**
 * 只接受后端确认“所有地点与路线均为腾讯实测”的地图。
 * 任何一项不可信就整份丢弃，避免把半张真实底图和估算折线混在一起展示。
 */
export function resolveUsableMap(raw: unknown): ItineraryMap | null {
  if (!isRecord(raw)) return null
  if (raw.provider !== 'tencent' || raw.coordinate_system !== 'gcj-02' || raw.status !== 'ready') return null
  if (!Array.isArray(raw.places) || !Array.isArray(raw.legs) || raw.places.length === 0) return null

  const places: MapPlace[] = []
  const byId = new Map<string, MapPlace>()
  for (const candidate of raw.places) {
    const place = normalizePlace(candidate)
    if (!place || byId.has(place.id)) return null
    byId.set(place.id, place)
    places.push(place)
  }
  if (!places.some((place) => place.kind === 'spot')) return null

  const legs: MapLeg[] = []
  const legIds = new Set<string>()
  for (const candidate of raw.legs) {
    const leg = normalizeLeg(candidate, byId)
    if (!leg || legIds.has(leg.id)) return null
    legIds.add(leg.id)
    legs.push(leg)
  }

  return {
    provider: 'tencent',
    coordinate_system: 'gcj-02',
    status: 'ready',
    places,
    legs,
  }
}

export function placesForDay(map: ItineraryMap, dayIndex: number): MapPlace[] {
  return map.places.filter((place) => place.day_index === dayIndex)
}

export function legsForDay(map: ItineraryMap, dayIndex: number): MapLeg[] {
  return map.legs.filter((leg) => leg.day_index === dayIndex)
}
