<script setup lang="ts">
import { computed } from 'vue'

import { dayAccent, getSpots } from '@/domain/itinerary'
import {
  ROUTE_VIEWBOX,
  buildRoute,
  markerLabelOnLeft,
  truncateMapLabel,
  type RouteMarker,
} from '@/domain/routeLayout'
import type { ItineraryDay, ShareItineraryDay } from '@/types/api'

const props = withDefaults(
  defineProps<{
    days: (ItineraryDay | ShareItineraryDay)[]
    activeDay: number
    selectedKey?: string | null
    city?: string | null
    mapId?: string
  }>(),
  {
    selectedKey: null,
    city: null,
    mapId: 'route',
  },
)

const emit = defineEmits<{
  'select-day': [dayIndex: number]
  'select-stop': [payload: { dayIndex: number; itemIndex: number; key: string }]
}>()

const routes = computed(() => buildRoute(props.days as ItineraryDay[]))
const currentDay = computed(() => props.days[props.activeDay])
const currentAccent = computed(() => dayAccent(props.activeDay))
const currentSpotCount = computed(() => getSpots(currentDay.value as ItineraryDay | null | undefined).length)

function labelInfo(marker: RouteMarker): { x: number; y: number; text: string; anchor: 'start' | 'end' } {
  const anchor = markerLabelOnLeft(marker) ? 'end' : 'start'
  return {
    x: marker.point.x + (anchor === 'end' ? -19 : 19),
    y: marker.point.y - 20,
    text: truncateMapLabel(marker.name),
    anchor,
  }
}

function pickMarker(marker: RouteMarker): void {
  emit('select-stop', { dayIndex: marker.dayIndex, itemIndex: marker.itemIndex, key: marker.key })
}

</script>

