<script setup lang="ts">
import { computed, ref, watch } from 'vue'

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
  EditLock,
  ItineraryDay,
  ItineraryItem,
} from '@/types/api'

const props = withDefaults(
  defineProps<{
    days: ItineraryDay[]
    activeDay: number
    citations?: Citation[]
    publicMode?: boolean
    editable?: boolean
    busy?: boolean
    locks?: EditLock[]
    tickets?: Record<string, number | null>
  }>(),
  {
    citations: () => [],
    publicMode: false,
    editable: false,
    busy: false,
    locks: () => [],
    tickets: () => ({}),
  },
)

const emit = defineEmits<{
  'open-citation': [evId: string]
  'toggle-lock': [poiId: string]
  'remove-spot': [poiId: string]
  'move-spot': [payload: { poiId: string; day?: number; position?: number }]
  'optimize-day': [day: number]
  'open-add': [payload: { day: number; position: number }]
  'set-ticket': [payload: { poiId: string; amount: number | null }]
}>()

const day = computed<ItineraryDay | null>(() => props.days[props.activeDay] ?? null)
const items = computed(() => day.value?.items ?? [])
const accent = computed(() => dayAccent(props.activeDay))
const dayStyle = computed(() => ({
  '--accent': accent.value.main,
  '--accent-deep': accent.value.deep,
  '--accent-soft': accent.value.soft,
}))

const spotItems = computed(() => items.value.filter((item) => isSpotHead(item)))
const spotCount = computed(() => spotItems.value.length)
const lockByPoi = computed(() => {
  const map = new Map<string, EditLock>()
  for (const lock of props.locks ?? []) {
    if (lock?.poi_id && !map.has(lock.poi_id)) map.set(lock.poi_id, lock)
  }
  return map
})

// 景点卡片里的门票输入（P6：门票在景点卡片上填，不再塞进预算卡）
const ticketDrafts = ref<Record<string, string>>({})
watch(
  () => [props.tickets, props.activeDay, props.days] as const,
  () => syncTicketDrafts(),
  { immediate: true, deep: true },
)
watch(
  () => props.busy,
  (busy, previous) => {
    if (previous && !busy) syncTicketDrafts()
  },
)

function draftValue(amount?: number | null): string {
  return amount == null ? '' : String(amount)
}

function syncTicketDrafts(): void {
  const next: Record<string, string> = {}
  for (const item of spotItems.value) {
    if (item.poi_id) next[item.poi_id] = draftValue(props.tickets[item.poi_id])
  }
  ticketDrafts.value = next
}

function onTicketInput(poiId: string, event: Event): void {
  ticketDrafts.value[poiId] = (event.target as HTMLInputElement).value
}

function blurTarget(event: Event): void {
  ;(event.target as HTMLInputElement | null)?.blur()
}

function onTicketCommit(item: ItineraryItem): void {
  const poiId = item.poi_id
  if (!poiId || props.busy) return
  const raw = String(ticketDrafts.value[poiId] ?? '').trim()
  const currentRaw = props.tickets[poiId]
  const current = currentRaw == null ? null : Math.round(Number(currentRaw))
  let next: number | null = null
  if (raw) {
    const number = Number(raw)
    if (!Number.isFinite(number) || number < 0 || number > 1_000_000) {
      ticketDrafts.value[poiId] = draftValue(current)
      return
    }
    next = Math.round(number)
  }
  if (next === current) {
    ticketDrafts.value[poiId] = draftValue(current)
    return
  }
  emit('set-ticket', { poiId, amount: next })
}

function spotOrdinal(itemIndex: number): number {
  return items.value.slice(0, itemIndex).filter((entry) => isSpotHead(entry)).length
}

function isLocked(item: ItineraryItem): boolean {
  return Boolean(item.poi_id && lockByPoi.value.has(item.poi_id))
}

function toggleLock(item: ItineraryItem): void {
  if (!item.poi_id || props.busy) return
  emit('toggle-lock', item.poi_id)
}

