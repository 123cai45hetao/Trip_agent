<script setup lang="ts">
import { computed } from 'vue'

import {
  formatClock,
  formatKm,
  formatMinutes,
} from '@/domain/format'
import {
  dayAccent,
  isSpotHead,
  spotNumberAt,
} from '@/domain/itinerary'
import type {
  Citation,
  ItineraryDay,
  ItineraryItem,
} from '@/types/api'

const props = withDefaults(
  defineProps<{
    days: ItineraryDay[]
    activeDay: number
    citations?: Citation[]
    publicMode?: boolean
  }>(),
  {
    citations: () => [],
    publicMode: false,
  },
)

const emit = defineEmits<{
  'open-citation': [evId: string]
}>()

const day = computed<ItineraryDay | null>(() => props.days[props.activeDay] ?? null)
const items = computed(() => day.value?.items ?? [])
const accent = computed(() => dayAccent(props.activeDay))
const dayStyle = computed(() => ({
  '--accent': accent.value.main,
  '--accent-deep': accent.value.deep,
  '--accent-soft': accent.value.soft,
}))
const citationNumbers = computed(
  () => new Map(props.citations.map((citation, index) => [citation.ev_id, index + 1])),
)
const startAnchorVisible = computed(() => {
  const anchor = day.value?.start_anchor
  return props.publicMode ? anchor != null : Boolean(anchor?.name)
})
const returnLegVisible = computed(() => Boolean(day.value?.return_leg))
const returnEndsAtLodging = computed(() => day.value?.start_anchor != null)
const returnLabel = computed(() => (returnEndsAtLodging.value ? '回住宿' : '前往住宿'))

function isMeal(item: ItineraryItem): boolean {
  return Boolean(item.kind && item.kind !== 'spot')
}

function itemNumber(itemIndex: number): number | null {
  return spotNumberAt(props.days, props.activeDay, itemIndex)
}

function itemId(itemIndex: number): string {
  return `stop-${props.activeDay}-${itemIndex}`
}

function travelOrigin(itemIndex: number): string {
  const firstSpot = itemNumber(itemIndex) === spotNumberAt(props.days, props.activeDay, firstSpotIndex.value)
  if (firstSpot) return startAnchorVisible.value ? '从住宿出发' : '前往第一站'
  return '从上一站过来'
}

const firstSpotIndex = computed(() =>
  items.value.findIndex((item) => isSpotHead(item)),
)

const TRAVEL_MODES: Record<string, string> = {
  walk: '步行',
  walking: '步行',
  transit: '公共交通',
  bus: '公交',
  metro: '地铁',
  subway: '地铁',
  taxi: '打车',
  drive: '驾车',
  driving: '驾车',
  bike: '骑行',
  cycling: '骑行',
}

function travelModeLabel(mode?: string | null): string {
  if (!mode) return ''
  return TRAVEL_MODES[mode.toLowerCase()] ?? mode
}

function timeRange(item: ItineraryItem): string {
  const arrive = formatClock(item.arrive)
  const leave = formatClock(item.leave)
  if (arrive && leave) return `${arrive}–${leave}`
  return arrive || leave || ''
}

function citationList(item: ItineraryItem): Array<{ evId: string; number: number }> {
  if (!item.evidence_ids?.length) return []
  const seen = new Set<string>()
  const result: Array<{ evId: string; number: number }> = []
  for (const evId of item.evidence_ids) {
    const number = citationNumbers.value.get(evId)
    if (!number || seen.has(evId)) continue
    seen.add(evId)
    result.push({ evId, number })
  }
  return result
}

function citationTitle(evId: string): string {
  const citation = props.citations.find((entry) => entry.ev_id === evId)
  return citation?.title?.trim() || '查看出处'
}
</script>

