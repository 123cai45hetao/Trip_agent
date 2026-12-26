<script setup lang="ts">
import { onBeforeUnmount, onMounted, watch } from 'vue'
import type { ItineraryDay, ItineraryMap, MapPlace, MapTravelMode, ShareItineraryDay } from '@/types/api'
import { dayAccent, spotNumberAt } from '@/domain/itinerary'
import { legsForDay, placesForDay } from '@/domain/mapData'
import { loadPublicConfig } from '@/services/config'
import {
  loadTencentMapSdk,
  TencentMapSdkError,
  type TencentMapInstance,
  type TencentMapNamespace,
  type TencentOverlay,
  type TencentPathGeometry,
  type TencentPointGeometry,
} from '@/services/tencentMap'

export interface MapMarkerSelection {
  dayIndex: number
  itemIndex: number
  key: string
}

const props = withDefaults(
  defineProps<{
    map: ItineraryMap
    days: readonly (ItineraryDay | ShareItineraryDay)[]
    activeDay: number
    selectedKey?: string | null
    city?: string | null
  }>(),
  { selectedKey: null, city: null },
)

const emit = defineEmits<{
  'select-day': [dayIndex: number]
  'select-stop': [selection: MapMarkerSelection]
  ready: []
  unavailable: [reason: string]
}>()

const containerRef = defineModel<HTMLElement | null>('container', { default: null })

let sdk: TencentMapNamespace | null = null
let mapInstance: TencentMapInstance | null = null
let markerOverlay: TencentOverlay<TencentPointGeometry> | null = null
let polylineOverlay: TencentOverlay<TencentPathGeometry> | null = null
let resizeObserver: ResizeObserver | null = null
let disposed = false
let renderVersion = 0

function spotNumber(place: MapPlace): string {
  if (place.kind !== 'spot' || place.item_index == null) return '住'
  const days = [...props.days] as ItineraryDay[]
  return String(spotNumberAt(days, place.day_index, place.item_index) ?? '·')
}

function markerSvg(label: string, color: string, opacity: number): string {
  const text = label.length > 1 ? label.slice(0, 1) : label
  const svg = [
    '<svg xmlns="http://www.w3.org/2000/svg" width="56" height="56" viewBox="0 0 56 56">',
    `<circle cx="28" cy="28" r="23" fill="${color}" fill-opacity="${opacity}" stroke="#fff" stroke-width="4"/>`,
    `<text x="28" y="35" text-anchor="middle" font-family="Arial, sans-serif" font-size="${text === '住' ? 20 : 21}" font-weight="700" fill="#fff">${text}</text>`,
    '</svg>',
  ].join('')
  return `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`
}

function markerStyle(color: string, label: string, opacity: number, size: number): unknown {
  if (!sdk) return undefined
  return new sdk.MarkerStyle({
    width: size,
    height: size,
    anchor: { x: size / 2, y: size / 2 },
    src: markerSvg(label, color, opacity),
  })
}

function markerKey(place: MapPlace): string | null {
  if (place.kind !== 'spot' || place.item_index == null) return null
  return `d${place.day_index}-i${place.item_index}`
}

function viewForDay(dayIndex: number): { lat: number; lng: number; zoom: number } {
  const dayPlaces = placesForDay(props.map, dayIndex)
  const source = dayPlaces.length ? dayPlaces : props.map.places
  const lats = source.map((place) => place.lat)
  const lngs = source.map((place) => place.lng)
  const minLat = Math.min(...lats)
  const maxLat = Math.max(...lats)
  const minLng = Math.min(...lngs)
  const maxLng = Math.max(...lngs)
  const span = Math.max(maxLat - minLat, maxLng - minLng)
  const zoom = span > 0.35 ? 10 : span > 0.18 ? 11 : span > 0.09 ? 12 : span > 0.04 ? 13 : 14
  return { lat: (minLat + maxLat) / 2, lng: (minLng + maxLng) / 2, zoom }
}