function removeSpot(item: ItineraryItem): void {
  if (!item.poi_id || props.busy) return
  emit('remove-spot', item.poi_id)
}

function moveSpot(item: ItineraryItem, position: number): void {
  if (!item.poi_id || props.busy || isLocked(item)) return
  emit('move-spot', { poiId: item.poi_id, day: props.activeDay + 1, position })
}

function openAdd(position: number): void {
  if (props.busy) return
  emit('open-add', { day: props.activeDay + 1, position })
}

function optimizeDay(): void {
  if (props.busy || spotCount.value < 2) return
  emit('optimize-day', props.activeDay + 1)
}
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
      <button
        v-if="editable && day"
        type="button"
        class="gap-btn gap-btn--empty"
        :disabled="busy"
        @click="openAdd(0)"
      >
        ＋ 给这一天添加地点
      </button>
    </div>

    <template v-else>
      <div v-if="editable" class="day-edit-actions">
        <span v-if="busy" class="day-edit-actions__busy">正在更新行程…</span>
        <button
          type="button"
          class="day-edit-optimize"
          :disabled="busy || spotCount < 2"
          :title="spotCount < 2 ? '至少两个地点才需要优化路线' : '按最短路线重排当天顺序'"
          @click="optimizeDay"
        >
          优化路线
        </button>
      </div>

      <ol class="timeline" aria-label="当天时间轴">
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

      <li v-if="editable" class="tl-row tl-row--gap">
        <div class="tl-time" />
        <div class="tl-rail" aria-hidden="true">
          <span class="tl-gap-dot" />
        </div>
        <div class="tl-body">
          <button type="button" class="gap-btn" :disabled="busy" @click="openAdd(0)">＋ 在当天最前添加地点</button>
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
          <li v-if="editable && spotOrdinal(itemIndex) > 0" class="tl-row tl-row--gap">
            <div class="tl-time" />
            <div class="tl-rail" aria-hidden="true">
              <span class="tl-gap-dot" />
            </div>
            <div class="tl-body">
              <button type="button" class="gap-btn" :disabled="busy" @click="openAdd(spotOrdinal(itemIndex))">
                ＋ 在此添加地点
              </button>
            </div>
          </li>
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
              <article class="spot-card" :class="{ 'spot-card--locked': isLocked(item) }">
                <div class="spot-card__top">
                  <h4 class="spot-card__name">
                    {{ item.name }}
                    <span v-if="isLocked(item)" class="spot-card__lock-badge">
                      <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
                        <rect x="3.2" y="7" width="9.6" height="6.4" rx="1.6" stroke="currentColor" stroke-width="1.4" />
                        <path d="M5.4 7V5.2a2.6 2.6 0 0 1 5.2 0V7" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
                      </svg>
                      已锁定 · 第 {{ lockByPoi.get(item.poi_id ?? '')?.day ?? activeDay + 1 }} 天
                    </span>
                  </h4>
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

                <label v-if="editable && item.poi_id" class="spot-ticket">
                  <span class="spot-ticket__label">门票</span>
                  <span class="spot-ticket__wrap">
                    <span class="spot-ticket__unit">¥</span>
                    <input
                      class="spot-ticket__input mono"
                      type="number"
                      min="0"
                      step="1"
                      inputmode="numeric"
                      placeholder="未填"
                      :value="ticketDrafts[item.poi_id] ?? ''"
                      :disabled="busy"
                      :aria-label="`${item.name} 门票金额`"
                      @input="onTicketInput(item.poi_id, $event)"
                      @change="onTicketCommit(item)"
                      @keydown.enter="blurTarget"
                    />
                    <span class="spot-ticket__unit">元</span>
                  </span>
                </label>

                <div v-if="editable" class="spot-tools" role="group" :aria-label="`调整 ${item.name}`">
                  <button
                    type="button"
                    class="spot-tool"
                    :class="{ 'is-active': isLocked(item) }"
                    :aria-pressed="isLocked(item)"
                    :disabled="busy"
                    @click="toggleLock(item)"
                  >
                    <svg v-if="isLocked(item)" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                      <rect x="3.2" y="7" width="9.6" height="6.4" rx="1.6" stroke="currentColor" stroke-width="1.4" />
                      <path d="M5.4 7V5.2a2.6 2.6 0 0 1 5.2 0V7" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
                    </svg>
                    <svg v-else viewBox="0 0 16 16" fill="none" aria-hidden="true">
                      <rect x="3.2" y="7" width="9.6" height="6.4" rx="1.6" stroke="currentColor" stroke-width="1.4" />
                      <path d="M5.4 7V5.2a2.6 2.6 0 0 1 4.6-1.5" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
                    </svg>
                    {{ isLocked(item) ? '解锁' : '锁定' }}
                  </button>
                  <button
                    type="button"
                    class="spot-tool"
                    :disabled="busy || isLocked(item) || spotOrdinal(itemIndex) <= 0"
                    @click="moveSpot(item, spotOrdinal(itemIndex) - 1)"
                  >
                    上移
                  </button>
                  <button
                    type="button"
                    class="spot-tool"
                    :disabled="busy || isLocked(item) || spotOrdinal(itemIndex) >= spotCount - 1"
                    @click="moveSpot(item, spotOrdinal(itemIndex) + 1)"
                  >
                    下移
                  </button>
                  <button
                    type="button"
                    class="spot-tool spot-tool--danger"
                    :disabled="busy"
                    @click="removeSpot(item)"
                  >
                    删除
                  </button>
                </div>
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

      <li v-if="editable" class="tl-row tl-row--gap">
        <div class="tl-time" />
        <div class="tl-rail" aria-hidden="true">
          <span class="tl-gap-dot" />
        </div>
        <div class="tl-body">
          <button type="button" class="gap-btn" :disabled="busy" @click="openAdd(spotCount)">
            ＋ 在当天末尾添加地点
          </button>
        </div>
      </li>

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
    </template>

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
  --timeline-time: 84px;
  --timeline-rail: 32px;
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
  padding-top: 11px;
  padding-right: 10px;
  text-align: left;
}

