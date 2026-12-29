<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ItineraryDay, ItineraryMap, ShareItineraryDay } from '@/types/api'
import { resolveUsableMap } from '@/domain/mapData'
import { dayAccent, getSpots } from '@/domain/itinerary'
import RouteMap from '@/components/RouteMap.vue'
import TencentMapCanvas, { type MapMarkerSelection } from '@/components/TencentMapCanvas.vue'

export type MapViewMode = 'fallback' | 'loading' | 'real'

const props = withDefaults(
  defineProps<{
    map?: ItineraryMap | null
    days: (ItineraryDay | ShareItineraryDay)[]
    activeDay: number
    selectedKey?: string | null
    city?: string | null
    mapId?: string
    showFootnote?: boolean
  }>(),
  { map: null, selectedKey: null, city: null, mapId: 'trip-map', showFootnote: true },
)

const emit = defineEmits<{
  'select-day': [dayIndex: number]
  'select-stop': [selection: MapMarkerSelection]
  'mode-change': [mode: MapViewMode]
}>()

const mode = ref<MapViewMode>('fallback')
const usableMap = computed(() => resolveUsableMap(props.map))
const mapIdentity = new WeakMap<object, number>()
let nextMapId = 0

const canvasKey = computed(() => {
  const map = usableMap.value
  if (!map) return 'none'
  let id = mapIdentity.get(map)
  if (id == null) {
    id = ++nextMapId
    mapIdentity.set(map, id)
  }
  return `${props.mapId}-${id}`
})

function setMode(next: MapViewMode): void {
  if (mode.value === next) return
  mode.value = next
  emit('mode-change', next)
}

watch(
  usableMap,
  (map) => {
    setMode(map ? 'loading' : 'fallback')
  },
  { immediate: true },
)

function handleReady(): void {
  setMode('real')
}

function handleUnavailable(): void {
  setMode('fallback')
}

function forwardSelectDay(dayIndex: number): void {
  emit('select-day', dayIndex)
}

function forwardSelectStop(selection: MapMarkerSelection): void {
  emit('select-stop', selection)
}
</script>

<template>
  <div
    class="itinerary-map"
    :class="{ 'itinerary-map--no-footnote': !showFootnote }"
    :data-map-mode="mode"
  >
    <RouteMap
      v-if="mode !== 'real'"
      :days="days"
      :active-day="activeDay"
      :selected-key="selectedKey"
      :city="city"
      :map-id="mapId"
      @select-day="forwardSelectDay"
      @select-stop="forwardSelectStop"
    />
    <TencentMapCanvas
      v-if="usableMap && mode !== 'fallback'"
      :key="canvasKey"
      :map="usableMap"
      :days="days"
      :active-day="activeDay"
      :selected-key="selectedKey"
      :city="city"
      @select-day="forwardSelectDay"
      @select-stop="forwardSelectStop"
      @ready="handleReady"
      @unavailable="handleUnavailable"
    />
    <div v-if="mode === 'real'" class="itinerary-map__chrome">
      <div class="itinerary-map__place">
        <span class="itinerary-map__pin" aria-hidden="true">
          <svg viewBox="0 0 16 16" width="13" height="13" fill="none">
            <path d="M8 14s4.5-3.7 4.5-7.5a4.5 4.5 0 1 0-9 0C3.5 10.3 8 14 8 14Z" stroke="currentColor" stroke-width="1.4" />
            <circle cx="8" cy="6.5" r="1.5" fill="currentColor" />
          </svg>
        </span>
        <div>
          <strong>{{ city || '目的地' }} · 真实路线</strong>
          <span>腾讯地图 · 按当天排程连线</span>
        </div>
      </div>

      <div class="itinerary-map__legend" role="group" aria-label="按天切换地图路线">
        <button
          v-for="(day, dayIndex) in days"
          :key="day.date || dayIndex"
          type="button"
          class="itinerary-map__day"
          :class="{ 'is-active': dayIndex === activeDay }"
          :style="{ '--day-color': dayAccent(dayIndex).main }"
          :aria-pressed="dayIndex === activeDay"
          @click="forwardSelectDay(dayIndex)"
        >
          <span class="itinerary-map__day-dot" aria-hidden="true" />
          DAY {{ dayIndex + 1 }}
          <small>{{ getSpots(day).length }} 个地点</small>
        </button>
      </div>

      <p v-if="showFootnote" class="itinerary-map__footnote">
        地点和线条来自腾讯地图，按本次日程顺序绘制；实际出行以导航与现场为准。
      </p>
    </div>
    <p v-if="mode === 'loading'" class="itinerary-map__loading" role="status">
      <span class="itinerary-map__loading-dot" aria-hidden="true" />
      正在加载真实地图…
    </p>
  </div>