function viewportPointsForDay(dayIndex: number): Array<{ lat: number; lng: number }> {
  const dayPlaces = placesForDay(props.map, dayIndex)
  const places = dayPlaces.length ? dayPlaces : props.map.places
  const points = places.map((place) => ({ lat: place.lat, lng: place.lng }))
  for (const leg of legsForDay(props.map, dayIndex)) {
    for (const [lat, lng] of leg.polyline) points.push({ lat, lng })
  }
  return points
}

function applyViewport(): void {
  if (!sdk || !mapInstance) return
  const points = viewportPointsForDay(props.activeDay)
  if (points.length && typeof sdk.LatLngBounds === 'function' && typeof mapInstance.fitBounds === 'function') {
    const bounds = new sdk.LatLngBounds()
    for (const point of points) bounds.extend(new sdk.LatLng(point.lat, point.lng))
    // Keep markers clear of the title card, day legend and attribution overlay.
    const width = containerRef.value?.clientWidth ?? 0
    mapInstance.fitBounds(bounds, width > 0 && width < 600 ? 72 : 96)
    return
  }
  const view = viewForDay(props.activeDay)
  mapInstance.setCenter(new sdk.LatLng(view.lat, view.lng))
  mapInstance.setZoom(view.zoom)
}

function renderOverlays(): void {
  if (!sdk || !mapInstance) return
  const version = ++renderVersion
  const styles: Record<string, unknown> = {}
  const geometries: TencentPointGeometry[] = []

  for (const place of props.map.places) {
    const accent = dayAccent(place.day_index)
    const label = spotNumber(place)
    const isActiveDay = place.day_index === props.activeDay
    const isSelected = props.selectedKey !== null && markerKey(place) === props.selectedKey
    const baseId = `${place.id}`
    const variants = [
      { suffix: 'inactive', opacity: 0.6, size: 28 },
      { suffix: 'active', opacity: 1, size: 40 },
      { suffix: 'selected', opacity: 1, size: 48 },
    ]
    for (const variant of variants) {
      styles[`${baseId}-${variant.suffix}`] = markerStyle(accent.main, label, variant.opacity, variant.size)
    }
    const styleId = !isActiveDay ? `${baseId}-inactive` : isSelected ? `${baseId}-selected` : `${baseId}-active`
    geometries.push({
      id: place.id,
      styleId,
      position: new sdk.LatLng(place.lat, place.lng),
      properties: { kind: place.kind, dayIndex: place.day_index, itemIndex: place.item_index ?? null },
    })
  }

  const currentAccent = dayAccent(props.activeDay)
  const legStyles: Record<string, unknown> = {}
  const legGeometries: TencentPathGeometry[] = []
  const legStyleId = `leg-${props.activeDay}`
  type PolylineStyleOptions = ConstructorParameters<TencentMapNamespace['PolylineStyle']>[0]
  const legStyleOptions: Record<MapTravelMode, PolylineStyleOptions> = {
    transit: { color: currentAccent.main, width: 6, borderWidth: 2, borderColor: '#ffffff', lineCap: 'round', lineJoin: 'round' },
    walk: { color: currentAccent.main, width: 5, borderWidth: 2, borderColor: '#ffffff', lineCap: 'round', lineJoin: 'round', dashArray: [7, 7] },
    drive: { color: currentAccent.main, width: 6, borderWidth: 2, borderColor: '#ffffff', lineCap: 'round', lineJoin: 'round' },
    bicycling: { color: currentAccent.main, width: 4, borderWidth: 2, borderColor: '#ffffff', lineCap: 'round', lineJoin: 'round', dashArray: [4, 6] },
  }
  for (const mode of Object.keys(legStyleOptions) as MapTravelMode[]) {
    legStyles[`${legStyleId}-${mode}`] = new sdk.PolylineStyle(legStyleOptions[mode])
  }
  for (const leg of legsForDay(props.map, props.activeDay)) {
    legGeometries.push({
      id: leg.id,
      styleId: `${legStyleId}-${leg.mode}`,
      paths: leg.polyline.map(([lat, lng]) => new sdk!.LatLng(lat, lng)),
      properties: { mode: leg.mode, dayIndex: leg.day_index },
    })
  }

  if (version !== renderVersion) return
  // 样式表在图层创建时固化；切换日期要换线色/圆点尺寸，因此只重建两个轻量覆盖层，不重建底图。
  markerOverlay?.setMap?.(null)
  polylineOverlay?.setMap?.(null)
  markerOverlay = new sdk.MultiMarker({
    id: `tripick-markers-${props.map.places[0]?.id ?? 'map'}`,
    map: mapInstance,
    styles,
    geometries,
  })
  markerOverlay.on?.('click', handleOverlayClick)
  polylineOverlay = new sdk.MultiPolyline({
    id: `tripick-legs-${props.map.places[0]?.id ?? 'map'}`,
    map: mapInstance,
    styles: legStyles,
    geometries: legGeometries,
  })
}