.tl-time__range {
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
  line-height: 1.5;
  letter-spacing: -0.01em;
  color: var(--ink-2);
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
    #DADFE6 0,
    #DADFE6 4px,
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
  width: 26px;
  height: 26px;
  margin-top: 8px;
  margin-bottom: 7px;
  place-items: center;
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
  color: var(--accent-deep);
  background: #fff;
  border: 1.5px solid var(--accent);
  border-radius: 50%;
  box-shadow:
    0 0 0 4px #f6f8fd,
    0 6px 12px -8px color-mix(in srgb, var(--accent) 50%, transparent);
  transition: transform 0.18s ease;
}

.tl-row--spot:hover .tl-num {
  transform: scale(1.08);
}

.spot-card {
  padding: 14px 16px 13px;
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 18px;
  box-shadow: 0 1px 2px rgba(26, 35, 48, 0.03), 0 12px 26px -20px rgba(26, 35, 48, 0.3);
  transition:
    border-color 0.25s ease,
    box-shadow 0.25s ease,
    transform 0.25s ease;
}

.tl-row--spot:hover .spot-card {
  border-color: #dfe0e2;
  box-shadow: 0 2px 4px rgba(26, 35, 48, 0.04), 0 28px 44px -26px rgba(26, 35, 48, 0.34);
  transform: translateY(-3px);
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
  font-weight: 800;
  line-height: 1.55;
  letter-spacing: -0.005em;
  color: var(--ink);
}

.spot-card__cites {
  display: flex;
  flex: 0 0 auto;
  gap: 3px;
  padding-top: 1px;
}