<template>
  <div class="day-timeline" :style="dayStyle">
    <div v-if="!day || !items.length" class="timeline-empty">
      <span class="timeline-empty__icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none">
          <path d="M6 4.5h9l3 3V19.5H6V4.5Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
          <path d="M9 11h6M9 14.5h4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
        </svg>
      </span>
      <p class="timeline-empty__title">这一天的具体安排还没出来</p>
      <p class="timeline-empty__text">可以先看看其他日期，或把你想调整的地方告诉我。</p>
    </div>

    <ol v-else class="timeline" aria-label="当天时间轴">
      <li v-if="startAnchorVisible" class="tl-row tl-row--anchor">
        <div class="tl-time">
          <span class="tl-time__tiny">出发</span>
        </div>
        <div class="tl-rail" aria-hidden="true">
          <span class="tl-anchor-dot">
            <svg viewBox="0 0 16 16" fill="none">
              <path d="M3 7.2 8 3l5 4.2v5.4H3V7.2Z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" />
              <path d="M6.3 12.6V9.3h3.4v3.3" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" />
            </svg>
          </span>
        </div>
        <div class="tl-body anchor-card">
          <p class="anchor-card__title">从住宿出发</p>
          <template v-if="!publicMode">
            <p v-if="day.start_anchor?.name" class="anchor-card__name">{{ day.start_anchor.name }}</p>
            <p class="anchor-card__meta">{{ day.start_anchor?.address || '地址未核实' }}</p>
          </template>
        </div>
      </li>

      <template v-for="(item, itemIndex) in items" :key="`${activeDay}-${itemIndex}-${item.name}`">
        <li v-if="isMeal(item)" class="tl-row tl-row--meal">
          <div class="tl-time">
            <span v-if="timeRange(item)" class="tl-time__range">{{ timeRange(item) }}</span>
          </div>
          <div class="tl-rail" aria-hidden="true">
            <span class="tl-meal-dot">
              <svg viewBox="0 0 20 20" fill="none">
                <path d="M3.5 10.5h13c0 3.3-2.4 5.6-5.6 5.6h-1.8c-3.2 0-5.6-2.3-5.6-5.6Z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
                <path d="M7 8.3c0-1.1 1-1.5 1-2.7M10.3 8.3c0-1.1 1-1.5 1-2.7" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
              </svg>
            </span>
            <span class="tl-line" />
          </div>
          <div class="tl-body">
            <div class="meal-card">
              <span class="meal-card__name">{{ item.name }}</span>
              <span class="meal-card__tag">停下来吃口热的</span>
            </div>
          </div>
        </li>

        <template v-else-if="isSpotHead(item)">
          <li v-if="item.travel_min != null" class="tl-row tl-row--travel">
            <div class="tl-time" />
            <div class="tl-rail" aria-hidden="true">
              <span class="tl-travel-icon">
                <svg viewBox="0 0 18 18" fill="none">
                  <path d="M3 12.5c2.4-1.7 4.1-2.5 6-2.5s3.6.8 6 2.5" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
                  <circle cx="5.6" cy="14.1" r="1.2" fill="currentColor" />
                  <circle cx="12.4" cy="14.1" r="1.2" fill="currentColor" />
                  <path d="M6.2 9.4 9 4.2l2.8 5.2" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </span>
              <span class="tl-line" />
            </div>
            <div class="tl-body">
              <p class="travel-line">
                <span class="travel-line__origin">{{ travelOrigin(itemIndex) }}</span>
                <span v-if="item.travel_mode" class="travel-line__mode">{{ travelModeLabel(item.travel_mode) }}</span>
                <span>约 {{ formatMinutes(item.travel_min) }}</span>
                <span v-if="formatKm(item.travel_km)" class="travel-line__km">· {{ formatKm(item.travel_km) }}</span>
              </p>
            </div>
          </li>
          <li :id="itemId(itemIndex)" class="tl-row tl-row--spot">
            <div class="tl-time">
              <span v-if="timeRange(item)" class="tl-time__range">{{ timeRange(item) }}</span>
              <span v-else class="tl-time__tiny">时间待定</span>
            </div>
            <div class="tl-rail" aria-hidden="true">
              <span class="tl-num mono">{{ itemNumber(itemIndex) }}</span>
              <span class="tl-line" />
            </div>
            <div class="tl-body">
              <article class="spot-card">
                <div class="spot-card__top">
                  <h4 class="spot-card__name">{{ item.name }}</h4>
                  <div v-if="citationList(item).length" class="spot-card__cites">
                    <button
                      v-for="cite in citationList(item)"
                      :key="cite.evId"
                      type="button"
                      class="citation-badge mono"
                      :aria-label="`查看出处 ${cite.number}：${citationTitle(cite.evId)}`"
                      @click="emit('open-citation', cite.evId)"
                    >
                      [{{ cite.number }}]
                    </button>
                  </div>
                </div>
                <p v-if="item.stay_min != null" class="spot-card__stay">建议停留 {{ formatMinutes(item.stay_min) }}</p>
                <p v-if="item.reason" class="spot-card__reason">{{ item.reason }}</p>
              </article>
            </div>
          </li>
        </template>

        <li v-else-if="item.segment === 'continue'" class="tl-row tl-row--continue">
          <div class="tl-time">
            <span v-if="timeRange(item)" class="tl-time__range">{{ timeRange(item) }}</span>
          </div>
          <div class="tl-rail" aria-hidden="true">
            <span class="tl-continue-dot" />
            <span class="tl-line" />
          </div>
          <div class="tl-body">
            <p class="continue-line">
              <span class="continue-line__name">{{ item.name }}</span>
              <span>（续）再停留 {{ formatMinutes(item.stay_min) }}</span>
            </p>
          </div>
        </li>
      </template>

      <li v-if="returnLegVisible && day?.return_leg" class="tl-row tl-row--return">
        <div class="tl-time">
          <span v-if="formatClock(day.return_leg.arrive)" class="tl-time__range">{{ formatClock(day.return_leg.arrive) }}</span>
          <span v-else class="tl-time__tiny">返程</span>
        </div>
        <div class="tl-rail" aria-hidden="true">
          <span class="tl-anchor-dot tl-anchor-dot--return">
            <svg viewBox="0 0 16 16" fill="none">
              <path d="M3 7.2 8 3l5 4.2v5.4H3V7.2Z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" />
              <path d="M6.3 12.6V9.3h3.4v3.3" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" />
            </svg>
          </span>
        </div>
        <div class="tl-body anchor-card anchor-card--return">
          <p class="anchor-card__title">{{ returnLabel }}</p>
          <template v-if="!publicMode && day.end_anchor?.name">
            <p class="anchor-card__name">{{ day.end_anchor.name }}</p>
            <p class="anchor-card__meta">{{ day.end_anchor.address || '地址未核实' }}</p>
          </template>
          <p class="anchor-card__meta">
            <template v-if="day.return_leg.mode">{{ travelModeLabel(day.return_leg.mode) }}</template>
            <template v-if="day.return_leg.travel_min != null">
              {{ day.return_leg.mode ? ' · ' : '' }}约 {{ formatMinutes(day.return_leg.travel_min) }}
            </template>
            <template v-if="formatKm(day.return_leg.travel_km)"> · {{ formatKm(day.return_leg.travel_km) }}</template>
          </p>
        </div>
      </li>
    </ol>

    <div v-if="day?.unplaced?.length" class="unplaced" role="note">
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <circle cx="10" cy="10" r="7.5" stroke="currentColor" stroke-width="1.5" />
        <path d="M10 6.2V10l2.5 1.6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      <div>
        <p class="unplaced__title">这几个地方这次没来得及排进去</p>
        <p class="unplaced__names">{{ day.unplaced.join('、') }}</p>
        <p class="unplaced__hint">不是漏了，是当天的开放时间装不下。可以少排一个点，或者换到另一天。</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.day-timeline {
  --timeline-time: 88px;
  --timeline-rail: 34px;
  color: var(--ink);
}