<template>
  <div class="route-map">
    <svg
      class="route-map__canvas"
      :viewBox="`0 0 ${ROUTE_VIEWBOX.width} ${ROUTE_VIEWBOX.height}`"
      preserveAspectRatio="xMidYMid meet"
      role="img"
      :aria-labelledby="`${mapId}-title ${mapId}-desc`"
    >
      <title :id="`${mapId}-title`">{{ props.city || '行程' }}路线示意图</title>
      <desc :id="`${mapId}-desc`">
        编号圆点按日程先后顺序排列，连线只表示游览顺序，不代表真实地理位置、距离或用时。可使用 Tab 键切换地点。
      </desc>

      <defs>
        <filter id="pin-shadow" x="-60%" y="-60%" width="220%" height="220%">
          <feDropShadow dx="0" dy="4" stdDeviation="4" flood-color="#1f2933" flood-opacity="0.22" />
        </filter>
        <pattern id="map-grid" width="38" height="38" patternUnits="userSpaceOnUse" patternTransform="rotate(-18)">
          <path d="M 38 0 L 0 0 0 38" fill="none" stroke="#ffffff" stroke-opacity="0.36" stroke-width="1" />
        </pattern>
      </defs>

      <!-- 抽象城市底图：只承担插画与衬托作用，不对应真实地理信息。 -->
      <rect width="600" height="760" fill="#edf2f4" />
      <rect width="600" height="760" fill="url(#map-grid)" />
      <path
        d="M0 0H136C166 50 122 98 78 126C42 151 27 199 0 225Z"
        fill="#dbeaf2"
      />
      <path
        d="M600 380C555 414 558 468 510 500C483 518 464 560 460 602C456 660 498 706 600 740Z"
        fill="#d6e8f2"
      />
      <path
        d="M600 380C555 414 558 468 510 500"
        fill="none"
        stroke="#f8fbfd"
        stroke-width="11"
        stroke-linecap="round"
      />
      <ellipse cx="253" cy="343" rx="96" ry="58" transform="rotate(-22 253 343)" fill="#dfeadf" />
      <ellipse cx="165" cy="118" rx="54" ry="34" transform="rotate(14 165 118)" fill="#dfeadf" />
      <g fill="#e2e8eb">
        <rect x="62" y="272" width="74" height="42" rx="9" transform="rotate(-12 62 272)" />
        <rect x="174" y="92" width="96" height="38" rx="8" transform="rotate(9 174 92)" />
        <rect x="348" y="72" width="88" height="58" rx="9" transform="rotate(-7 348 72)" />
        <rect x="392" y="488" width="82" height="46" rx="9" transform="rotate(12 392 488)" />
        <rect x="197" y="544" width="80" height="46" rx="9" transform="rotate(-10 197 544)" />
        <rect x="52" y="564" width="70" height="52" rx="9" transform="rotate(8 52 564)" />
        <rect x="244" y="704" width="102" height="32" rx="8" transform="rotate(5 244 704)" />
        <rect x="442" y="560" width="58" height="42" rx="8" transform="rotate(-14 442 560)" />
        <rect x="50" y="380" width="62" height="30" rx="7" transform="rotate(14 50 380)" />
        <rect x="442" y="110" width="72" height="36" rx="8" transform="rotate(11 442 110)" />
      </g>
      <g fill="#f6f8f9" stroke="#d7e0e5" stroke-width="1">
        <rect x="80" y="332" width="42" height="22" rx="6" transform="rotate(-9 80 332)" />
        <rect x="180" y="414" width="48" height="22" rx="6" transform="rotate(12 180 414)" />
        <rect x="302" y="486" width="44" height="24" rx="6" transform="rotate(-8 302 486)" />
        <rect x="506" y="96" width="34" height="26" rx="6" transform="rotate(8 506 96)" />
        <rect x="132" y="188" width="40" height="20" rx="6" transform="rotate(15 132 188)" />
      </g>
      <g fill="none" stroke="#ffffff" stroke-linecap="round">
        <path d="M-20 432C134 406 212 330 356 354S536 324 630 252" stroke-width="13" />
        <path d="M52 -20C92 134 58 232 128 334S326 440 372 594 458 732 520 790" stroke-width="11" />
        <path d="M-20 702C136 658 260 704 384 634S544 564 626 522" stroke-width="10" />
      </g>
      <g fill="none" stroke="#d5dee4" stroke-width="1.4" stroke-dasharray="3 9" stroke-linecap="round">
        <path d="M-20 432C134 406 212 330 356 354S536 324 630 252" />
        <path d="M52 -20C92 134 58 232 128 334S326 440 372 594 458 732 520 790" />
      </g>

      <g class="route-map__routes">
        <template v-for="route in routes" :key="`line-${route.dayIndex}`">
          <path
            v-if="route.d"
            :d="route.d"
            fill="none"
            stroke="#ffffff"
            :stroke-width="route.dayIndex === props.activeDay ? 10 : 6"
            stroke-linecap="round"
            stroke-linejoin="round"
            :opacity="route.dayIndex === props.activeDay ? 0.96 : 0.36"
          />
          <path
            v-if="route.d"
            :d="route.d"
            fill="none"
            :stroke="route.color"
            :stroke-width="route.dayIndex === props.activeDay ? 4.4 : 2.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            :opacity="route.dayIndex === props.activeDay ? 1 : 0.46"
            :stroke-dasharray="route.markers.length === 1 ? '0.1 10' : undefined"
          />
        </template>
      </g>

      <g class="route-map__markers">
        <template v-for="route in routes" :key="`markers-${route.dayIndex}`">
          <g
            v-for="marker in route.markers"
            :key="marker.key"
            class="marker"
            :class="{
              'is-active-day': marker.dayIndex === props.activeDay,
              'is-selected': marker.key === props.selectedKey,
            }"
            role="button"
            tabindex="0"
            :aria-label="`第 ${marker.dayIndex + 1} 天，第 ${marker.number} 个地点：${marker.name}。查看这一站。`"
            :aria-pressed="marker.key === props.selectedKey"
            @click="pickMarker(marker)"
            @keydown.enter.prevent="pickMarker(marker)"
            @keydown.space.prevent="pickMarker(marker)"
          >
            <circle
              class="marker__focus"
              :cx="marker.point.x"
              :cy="marker.point.y"
              r="24"
              fill="none"
              :stroke="marker.color"
              stroke-width="2"
              stroke-dasharray="3 5"
            />
            <line
              v-if="marker.dayIndex === props.activeDay"
              :x1="marker.point.x"
              :x2="marker.point.x"
              :y1="marker.point.y - 21"
              :y2="marker.point.y - 9"
              :stroke="marker.color"
              stroke-width="1.5"
              stroke-dasharray="2 4"
            />
            <circle
              :cx="marker.point.x"
              :cy="marker.point.y"
              :r="marker.dayIndex === props.activeDay ? 18 : 15"
              :fill="marker.color"
              stroke="#ffffff"
              :stroke-width="marker.dayIndex === props.activeDay ? 4 : 3"
              filter="url(#pin-shadow)"
            />
            <text
              class="marker__number mono"
              :x="marker.point.x"
              :y="marker.point.y + 4.4"
              text-anchor="middle"
            >
              {{ marker.number }}
            </text>
            <text
              v-if="marker.dayIndex === props.activeDay"
              class="marker__name"
              :x="labelInfo(marker).x"
              :y="labelInfo(marker).y"
              :text-anchor="labelInfo(marker).anchor"
            >
              {{ labelInfo(marker).text }}
            </text>
          </g>
        </template>
      </g>
    </svg>

    <div class="route-map__title">
      <span class="route-map__place">
        <svg viewBox="0 0 18 18" fill="none" aria-hidden="true">
          <path d="M9 16s5.3-4.5 5.3-8.8A5.3 5.3 0 0 0 3.7 7.2C3.7 11.5 9 16 9 16Z" stroke="currentColor" stroke-width="1.4" />
          <circle cx="9" cy="7.3" r="1.7" stroke="currentColor" stroke-width="1.4" />
        </svg>
        {{ props.city || '你的行程' }}
      </span>
      <span class="route-map__kind">路线示意 · 按游览顺序排列</span>
    </div>

    <div class="route-map__legend">
      <span class="route-map__legend-day mono">DAY {{ props.activeDay + 1 }}</span>
      <span class="route-map__legend-dot" :style="{ backgroundColor: currentAccent.main }" aria-hidden="true" />
      <span class="route-map__legend-text">
        {{ currentSpotCount ? `${currentSpotCount} 个地点已点亮` : '当天没有可标注的地点' }}
      </span>
    </div>

    <p class="route-map__footnote">圆点和连线只表达日程先后，不是真实地图定位。</p>
  </div>