.citation-badge {
  display: inline-grid;
  min-width: 20px;
  height: 19px;
  padding: 0 5px;
  place-items: center;
  font-family: var(--font-mono);
  font-size: 10px;
  font-weight: 700;
  line-height: 1;
  color: var(--sun-ink);
  background: var(--sun-soft);
  border: 1px solid #eedfb9;
  border-radius: 6px;
  transition:
    background-color 0.15s ease,
    color 0.15s ease;
}

.citation-badge:hover {
  color: var(--sun-ink);
  background: #f8e8c6;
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

/* ---------- P6 清单式编辑 ---------- */
.day-edit-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin: 8px 0 10px;
}

.day-edit-actions__busy {
  color: #6A7086;
  font-size: 11px;
  line-height: 1.5;
}

.day-edit-optimize {
  min-height: 30px;
  padding: 0 12px;
  border: 1px solid #d4dcf4;
  border-radius: 999px;
  background: var(--teal-soft);
  color: var(--teal-deep);
  font-family: inherit;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  transition: background 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.day-edit-optimize:hover:not(:disabled) {
  background: #fff;
  border-color: #d4dcf4;
  transform: translateY(-1px);
  box-shadow: var(--shadow-soft);
}

.day-edit-optimize:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.tl-row--gap .tl-body {
  padding: 2px 0 10px;
}

.tl-gap-dot {
  position: relative;
  z-index: 1;
  width: 8px;
  height: 8px;
  margin-top: 6px;
  margin-bottom: 10px;
  border: 1.5px dashed #AFB6C8;
  border-radius: 50%;
  background: #fff;
}

.gap-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 28px;
  padding: 0 12px;
  border: 1px dashed #dadcde;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.6);
  color: var(--muted);
  font-family: inherit;
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  cursor: pointer;
  transition: border-color 0.2s ease, color 0.2s ease, background 0.2s ease;
}

.gap-btn:hover:not(:disabled) {
  border-color: var(--teal);
  background: #fff;
  color: var(--teal-deep);
}

.gap-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.gap-btn--empty {
  margin-top: 12px;
}

.spot-card--locked {
  border-color: color-mix(in srgb, var(--teal) 45%, var(--line));
  background: linear-gradient(180deg, #fbfcfe 0%, #f4f6fc 100%);
}

.spot-card__lock-badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-left: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--teal-soft);
  color: var(--teal-ink);
  font-size: 10px;
  font-weight: 650;
  line-height: 1.6;
  vertical-align: 1px;
  white-space: nowrap;
}

.spot-card__lock-badge svg {
  width: 11px;
  height: 11px;
}

.spot-ticket {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  padding: 3px 8px 3px 10px;
  border: 1px solid #DDE0E9;
  border-radius: 999px;
  background: #F8F9FC;
  cursor: text;
}

.spot-ticket__label {
  color: #5A6382;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.spot-ticket__wrap {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.spot-ticket__input {
  width: 58px;
  height: 22px;
  padding: 0 2px;
  border: 0;
  border-radius: 6px;
  outline: none;
  background: transparent;
  color: var(--ink);
  font-size: 12px;
  font-weight: 650;
  text-align: right;
}

.spot-ticket__input::placeholder {
  color: var(--faint, #A3AAB4);
  font-family: var(--font-sans);
  font-weight: 500;
}

.spot-ticket__input:focus {
  background: #fff;
  box-shadow: 0 0 0 2px rgba(74, 110, 210, 0.22);
}

.spot-ticket__input:disabled {
  opacity: 0.55;
}

.spot-ticket__unit {
  color: var(--muted);
  font-size: 10.5px;
}

.spot-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 11px;
  padding-top: 10px;
  border-top: 1px dashed var(--line);
}