function handleOverlayClick(event: { geometry?: { id?: string } | null }): void {
  const id = event.geometry?.id
  if (!id) return
  const place = props.map.places.find((candidate) => candidate.id === id)
  if (!place) return
  emit('select-day', place.day_index)
  if (place.kind === 'spot' && place.item_index != null) {
    emit('select-stop', { dayIndex: place.day_index, itemIndex: place.item_index, key: markerKey(place)! })
  }
}

async function initialize(): Promise<void> {
  const container = containerRef.value
  if (!container) {
    emit('unavailable', 'missing-container')
    return
  }
  try {
    // 等运行期配置就绪（失败也无妨：会用构建期变量或降级路线示意）
    await loadPublicConfig()
    sdk = await loadTencentMapSdk()
    if (disposed || !containerRef.value) return
    if (typeof sdk.Map !== 'function' || typeof sdk.MultiMarker !== 'function' || typeof sdk.MultiPolyline !== 'function') {
      emit('unavailable', 'unavailable')
      return
    }
    const view = viewForDay(props.activeDay)
    mapInstance = new sdk.Map(container, {
      center: new sdk.LatLng(view.lat, view.lng),
      zoom: view.zoom,
      viewMode: '2D',
      pitch: 0,
      rotation: 0,
    })
    applyViewport()
    renderOverlays()
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(() => mapInstance?.resize?.())
      resizeObserver.observe(container)
    }
    emit('ready')
  } catch (error) {
    if (disposed) return
    const reason = error instanceof TencentMapSdkError ? error.reason : 'initialization'
    emit('unavailable', reason)
  }
}

watch(
  () => props.activeDay,
  () => {
    if (!mapInstance || !sdk) return
    applyViewport()
    renderOverlays()
  },
)

watch(
  () => props.selectedKey,
  () => {
    if (mapInstance && sdk) renderOverlays()
  },
)

onMounted(() => {
  void initialize()
})

onBeforeUnmount(() => {
  disposed = true
  renderVersion += 1
  resizeObserver?.disconnect()
  resizeObserver = null
  markerOverlay?.setMap?.(null)
  polylineOverlay?.setMap?.(null)
  markerOverlay = null
  polylineOverlay = null
  mapInstance?.destroy()
  mapInstance = null
  sdk = null
})
</script>

<template>
  <div class="tencent-map" role="img" :aria-label="`${city || '目的地'}真实路线地图`">
    <div ref="containerRef" class="tencent-map__canvas" aria-hidden="true" />
  </div>
</template>

<style scoped>
.tencent-map {
  position: absolute;
  inset: 0;
  overflow: hidden;
  background: #e8f0f4;
}

.tencent-map__canvas {
  width: 100%;
  height: 100%;
  min-height: 360px;
}
</style>