</template>

<style scoped>
.route-map {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 360px;
  overflow: hidden;
  background: #edf2f4;
  color: var(--ink);
  isolation: isolate;
}

.route-map::after {
  position: absolute;
  inset: 0;
  z-index: -1;
  content: '';
  pointer-events: none;
  background:
    radial-gradient(circle at 15% 15%, rgba(255, 255, 255, 0.6), transparent 34%),
    linear-gradient(to bottom, rgba(255, 255, 255, 0.08), rgba(230, 238, 242, 0.18));
}

.route-map__canvas {
  display: block;
  width: 100%;
  height: 100%;
}

.route-map__title {
  position: absolute;
  z-index: 2;
  top: 18px;
  left: 18px;
  display: grid;
  justify-items: start;
  gap: 7px;
  padding: 10px 14px 11px;
  border: 1px solid rgba(255, 255, 255, 0.72);
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.84);
  box-shadow: 0 12px 24px -20px rgba(31, 41, 55, 0.45);
  backdrop-filter: blur(10px);
  pointer-events: none;
}

.route-map__place {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.02em;
  color: var(--ink);
}

.route-map__place svg {
  width: 15px;
  height: 15px;
  color: var(--orange-deep);
}

.route-map__kind {
  font-size: 10px;
  line-height: 1.3;
  letter-spacing: 0.06em;
  color: var(--muted);
}

.route-map__legend {
  position: absolute;
  z-index: 2;
  bottom: 36px;
  left: 50%;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  max-width: calc(100% - 32px);
  padding: 9px 16px;
  border: 1px solid rgba(255, 255, 255, 0.8);
  border-radius: var(--radius-pill);
  background: rgba(255, 255, 255, 0.92);
  box-shadow: 0 14px 28px -22px rgba(31, 41, 55, 0.5);
  backdrop-filter: blur(10px);
  white-space: nowrap;
  transform: translateX(-50%);
  pointer-events: none;
}

.route-map__legend-day {
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.08em;
  color: var(--ink-2);
}

.route-map__legend-dot {
  width: 8px;
  height: 8px;
  flex: 0 0 auto;
  border-radius: 50%;
}

.route-map__legend-text {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--ink-2);
  text-overflow: ellipsis;
}

.route-map__footnote {
  position: absolute;
  z-index: 2;
  right: 16px;
  bottom: 12px;
  left: 16px;
  text-align: center;
  font-size: 10px;
  line-height: 1.5;
  color: #61717e;
  text-shadow: 0 1px 0 rgba(255, 255, 255, 0.92);
  pointer-events: none;
}

.marker {
  cursor: pointer;
  outline: none;
}

.marker:not(.is-active-day) {
  opacity: 0.62;
  transition: opacity 0.2s ease;
}

.marker:not(.is-active-day):hover {
  opacity: 0.95;
}

.marker__focus {
  opacity: 0;
  transition: opacity 0.18s ease;
}

.marker.is-selected .marker__focus,
.marker:focus-visible .marker__focus {
  opacity: 1;
}

.marker:hover circle:not(.marker__focus) {
  filter: brightness(1.04);
}

.marker__number {
  fill: #fff;
  font-size: 12.5px;
  font-weight: 700;
  letter-spacing: -0.03em;
  pointer-events: none;
  user-select: none;
}

.marker__name {
  fill: #33414f;
  stroke: rgba(255, 255, 255, 0.94);
  stroke-width: 4.5px;
  paint-order: stroke;
  stroke-linejoin: round;
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.02em;
  pointer-events: none;
  user-select: none;
}

@media (max-width: 920px) {
  .route-map {
    min-height: 0;
  }

  .route-map__title {
    top: 14px;
    left: 14px;
    padding: 8px 12px 9px;
  }

  .route-map__legend {
    bottom: 29px;
    padding: 7px 13px;
  }

  .route-map__footnote {
    bottom: 9px;
    font-size: 9.5px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .marker,
  .marker__focus {
    transition: none;
  }
}
</style>