.timeline {
  display: grid;
  gap: 0;
  padding: 2px 0 0;
}

.tl-row {
  display: grid;
  grid-template-columns: var(--timeline-time) var(--timeline-rail) minmax(0, 1fr);
  align-items: stretch;
  scroll-margin-top: 110px;
}

.tl-time {
  padding-top: 3px;
  padding-right: 8px;
  text-align: right;
}

.tl-time__range {
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.6;
  color: var(--muted-strong);
  word-break: keep-all;
  white-space: nowrap;
}

.tl-time__tiny {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--muted-strong);
}

.tl-rail {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.tl-line {
  flex: 1;
  width: 1.5px;
  min-height: 18px;
  background: repeating-linear-gradient(
    to bottom,
    #dadfe6 0,
    #dadfe6 4px,
    transparent 4px,
    transparent 8px
  );
}

.tl-row:last-child .tl-line {
  display: none;
}

.tl-body {
  min-width: 0;
  padding-bottom: 15px;
}

.tl-num {
  position: relative;
  z-index: 1;
  display: grid;
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
  margin-bottom: 7px;
  place-items: center;
  font-size: 12px;
  font-weight: 700;
  line-height: 1;
  color: var(--accent-deep);
  background: var(--accent-soft);
  border: 2px solid #fff;
  border-radius: 50%;
  box-shadow:
    0 0 0 1px color-mix(in srgb, var(--accent) 40%, transparent),
    0 4px 9px -5px color-mix(in srgb, var(--accent) 65%, transparent);
  transition: transform 0.18s ease;
}

.tl-row--spot:hover .tl-num {
  transform: scale(1.08);
}

.spot-card {
  padding: 14px 16px 15px;
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 16px;
  box-shadow: 0 12px 24px -24px rgba(37, 41, 49, 0.45);
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

.tl-row--spot:hover .spot-card {
  border-color: color-mix(in srgb, var(--accent) 35%, var(--line));
  box-shadow: 0 16px 28px -22px color-mix(in srgb, var(--accent) 38%, rgba(37, 41, 49, 0.35));
  transform: translateY(-1px);
}

.spot-card__top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}

.spot-card__name {
  margin: 0;
  font-size: 15.5px;
  font-weight: 680;
  line-height: 1.55;
  letter-spacing: -0.012em;
  color: var(--ink);
}

.spot-card__cites {
  display: flex;
  flex: 0 0 auto;
  gap: 3px;
  padding-top: 1px;
}

.citation-badge {
  padding: 2px 4px;
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--accent-deep);
  background: var(--accent-soft);
  border: 0;
  border-radius: 5px;
  transition:
    background-color 0.15s ease,
    color 0.15s ease;
}