</template>

<style scoped>
.itinerary-map {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 360px;
  overflow: hidden;
  background: #EDF2F4;
}

.itinerary-map > :deep(.route-map),
.itinerary-map > :deep(.tencent-map) {
  position: absolute;
  inset: 0;
}

.itinerary-map__chrome {
  position: absolute;
  z-index: 5;
  inset: 0;
  pointer-events: none;
}

.itinerary-map__place {
  position: absolute;
  top: 16px;
  left: 16px;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: calc(100% - 32px);
  padding: 9px 13px 9px 10px;
  border: 1px solid rgba(255, 255, 255, 0.86);
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.92);
  box-shadow: 0 8px 22px rgba(31, 41, 51, 0.1);
  backdrop-filter: blur(8px);
}

.itinerary-map__pin {
  display: grid;
  flex: none;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: 8px;
  background: #EEF1F9;
  color: var(--teal);
}

.itinerary-map__place strong,
.itinerary-map__place span {
  display: block;
}

.itinerary-map__place strong {
  overflow: hidden;
  color: var(--ink);
  font-size: 13px;
  font-weight: 750;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.itinerary-map__place span {
  color: var(--muted-2);
  font-size: 10px;
  font-weight: 500;
  line-height: 1.5;
}

.itinerary-map__legend {
  position: absolute;
  bottom: 38px;
  left: 50%;
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 5px;
  width: max-content;
  max-width: calc(100% - 24px);
  padding: 4px;
  border: 1px solid rgba(226, 232, 240, 0.8);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.93);
  box-shadow: 0 7px 20px rgba(31, 41, 51, 0.09);
  transform: translateX(-50%);
  pointer-events: auto;
}

.itinerary-map__day {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 9px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-family: var(--font-mono);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.04em;
  line-height: 1.3;
  cursor: pointer;
  transition: color 0.16s ease, background-color 0.16s ease;
}

.itinerary-map__day small {
  color: inherit;
  font-family: var(--font-sans);
  font-size: 10px;
  font-weight: 500;
  letter-spacing: 0;
  opacity: 0.72;
}

.itinerary-map__day-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--day-color);
  opacity: 0.45;
}

.itinerary-map__day.is-active {
  background: #F1F3FA;
  color: #293D88;
}

.itinerary-map__day.is-active .itinerary-map__day-dot {
  opacity: 1;
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--day-color) 18%, transparent);
}

.itinerary-map__day:focus-visible {
  outline: 2px solid var(--teal);
  outline-offset: 1px;
}

.itinerary-map__footnote {
  position: absolute;
  bottom: 10px;
  left: 50%;
  width: calc(100% - 28px);
  margin: 0;
  color: #68737F;
  font-size: 10px;
  line-height: 1.5;
  text-align: center;
  text-shadow: 0 1px 0 rgba(255, 255, 255, 0.9);
  transform: translateX(-50%);
}

/* 真实底图的左下角归因归腾讯所有，图例和说明要让出底部安全区。 */
.itinerary-map[data-map-mode='real'] .itinerary-map__legend {
  bottom: 84px;
}

.itinerary-map[data-map-mode='real'] .itinerary-map__footnote {
  bottom: 38px;
  right: 16px;
  left: auto;
  transform: none;
  width: max-content;
  /* 左下角留给腾讯的比例尺，窄屏时脚注靠右换行，不和版权信息抢位置。 */
  max-width: min(370px, calc(100% - 110px));
  padding: 3px 10px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.88);
  text-shadow: none;
  backdrop-filter: blur(6px);
}

.itinerary-map[data-map-mode='real'].itinerary-map--no-footnote .itinerary-map__legend {
  bottom: 40px;
}

.itinerary-map__loading {
  position: absolute;
  z-index: 6;
  top: 84px;
  left: 50%;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  width: max-content;
  max-width: calc(100% - 36px);
  margin: 0;
  padding: 8px 13px;
  border: 1px solid rgba(226, 232, 240, 0.9);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.92);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.08);
  transform: translateX(-50%);
  pointer-events: none;
}

.itinerary-map__loading-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--teal);
  animation: map-loading-pulse 1.1s ease-in-out infinite;
}

@keyframes map-loading-pulse {
  0%,
  100% {
    opacity: 0.35;
    transform: scale(0.8);
  }
  50% {
    opacity: 1;
    transform: scale(1);
  }
}

@media (max-width: 720px) {
  /* 手机地图只留底图 + 路线，浮层文字收掉，避免压住地图 */
  .itinerary-map__place,
  .itinerary-map__legend,
  .itinerary-map__footnote {
    display: none;
  }

  .itinerary-map {
    min-height: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .itinerary-map__loading-dot {
    animation: none;
  }
}
</style>