.spot-tool {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 28px;
  padding: 5px 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: #fafafc;
  color: var(--ink-2);
  font-family: inherit;
  font-size: 10.5px;
  font-weight: 500;
  line-height: 1.2;
  cursor: pointer;
  transition: border-color 0.2s ease, background 0.2s ease, color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.spot-tool svg {
  width: 12px;
  height: 12px;
}

.spot-tool:hover:not(:disabled) {
  border-color: #d6d7da;
  background: #fff;
  color: var(--ink);
  transform: translateY(-1px);
  box-shadow: var(--shadow-soft);
}

.spot-tool:focus-visible,
.gap-btn:focus-visible,
.day-edit-optimize:focus-visible {
  outline: 2px solid var(--teal);
  outline-offset: 2px;
}

.spot-tool:disabled {
  opacity: 0.42;
  cursor: not-allowed;
}

.spot-tool.is-active {
  border-color: #C1CBE5;
  background: var(--teal-soft);
  color: var(--teal-ink);
}

.spot-tool--select {
  appearance: none;
  -webkit-appearance: none;
  padding-right: 12px;
  max-width: 118px;
}

.spot-tool--danger {
  border-color: #f0d9d9;
  background: #fdf4f4;
  color: #b45b5b;
}

.spot-tool--danger:hover:not(:disabled) {
  border-color: #e8c4c4;
  background: #fbeaea;
  color: #a44d4d;
}

.tl-row--travel .tl-body {
  padding-bottom: 11px;
}

.tl-travel-icon {
  display: grid;
  width: 20px;
  height: 20px;
  margin-top: 7px;
  margin-bottom: 4px;
  place-items: center;
  color: var(--ink-2);
  background: var(--canvas-2);
  border-radius: 50%;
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
  padding: 2px 8px;
  font-size: 10px;
  font-weight: 600;
  color: var(--ink-2);
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 999px;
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
  color: #87714C;
  background: #F8F2E6;
  border: 2px solid #fff;
  border-radius: 10px;
  box-shadow: 0 0 0 1px #EDE0CA;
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
  padding: 10px 14px;
  background: #faf6ec;
  border: 1px dashed #e9dfc8;
  border-radius: 14px;
}

.meal-card__name {
  font-size: 12px;
  font-weight: 800;
  color: var(--ink-2);
}

.meal-card__tag {
  font-size: 11px;
  color: var(--muted);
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
  width: 26px;
  height: 26px;
  margin-top: 8px;
  margin-bottom: 7px;
  place-items: center;
  color: var(--ocean-deep);
  background: var(--ocean-soft);
  border: 1.5px solid #cbe4f8;
  border-radius: 50%;
  box-shadow: 0 0 0 4px #fafcfe, 0 6px 12px -8px rgba(60, 138, 205, 0.5);
}

.tl-anchor-dot--return {
  color: var(--ocean-deep);
  background: var(--ocean-soft);
}

.tl-anchor-dot svg {
  width: 15px;
  height: 15px;
}

.anchor-card {
  padding: 11px 14px;
  background: rgba(251, 251, 253, 0.82);
  border: 1px dashed #dadcde;
  border-radius: 16px;
}

.anchor-card--return {
  margin-bottom: 10px;
  background: rgba(251, 251, 253, 0.82);
  border-color: #dadcde;
}

.anchor-card__title {
  font-size: 12.5px;
  font-weight: 800;
  line-height: 1.6;
  color: var(--ink);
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
  background: #fbf5e6;
  border: 1px solid #f1e4c4;
  border-radius: 16px;
}

.unplaced > svg {
  flex: 0 0 auto;
  width: 18px;
  height: 18px;
  margin-top: 2px;
  color: #956E2C;
}

.unplaced__title {
  font-size: 12.5px;
  font-weight: 650;
  color: #725524;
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
  color: #846E49;
}

.timeline-empty {
  padding: 38px 20px;
  text-align: center;
  background: #FAFAFA;
  border: 1px dashed var(--line);
  border-radius: 18px;
}

.timeline-empty__icon {
  display: inline-grid;
  width: 42px;
  height: 42px;
  place-items: center;
  color: var(--muted);
  background: #F1F2F4;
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