.citation-badge:hover {
  color: #fff;
  background: var(--accent-deep);
}

.spot-card__stay {
  margin-top: 5px;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--muted);
}

.spot-card__reason {
  margin-top: 9px;
  font-size: 13px;
  line-height: 1.8;
  color: var(--ink-2);
}

.tl-row--travel .tl-body {
  padding-bottom: 11px;
}

.tl-travel-icon {
  display: grid;
  width: 24px;
  height: 24px;
  margin-bottom: 5px;
  place-items: center;
  color: #8b929b;
  background: #f3f4f6;
  border-radius: 8px;
}

.tl-travel-icon svg {
  width: 16px;
  height: 16px;
}

.travel-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 3px 7px;
  padding-top: 1px;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--muted);
}

.travel-line__origin {
  color: var(--muted-strong);
}

.travel-line__mode {
  padding: 1px 7px;
  font-weight: 500;
  color: var(--muted-strong);
  background: #f1f2f4;
  border-radius: 5px;
}

.travel-line__km {
  color: var(--muted);
}

.tl-meal-dot {
  position: relative;
  z-index: 1;
  display: grid;
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
  margin-bottom: 7px;
  place-items: center;
  color: #8e6b45;
  background: #fff1df;
  border: 2px solid #fff;
  border-radius: 10px;
  box-shadow: 0 0 0 1px #f1dec6;
}

.tl-meal-dot svg {
  width: 17px;
  height: 17px;
}

.tl-row--meal .tl-body {
  padding-top: 1px;
}

.meal-card {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 10px;
  padding: 9px 13px;
  background: #fffaf4;
  border: 1px dashed #efd8bc;
  border-radius: 12px;
}

.meal-card__name {
  font-size: 12.5px;
  font-weight: 600;
  color: #6e5235;
}

.meal-card__tag {
  font-size: 11px;
  color: #a4835f;
}

.tl-continue-dot {
  position: relative;
  z-index: 1;
  flex: 0 0 auto;
  width: 10px;
  height: 10px;
  margin-top: 8px;
  margin-bottom: 12px;
  background: var(--accent-soft);
  border: 2px solid var(--accent);
  border-radius: 50%;
}

.tl-row--continue .tl-body {
  padding-top: 2px;
  padding-bottom: 12px;
}

.continue-line {
  display: flex;
  flex-wrap: wrap;
  gap: 0 4px;
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--muted-strong);
}

.continue-line__name {
  font-weight: 600;
  color: var(--ink-2);
}

.tl-anchor-dot {
  position: relative;
  z-index: 1;
  display: grid;
  flex: 0 0 auto;
  width: 27px;
  height: 27px;
  margin-bottom: 7px;
  place-items: center;
  color: var(--ink-2);
  background: #f0f1f3;
  border: 2px solid #fff;
  border-radius: 9px;
  box-shadow: 0 0 0 1px #dde0e5;
}

.tl-anchor-dot--return {
  color: var(--blue-ink);
  background: var(--blue-soft);
  box-shadow: 0 0 0 1px #bfdef7;
}

.tl-anchor-dot svg {
  width: 15px;
  height: 15px;
}

.anchor-card {
  padding: 11px 14px;
  background: #f8f9fa;
  border: 1px solid #e8ebef;
  border-radius: 13px;
}

.anchor-card--return {
  margin-bottom: 10px;
  background: #f6faff;
  border-color: #dbeaf8;
}

.anchor-card__title {
  font-size: 12.5px;
  font-weight: 650;
  line-height: 1.6;
  color: var(--ink-2);
}

.anchor-card__name {
  margin-top: 3px;
  font-size: 13px;
  font-weight: 560;
  line-height: 1.6;
  color: var(--ink);
}

.anchor-card__meta {
  margin-top: 2px;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--muted);
  overflow-wrap: anywhere;
}

.unplaced {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-top: 2px;
  padding: 14px 16px;
  background: #fff8ec;
  border: 1px solid #f2dfbd;
  border-radius: 15px;
}

.unplaced > svg {
  flex: 0 0 auto;
  width: 18px;
  height: 18px;
  margin-top: 2px;
  color: #a06a21;
}

.unplaced__title {
  font-size: 12.5px;
  font-weight: 650;
  color: #7b521b;
}

.unplaced__names {
  margin-top: 4px;
  font-size: 12.5px;
  font-weight: 560;
  line-height: 1.7;
  color: var(--ink-2);
}

.unplaced__hint {
  margin-top: 5px;
  font-size: 11.5px;
  line-height: 1.7;
  color: #8a6b43;
}

.timeline-empty {
  padding: 38px 20px;
  text-align: center;
  background: #fbfbf9;
  border: 1px dashed var(--line);
  border-radius: 18px;
}

.timeline-empty__icon {
  display: inline-grid;
  width: 42px;
  height: 42px;
  place-items: center;
  color: var(--muted);
  background: #f1f2f4;
  border-radius: 14px;
}

.timeline-empty__icon svg {
  width: 23px;
  height: 23px;
}

.timeline-empty__title {
  margin-top: 10px;
  font-size: 13.5px;
  font-weight: 620;
  color: var(--ink-2);
}

.timeline-empty__text {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--muted);
}

@media (max-width: 560px) {
  .day-timeline {
    --timeline-time: 82px;
    --timeline-rail: 31px;
  }

  .tl-time__range {
    font-size: 10.5px;
  }

  .spot-card {
    padding: 12px 13px;
    border-radius: 14px;
  }

  .spot-card__name {
    font-size: 14.5px;
  }

  .spot-card__reason {
    font-size: 12.5px;
    line-height: 1.75;
  }

  .continue-line {
    font-size: 12px;
  }

  .anchor-card {
    padding: 10px 12px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .spot-card,
  .tl-num {
    transition: none;
  }
}
</style>
