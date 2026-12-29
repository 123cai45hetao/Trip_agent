<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import AddSpotSheet from '@/components/AddSpotSheet.vue'
import BrandMark from '@/components/BrandMark.vue'
import BudgetCard from '@/components/BudgetCard.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import DayTimeline from '@/components/DayTimeline.vue'
import ItineraryMap, { type MapViewMode } from '@/components/ItineraryMap.vue'
import MessageComposer from '@/components/MessageComposer.vue'
import NotesPanel from '@/components/NotesPanel.vue'
import ShareDialog from '@/components/ShareDialog.vue'
import {
  buildTripTitle,
  formatDateSpan,
  formatDateWithWeekday,
  formatMoney,
  formatMonthDay,
  formatWeekday,
  paceLabel,
  partyLabel,
  weatherIcon,
} from '@/domain/format'
import { dayTabMeta, isSpotHead, resultDays, resultSpotCount } from '@/domain/itinerary'
import { selectResultNotices } from '@/domain/notices'
import { buildShareSnapshot } from '@/services/share'
import { saveShareSnapshot } from '@/services/storage'
import { useTripStore } from '@/stores/trip'
import type {
  Citation,
  EditLock,
  EditOptionCandidate,
  EditPayload,
  ItineraryDay,
  TripResult,
  Weather,
} from '@/types/api'

const trip = useTripStore()
const router = useRouter()

const feedbackRef = ref<InstanceType<typeof MessageComposer> | null>(null)
const notesRef = ref<InstanceType<typeof NotesPanel> | null>(null)

const result = computed<TripResult | null>(() => trip.result.value)
const days = computed<ItineraryDay[]>(() => resultDays(result.value ?? undefined))
const spotCount = computed(() => resultSpotCount(result.value ?? undefined))
const titleParts = computed(() =>
  result.value ? buildTripTitle(result.value) : { title: '我的行程', city: '旅行', days: null },
)
const constraints = computed(
  () => result.value?.constraints ?? result.value?.itinerary?.constraints ?? {},
)
const citations = computed<Citation[]>(() => result.value?.citations ?? [])
// 回复、通知和提醒可能描述同一件事；只留尚未在回复或预算卡里出现的内容。
const visibleNotices = computed(() => selectResultNotices(result.value ?? {}))
const warnings = computed(() => visibleNotices.value.warnings)
const notice = computed(() => visibleNotices.value.notice ?? '')
const lodgings = computed(() =>
  (result.value?.lodgings ?? []).filter((lodging) => lodging.name?.trim()),
)

// ---------------- P6 清单式编辑 ----------------
const locks = computed<EditLock[]>(() => result.value?.edit?.locks ?? [])
const lockMap = computed(() => {
  const map = new Map<string, EditLock>()
  for (const lock of locks.value) {
    if (lock?.poi_id && !map.has(lock.poi_id)) map.set(lock.poi_id, lock)
  }
  return map
})
const manualTickets = computed<Record<string, number | null>>(
  () => result.value?.edit?.manual_costs?.tickets ?? {},
)
const manualLodging = computed<number | null>(() => result.value?.edit?.manual_costs?.lodging ?? null)
const allSpots = computed<Array<{ poi_id: string; name: string }>>(() => {
  const seen = new Set<string>()
  const out: Array<{ poi_id: string; name: string }> = []
  for (const day of days.value) {
    for (const item of day.items ?? []) {
      if (!isSpotHead(item) || !item.poi_id || seen.has(item.poi_id)) continue
      seen.add(item.poi_id)
      out.push({ poi_id: item.poi_id, name: item.name })
    }
  }
  return out
})
const editable = computed(() => trip.phase.value === 'done' && Boolean(result.value))
const editBusy = computed(() => trip.editing.value || trip.busy.value)
const anchorHotelName = computed(() => result.value?.itinerary?.lodging?.name ?? '')
const lodgingSectionVisible = computed(() => lodgings.value.length > 0 || days.value.length > 0)
const hotelName = ref('')

const confirmTarget = ref<{ poiId: string; name: string } | null>(null)
const addSheetOpen = ref(false)
const addTarget = ref<{ day: number; position: number } | null>(null)
const addCandidates = ref<EditOptionCandidate[]>([])
const addLoading = ref(false)
const addError = ref<string | null>(null)
const addPositionLabel = computed(() => {
  const target = addTarget.value
  if (!target) return ''
  if (target.position <= 0) return '当天最前'
  const day = days.value[target.day - 1]
  const count = (day?.items ?? []).filter((item) => isSpotHead(item)).length
  if (target.position >= count) return '当天末尾'
  return `第 ${target.position} 个景点之后`
})

let editToastTimer: ReturnType<typeof setTimeout> | null = null
watch(
  () => trip.editError.value,
  (message) => {
    if (editToastTimer) clearTimeout(editToastTimer)
    editToastTimer = null
    if (!message) return
    editToastTimer = setTimeout(() => {
      trip.clearEditError()
    }, 6000)
  },
)

function spotName(poiId: string): string {
  return allSpots.value.find((spot) => spot.poi_id === poiId)?.name ?? '这个地点'
}

function handleToggleLock(poiId: string): void {
  const locked = lockMap.value.has(poiId)
  void trip.editTrip({ op: locked ? 'unlock' : 'lock', poi_id: poiId })
}

function handleRemoveSpot(poiId: string): void {
  const name = spotName(poiId)
  if (lockMap.value.has(poiId)) {
    trip.notifyEditError(`「${name}」已锁定，先解锁再删除。`)
    return
  }
  if (editBusy.value) return
  confirmTarget.value = { poiId, name }
}

function confirmRemove(): void {
  const target = confirmTarget.value
  confirmTarget.value = null
  if (!target || editBusy.value) return
  void trip.editTrip({ op: 'remove', poi_id: target.poiId })
}

function handleMoveSpot(payload: { poiId: string; day?: number; position?: number }): void {
  if (lockMap.value.has(payload.poiId)) {
    trip.notifyEditError(`「${spotName(payload.poiId)}」已锁定，先解锁再移动。`)
    return
  }
  const request: EditPayload = { op: 'move', poi_id: payload.poiId }
  if (payload.day != null) request.day = payload.day
  if (payload.position != null) request.position = payload.position
  void trip.editTrip(request)
}

function handleOptimizeDay(day: number): void {
  void trip.editTrip({ op: 'optimize_day', day })
}

async function openAddSheet(payload: { day: number; position: number }): Promise<void> {
  if (editBusy.value) return
  addTarget.value = payload
  addSheetOpen.value = true
  addCandidates.value = []
  addError.value = null
  addLoading.value = true
  const options = await trip.fetchEditOptions()
  addLoading.value = false
  if (!addSheetOpen.value || !addTarget.value) return
  if (options) {
    addCandidates.value = options.candidates ?? []
    return
  }
  addError.value = trip.editError.value || '候选地点没拿到，稍后再试。'
  trip.clearEditError()
}

function closeAddSheet(): void {
  addSheetOpen.value = false
  addTarget.value = null
  addCandidates.value = []
  addLoading.value = false
  addError.value = null
}

function pickCandidate(poiId: string): void {
  const target = addTarget.value
  closeAddSheet()
  if (!target) return
  void trip.editTrip({ op: 'add', poi_id: poiId, day: target.day, position: target.position })
}

function handleSetTicket(payload: { poiId: string; amount: number | null }): void {
  void trip.editTrip({ op: 'set_cost', kind: 'ticket', poi_id: payload.poiId, amount: payload.amount })
}

function handleSetLodging(amount: number | null): void {
  void trip.editTrip({ op: 'set_cost', kind: 'lodging', amount })
}

async function submitHotel(): Promise<void> {
  if (editBusy.value) return
  const name = String(hotelName.value ?? '').trim()
  if (!name) {
    trip.notifyEditError('先填酒店名，腾讯地图核实到坐标后才能设为住宿。')
    return
  }
  await trip.editTrip({ op: 'set_hotel', name })
  if (!trip.editError.value && result.value?.itinerary?.lodging?.name) {
    hotelName.value = ''
  }
}

const activeDay = ref(0)
const activeSpotKey = ref<string | null>(null)
const mapMode = ref<MapViewMode>('fallback')
const mapAriaLabel = computed(() =>
  mapMode.value === 'real' ? '行程真实路线地图' : '行程路线示意，非实际地理位置',
)

const currentDay = computed<ItineraryDay | null>(() => days.value[activeDay.value] ?? null)
const currentWeather = computed<Weather | null>(() => {
  const day = currentDay.value
  if (!day) return null
  return day.weather ?? (day.date ? result.value?.weather?.[day.date] : null) ?? null
})
const currentWeatherIcon = computed(() =>
  currentWeather.value ? weatherIcon(currentWeather.value) : 'unknown',
)

const dateText = computed(() => {
  const first = days.value[0]?.date
  const last = days.value[days.value.length - 1]?.date
  const span = formatDateSpan(first, last)
  if (span) return span
  return constraints.value.start_date ? formatDateWithWeekday(constraints.value.start_date) : ''
})

const metaItems = computed(() => {
  const list: Array<{ key: string; text: string }> = []
  if (dateText.value) list.push({ key: 'date', text: dateText.value })
  const party = partyLabel(constraints.value.party)
  if (party) list.push({ key: 'party', text: party })
  const pace = paceLabel(constraints.value.pace)
  if (pace) list.push({ key: 'pace', text: pace })
  const budgetTotal = result.value?.budget?.budget_total ?? constraints.value.budget_total
  if (result.value?.budget || budgetTotal != null) {
    list.push({
      key: 'budget',
      text:
        budgetTotal == null
          ? '预算未设上限'
          : `预算 ${formatMoney(budgetTotal, result.value?.budget?.currency)}`,
    })
  }
  return list
})

const tabs = computed(() =>
  days.value.map((day, index) => {
    const dateParts = [formatMonthDay(day.date), formatWeekday(day.date)].filter(Boolean)
    return {
      index,
      label: `DAY ${index + 1}`,
      date: dateParts.join(' ') || (day.day ? `第 ${day.day} 天` : '日期待定'),
      summary: dayTabMeta(day),
      color: `var(--day-${(index % 4) + 1})`,
    }
  }),
)

const weatherRange = computed(() => {
  const w = currentWeather.value
  if (!w) return ''
  const low = w.temp_min
  const high = w.temp_max
  if (low != null && high != null) return `${low}–${high}°C`
  if (high != null) return `最高 ${high}°C`
  if (low != null) return `最低 ${low}°C`
  return ''
})

const weatherRain = computed(() => {
  const probability = currentWeather.value?.rain_prob
  return probability == null ? '' : `降水 ${probability}%`
})

const shareOpen = ref(false)
const shareUrl = computed(() => {
  const id = trip.threadId.value
  if (!id || typeof window === 'undefined') return ''
  return `${window.location.origin}/s/${encodeURIComponent(id)}`
})

watch(
  () => days.value.length,
  (length) => {
    if (activeDay.value >= length) {
      activeDay.value = Math.max(0, length - 1)
      activeSpotKey.value = null
    }
  },
)

// 只有新一版行程（首次生成/反馈重选）才回到第 1 天；清单编辑保留用户正在看的那一天
watch(
  () => trip.viewEpoch.value,
  () => {
    activeDay.value = 0
    activeSpotKey.value = null
  },
)

onBeforeUnmount(() => {
  if (editToastTimer) clearTimeout(editToastTimer)
  editToastTimer = null
})

function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  )
}

function selectTab(index: number): void {
  if (index < 0 || index >= days.value.length || index === activeDay.value) return
  activeDay.value = index
  activeSpotKey.value = null
}

function onTabKeydown(event: KeyboardEvent, index: number): void {
  const count = days.value.length
  if (!count) return
  let target = index
  if (event.key === 'ArrowRight') target = (index + 1) % count
  else if (event.key === 'ArrowLeft') target = (index - 1 + count) % count
  else if (event.key === 'Home') target = 0
  else if (event.key === 'End') target = count - 1
  else return
  event.preventDefault()
  selectTab(target)
  void nextTick(() => document.getElementById(`day-tab-${target}`)?.focus())
}

async function handleMarkerSelect(payload: {
  dayIndex: number
  itemIndex: number
  key: string
}): Promise<void> {
  if (payload.dayIndex < 0 || payload.dayIndex >= days.value.length) return
  activeDay.value = payload.dayIndex
  activeSpotKey.value = payload.key
  await nextTick()
  const target = document.getElementById(`stop-${payload.dayIndex}-${payload.itemIndex}`)
  target?.scrollIntoView?.({
    behavior: prefersReducedMotion() ? 'auto' : 'smooth',
    block: 'center',
  })
}

async function openCitation(evId: string): Promise<void> {
  await notesRef.value?.openCitation(evId)
}

function citationNumber(evId: string): number {
  return citations.value.findIndex((citation) => citation.ev_id === evId) + 1
}

function evidenceFor(ids?: string[]): Array<{ evId: string; number: number }> {
  return (ids ?? [])
    .map((evId) => ({ evId, number: citationNumber(evId) }))
    .filter((entry) => entry.number > 0)
}

function startRework(): void {
  if (!trip.draft.value.trim()) trip.draft.value = '换一批，再排一版'
  void nextTick(() => feedbackRef.value?.focus())
}

function openShare(): void {
  if (!result.value || !trip.threadId.value) return
  saveShareSnapshot(buildShareSnapshot(trip.threadId.value, result.value))
  shareOpen.value = true
}

function selectDayFromMap(index: number): void {
  if (index < 0 || index >= days.value.length) return
  activeDay.value = index
  activeSpotKey.value = null
}

function previewShare(): void {
  const id = trip.threadId.value
  if (!id) return
  void router.push({ name: 'share', params: { threadId: id } })
}

</script>

<template>
  <div v-if="result" class="result-view">
    <div class="result-layout">
      <section class="result-card" aria-labelledby="trip-title">
        <aside class="map-panel" :aria-label="mapAriaLabel">
          <div class="map-panel__sticky">
            <ItineraryMap
              :days="days"
              :active-day="activeDay"
              :selected-key="activeSpotKey"
              :city="titleParts.city"
              :map="result.itinerary?.map ?? null"
              map-id="result-map"
              @select-day="selectDayFromMap"
              @select-stop="handleMarkerSelect"
              @mode-change="mapMode = $event"
            />
          </div>
        </aside>

        <div class="plan-panel">
          <header class="plan-head">
            <div class="plan-head__bar">
              <p class="eyebrow plan-head__eyebrow">
                行程已排好 · {{ days.length }} 天<span v-if="spotCount"> · {{ spotCount }} 个地点</span>
              </p>
              <div class="plan-head__actions">
                <button type="button" class="text-btn" @click="startRework">再排一版</button>
                <button type="button" class="share-btn" @click="openShare">
                  <svg viewBox="0 0 20 20" aria-hidden="true">
                    <circle cx="15" cy="4.5" r="2.1" />
                    <circle cx="5" cy="10" r="2.1" />
                    <circle cx="15" cy="15.5" r="2.1" />
                    <path d="m6.9 9 6.2-3.5M6.9 11l6.2 3.5" />
                  </svg>
                  分享行程
                </button>
              </div>
            </div>

            <h1 id="trip-title" class="plan-head__title">{{ titleParts.title }}</h1>

            <ul v-if="metaItems.length" class="meta-strip" aria-label="行程概要">
              <li v-for="item in metaItems" :key="item.key" :class="`meta-strip__item meta-strip__item--${item.key}`">
                {{ item.text }}
              </li>
            </ul>

            <div v-if="result.reply" class="reply-bubble">
              <span class="reply-bubble__avatar" aria-hidden="true"><BrandMark /></span>
              <div class="reply-bubble__body">
                <span class="reply-bubble__name">拾程说</span>
                <p class="reply-bubble__text">{{ result.reply }}</p>
              </div>
            </div>

            <p v-if="notice" class="notice-bar" role="status">
              <svg viewBox="0 0 20 20" aria-hidden="true">
                <circle cx="10" cy="10" r="7.2" />
                <path d="M10 9v4.2M10 6.3v.4" />
              </svg>
              <span>{{ notice }}</span>
            </p>

            <div v-if="warnings.length" class="warning-card" role="note" aria-label="出发前留意">
              <p class="warning-card__title">
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <path d="M10 2.8 17.2 15H2.8L10 2.8Z" />
                  <path d="M10 7.4v3.6M10 13.4v.3" />
                </svg>
                出发前留意
              </p>
              <ul class="warning-card__list">
                <li v-for="warning in warnings" :key="warning">{{ warning }}</li>
              </ul>
            </div>
          </header>

          <template v-if="days.length">
            <div class="day-tabs" role="tablist" aria-label="按天查看行程">
              <button
                v-for="tab in tabs"
                :id="`day-tab-${tab.index}`"
                :key="tab.index"
                type="button"
                role="tab"
                class="day-tab"
                :class="{ 'day-tab--active': tab.index === activeDay }"
                :style="{ '--day-color': tab.color }"
                :aria-selected="tab.index === activeDay"
                :aria-controls="`day-panel-${tab.index}`"
                :tabindex="tab.index === activeDay ? 0 : -1"
                @click="selectTab(tab.index)"
                @keydown="onTabKeydown($event, tab.index)"
              >
                <span class="day-tab__label mono">{{ tab.label }}</span>
                <span class="day-tab__date">{{ tab.date }}</span>
                <span v-if="tab.summary" class="day-tab__summary">{{ tab.summary }}</span>
              </button>
            </div>

            <section
              :id="`day-panel-${activeDay}`"
              class="day-panel"
              role="tabpanel"
              :aria-labelledby="`day-tab-${activeDay}`"
            >
              <div v-if="currentWeather" class="weather-bar" aria-label="当天天气参考">
                <span class="weather-bar__icon" :class="`weather-bar__icon--${currentWeatherIcon}`" aria-hidden="true">
                  <svg v-if="currentWeatherIcon === 'sun'" viewBox="0 0 28 28">
                    <circle cx="14" cy="14" r="5" />
                    <path d="M14 2.5v3M14 22.5v3M2.5 14h3M22.5 14h3M5.9 5.9l2.1 2.1M20 20l2.1 2.1M22.1 5.9 20 8M8 20l-2.1 2.1" />
                  </svg>
                  <svg v-else-if="currentWeatherIcon === 'rain' || currentWeatherIcon === 'storm'" viewBox="0 0 28 28">
                    <path d="M8 18.5h12a4 4 0 0 0 .2-8 6 6 0 0 0-11.4 1.5A3.3 3.3 0 0 0 8 18.5Z" />
                    <path d="m10 22-1 2M15 22l-1 2M20 22l-1 2" />
                  </svg>
                  <svg v-else-if="currentWeatherIcon === 'snow'" viewBox="0 0 28 28">
                    <path d="M8 17.5h12a4 4 0 0 0 .2-8 6 6 0 0 0-11.4 1.5A3.3 3.3 0 0 0 8 17.5Z" />
                    <path d="M9 22h.2M14 23h.2M19 22h.2" />
                  </svg>
                  <svg v-else viewBox="0 0 28 28">
                    <path d="M8 18.5h12a4 4 0 0 0 .2-8 6 6 0 0 0-11.4 1.5A3.3 3.3 0 0 0 8 18.5Z" />
                  </svg>
                </span>
                <span v-if="currentWeather.text" class="weather-bar__text">{{ currentWeather.text }}</span>
                <span v-if="weatherRange" class="weather-bar__item">{{ weatherRange }}</span>
                <span v-if="weatherRain" class="weather-bar__item">{{ weatherRain }}</span>
                <span v-if="currentWeather.sunrise || currentWeather.sunset" class="weather-bar__sun">
                  <span v-if="currentWeather.sunrise">日出 {{ currentWeather.sunrise }}</span>
                  <span v-if="currentWeather.sunset">日落 {{ currentWeather.sunset }}</span>
                </span>
              </div>

              <DayTimeline
                :days="days"
                :active-day="activeDay"
                :citations="citations"
                :editable="editable"
                :busy="editBusy"
                :locks="locks"
                :tickets="manualTickets"
                @open-citation="openCitation"
                @toggle-lock="handleToggleLock"
                @remove-spot="handleRemoveSpot"
                @move-spot="handleMoveSpot"
                @optimize-day="handleOptimizeDay"
                @open-add="openAddSheet"
                @set-ticket="handleSetTicket"
              />
            </section>
          </template>
          <p v-else class="empty-days">这版行程里没有具体的每日安排，可以先在下方告诉我你想调整的地方。</p>

          <div class="plan-extras">
            <BudgetCard
              v-if="result.budget"
              :budget="result.budget"
              :lodging-cost="manualLodging"
              :editable="editable"
              :busy="editBusy"
              :show-lodging="days.length > 1"
              @set-lodging="handleSetLodging"
            />

            <section v-if="lodgingSectionVisible" class="lodging-card" aria-labelledby="lodging-title">
              <div class="section-heading">
                <p class="eyebrow eyebrow--orange">住哪儿 · 住宿参考</p>
                <h2 id="lodging-title">晚上落脚的地方</h2>
                <p v-if="anchorHotelName" class="section-heading__note">
                  当前住宿锚点：<strong>{{ anchorHotelName }}</strong>（默认一家住全程，首日送到、中间往返、最后从酒店出发）。
                </p>
                <p v-else class="section-heading__note">
                  以下住宿只作参考，没有排进路线；在下面填自己的酒店，核实到坐标后会设为住宿锚点并重算首尾路线。
                </p>
              </div>
              <ul v-if="lodgings.length" class="lodging-list">
                <li
                  v-for="lodging in lodgings"
                  :key="`${lodging.poi_id || lodging.name}-${lodging.name}`"
                  class="lodging-item"
                  :class="{ 'lodging-item--anchor': anchorHotelName && lodging.name === anchorHotelName }"
                >
                  <div class="lodging-item__top">
                    <h3>
                      {{ lodging.name }}
                      <span v-if="anchorHotelName && lodging.name === anchorHotelName" class="lodging-item__badge">当前住宿</span>
                    </h3>
                    <span class="lodging-item__price">{{ lodging.price_range || '价格未核实' }}</span>
                  </div>
                  <p class="lodging-item__meta">
                    <span>{{ lodging.area || '区域未核实' }}</span>
                    <span aria-hidden="true">·</span>
                    <span>{{ lodging.address || '地址未核实' }}</span>
                  </p>
                  <button
                    v-for="entry in evidenceFor(lodging.evidence_ids)"
                    :key="entry.evId"
                    type="button"
                    class="evidence-chip"
                    :aria-label="`查看住宿出处 ${entry.number}`"
                    @click="openCitation(entry.evId)"
                  >
                    来源 [{{ entry.number }}]
                  </button>
                </li>
              </ul>

              <form v-if="editable" class="hotel-form" aria-label="填自己的酒店" @submit.prevent="submitHotel">
                <p class="hotel-form__title">住自己订的酒店？</p>
                <div class="hotel-form__row">
                  <input
                    v-model="hotelName"
                    class="hotel-form__input"
                    type="text"
                    maxlength="60"
                    placeholder="酒店名称（如：西湖国宾馆）"
                    :disabled="editBusy"
                    aria-label="自定义酒店名称"
                  />
                  <button
                    type="submit"
                    class="hotel-form__btn"
                    :disabled="editBusy || !hotelName.trim()"
                  >
                    {{ editBusy ? '处理中…' : '设为住宿' }}
                  </button>
                </div>
              </form>
            </section>

            <NotesPanel ref="notesRef" :result="result" class="result-notes" />
          </div>

          <div class="feedback-dock">
            <p class="feedback-dock__label">
              <span class="feedback-dock__dot" aria-hidden="true" />
              想调整？直接说
            </p>
            <MessageComposer
              ref="feedbackRef"
              v-model="trip.draft.value"
              variant="inline"
              :busy="trip.busy.value || trip.editing.value"
              placeholder="不满意？说一句让它重选（如：太赶了 / 不想去某地 / 换一批）"
              aria-label="提出修改意见"
              @submit="trip.send()"
            />
          </div>
        </div>
      </section>

      <p class="result-footnote">
        路线图为按日程顺序绘制的示意，不代表真实地理位置与道路；开放时间、票务与交通请在出发前复核。
      </p>
    </div>

    <ShareDialog
      v-if="shareOpen"
      :url="shareUrl"
      :title="titleParts.title"
      @close="shareOpen = false"
      @preview="previewShare"
    />

    <Transition name="toast">
      <div v-if="trip.editError.value" class="edit-toast" role="alert">
        <span class="edit-toast__text">{{ trip.editError.value }}</span>
        <button type="button" class="edit-toast__close" aria-label="关闭提示" @click="trip.clearEditError()">×</button>
      </div>
    </Transition>

    <ConfirmDialog
      v-if="confirmTarget"
      :title="`删除「${confirmTarget.name}」？`"
      message="删除后会按剩下景点的顺序重新连线、重算当天时间，不会自动补点，也不会重排其他天。"
      confirm-label="删除"
      danger
      :busy="editBusy"
      @confirm="confirmRemove"
      @close="confirmTarget = null"
    />

    <AddSpotSheet
      v-if="addSheetOpen && addTarget"
      :day="addTarget.day"
      :position-label="addPositionLabel"
      :candidates="addCandidates"
      :loading="addLoading"
      :error="addError"
      @close="closeAddSheet"
      @pick="pickCandidate"
    />
  </div>
</template>

<style scoped>
.result-view {
  background:
    radial-gradient(900px 520px at 94% 2%, rgba(210, 222, 248, 0.22), transparent 65%),
    radial-gradient(720px 480px at 2% 98%, rgba(214, 232, 250, 0.26), transparent 62%);
  min-height: calc(100vh - 72px);
  padding: 18px 0 34px;
}

.result-layout {
  width: min(1180px, calc(100% - 40px));
  margin: 0 auto;
}

.result-card {
  display: grid;
  grid-template-columns: minmax(0, 0.94fr) minmax(0, 1.06fr);
  align-items: stretch;
  overflow: clip;
  border: 1px solid rgba(255, 255, 255, 0.95);
  border-radius: 26px;
  background: #fff;
  box-shadow: 0 34px 70px -46px rgba(26, 35, 48, 0.42), 0 2px 8px rgba(26, 35, 48, 0.04);
}

.map-panel {
  position: relative;
  min-width: 0;
  background: #E9EDF4;
}

.map-panel__sticky {
  height: 100%;
}

.plan-panel {
  position: relative;
  min-width: 0;
  padding: 24px 30px 26px;
  background: linear-gradient(180deg, #fff 0%, #fafbfd 46%, #f5f6fa 100%);
}

.plan-head__bar {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.plan-head__eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 3px 0 0;
  padding: 7px 12px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: #fff;
  color: var(--ink-2);
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.3;
  letter-spacing: 0;
}

.plan-head__eyebrow::before {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--teal);
  box-shadow: 0 0 0 3px rgba(74, 110, 210, 0.14);
  content: '';
}

.plan-head__actions {
  display: flex;
  align-items: center;
  flex-shrink: 0;
  gap: 8px;
}

.text-btn,
.share-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 34px;
  padding: 0 14px;
  border-radius: 999px;
  font-family: inherit;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
  transition: background 0.18s ease, border-color 0.18s ease, transform 0.18s ease, box-shadow 0.18s ease;
}

.text-btn {
  color: var(--ink-2);
  background: #fff;
  border: 1px solid var(--line);
  box-shadow: var(--shadow-soft);
}

.share-btn {
  color: #fff;
  background: linear-gradient(135deg, #7592e3, #3a59ae);
  border: 1px solid transparent;
  box-shadow: 0 14px 24px -14px rgba(74, 110, 210, 0.85), inset 0 1px 0 rgba(255, 255, 255, 0.28);
}

.share-btn svg {
  width: 14px;
  height: 14px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.5;
  stroke-linecap: round;
}

.text-btn:hover {
  border-color: var(--line);
  background: #fff;
  transform: translateY(-1px);
  box-shadow: var(--shadow-float);
}

.share-btn:hover {
  background: linear-gradient(135deg, #6a87dd, #33509f);
  transform: translateY(-2px);
}

.text-btn:focus-visible,
.share-btn:focus-visible,
.day-tab:focus-visible,
.evidence-chip:focus-visible {
  outline: 2px solid var(--teal);
  outline-offset: 3px;
}

.plan-head__title {
  margin: 14px 0 14px;
  color: var(--ink);
  font-size: clamp(27px, 2.6vw, 32px);
  font-weight: 800;
  line-height: 1.24;
  letter-spacing: -0.022em;
}

.meta-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.meta-strip__item {
  padding: 6px 12px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: #fff;
  color: #3f4d65;
  font-size: 11.5px;
  line-height: 1.35;
}

.meta-strip__item--budget {
  color: #3E4F8D;
  background: #EEF1F9;
  border-color: #D4DBED;
}

.reply-bubble {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-top: 18px;
  padding: 15px 16px;
  border: 1px solid #e2e8f8;
  border-radius: 18px;
  background: linear-gradient(180deg, #f4f6fc, #f2f5fc);
}

.reply-bubble__avatar {
  display: grid;
  place-items: center;
  flex: 0 0 28px;
  width: 28px;
  height: 28px;
  border-radius: 9px;
  background: transparent;
}

.reply-bubble__avatar :deep(svg) {
  width: 28px;
  height: 28px;
  filter: drop-shadow(0 6px 10px rgba(58, 89, 174, 0.45));
}

.reply-bubble__body {
  min-width: 0;
}

.reply-bubble__name {
  display: block;
  margin-bottom: 4px;
  color: var(--teal-deep);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.02em;
}

.reply-bubble__text {
  margin: 0;
  color: #3f4e68;
  font-size: 12.5px;
  line-height: 1.78;
  white-space: pre-line;
  overflow-wrap: anywhere;
}

.notice-bar {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  margin: 12px 0 0;
  padding: 10px 12px;
  border: 1px solid #CDE4F5;
  border-radius: 12px;
  background: #F1F8FE;
  color: #35617F;
  font-size: 12px;
  line-height: 1.65;
}

.notice-bar svg,
.warning-card svg {
  flex: 0 0 16px;
  width: 16px;
  height: 16px;
  margin-top: 2px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.warning-card {
  margin-top: 10px;
  padding: 13px 15px;
  border-radius: 16px;
  font-size: 12px;
  line-height: 1.65;
}

.warning-card {
  border: 1px solid #F1E4C4;
  background: #FBF5E6;
  color: #7C5C16;
}

.warning-card__title {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin: 0;
  font-size: 12px;
  font-weight: 700;
}

.warning-card__list {
  margin: 5px 0 0;
  padding-left: 21px;
}

.warning-card__list li {
  margin: 2px 0;
  overflow-wrap: anywhere;
}

.day-tabs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 18px;
}

.day-tab {
  position: relative;
  display: block;
  min-width: 0;
  padding: 11px 14px;
  border: 1px solid var(--line-2);
  border-radius: 16px;
  background: rgba(246, 248, 250, 0.7);
  color: var(--ink-2);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.day-tab:hover {
  background: #fff;
  border-color: var(--line);
  box-shadow: var(--shadow-soft);
  transform: translateY(-2px);
}

.day-tab--active {
  color: var(--ink);
  background: #fff;
  border-color: var(--day-color);
  box-shadow: 0 0 0 1px var(--day-color), 0 14px 26px -20px color-mix(in srgb, var(--day-color) 60%, transparent);
}

.day-tab__label {
  display: block;
  margin-bottom: 5px;
  color: var(--day-color);
  font-size: 9.5px;
  font-weight: 700;
  line-height: 1;
  letter-spacing: 0.12em;
}

.day-tab:not(.day-tab--active) .day-tab__label {
  color: var(--muted);
}

.day-tab--active .day-tab__label {
  color: var(--day-color);
}

.day-tab__date {
  display: block;
  font-size: 12.5px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--ink);
}

.day-tab:not(.day-tab--active) .day-tab__date {
  color: var(--ink-2);
}

.day-tab__summary {
  display: block;
  margin-top: 3px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 10.5px;
  line-height: 1.45;
}

.day-panel {
  animation: day-in 0.22s ease both;
}

@keyframes day-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.weather-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  margin-top: 12px;
  padding: 10px 14px;
  border: 1px solid #dcedfa;
  border-radius: 14px;
  background: var(--ocean-soft);
  color: #2d5c86;
  font-size: 11.5px;
  line-height: 1.5;
}

.weather-bar__icon {
  display: inline-flex;
  color: #CF9B41;
}

.weather-bar__icon--rain,
.weather-bar__icon--storm,
.weather-bar__icon--unknown {
  color: #6B9AB9;
}

.weather-bar__icon--snow {
  color: #78A9C9;
}

.weather-bar__icon svg {
  width: 20px;
  height: 20px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.weather-bar__text {
  color: #2E4E63;
  font-weight: 700;
}

.weather-bar__sun {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 0 10px;
  margin-left: auto;
  color: #718898;
  font-size: 10.5px;
}

.empty-days {
  margin: 20px 0 0;
  padding: 18px;
  border: 1px dashed var(--line-strong);
  border-radius: 16px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
  text-align: center;
}

.plan-extras {
  padding-bottom: 8px;
}

.section-heading {
  margin-bottom: 12px;
}

.section-heading .eyebrow {
  margin: 0 0 4px;
  font-size: 10.5px;
}

.section-heading h2 {
  margin: 0;
  color: var(--ink);
  font-size: 21px;
  font-weight: 800;
  letter-spacing: -0.015em;
}

.section-heading__note {
  margin: 5px 0 0;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.65;
}

.lodging-card {
  margin-top: 24px;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
}

.lodging-list {
  display: grid;
  gap: 9px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.lodging-item {
  padding: 12px 15px;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(26, 35, 48, 0.03);
  transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
}

.lodging-item:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-soft);
}

.lodging-item__top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.lodging-item--anchor {
  border-color: var(--teal);
  background: #fff;
  box-shadow: 0 0 0 1px var(--teal), 0 12px 24px -18px rgba(74, 110, 210, 0.4);
}

.lodging-item__badge {
  display: inline-flex;
  align-items: center;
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

.lodging-item h3 {
  margin: 0;
  color: var(--ink);
  font-size: 13px;
  font-weight: 800;
  line-height: 1.45;
}

.lodging-item__price {
  flex-shrink: 0;
  color: #465793;
  font-family: var(--font-mono);
  font-size: 11px;
}

.lodging-item__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 7px;
  margin: 5px 0 0;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.55;
}

.evidence-chip {
  margin: 8px 6px 0 0;
  padding: 2px 8px;
  border: 1px solid #eedfb9;
  border-radius: 999px;
  background: #fbf1dc;
  color: #8a6417;
  font-family: inherit;
  font-size: 10.5px;
  line-height: 1.55;
  cursor: pointer;
}

/* ---------- P6 自定义酒店表单 ---------- */
.hotel-form {
  margin-top: 12px;
  padding: 12px 13px 12px;
  border: 1px dashed #C8CFE1;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.66);
}

.hotel-form__title {
  margin: 0 0 8px;
  color: #424F7E;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.5;
}

.hotel-form__row {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.hotel-form__input {
  flex: 1 1 190px;
  min-width: 0;
  height: 36px;
  padding: 0 11px;
  border: 1px solid #E6DFD4;
  border-radius: 10px;
  background: #fff;
  color: var(--ink);
  font-family: inherit;
  font-size: 12.5px;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}

.hotel-form__input::placeholder {
  color: var(--faint, #A3AAB4);
}

.hotel-form__input:focus {
  outline: none;
  border-color: var(--teal);
  box-shadow: 0 0 0 3px rgba(74, 110, 210, 0.14);
}

.hotel-form__input:disabled {
  opacity: 0.6;
}

.hotel-form__input--price {
  flex: 0 1 112px;
}

.hotel-form__btn {
  flex: 0 0 auto;
  min-height: 36px;
  padding: 0 15px;
  border: 1px solid var(--teal);
  border-radius: 999px;
  background: var(--teal);
  color: #fff;
  font-family: inherit;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  transition: background 0.16s ease, border-color 0.16s ease, opacity 0.16s ease;
}

.hotel-form__btn:hover:not(:disabled) {
  background: var(--teal-deep);
  border-color: var(--teal-deep);
}

.hotel-form__btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.hotel-form__btn:focus-visible {
  outline: 2px solid var(--teal);
  outline-offset: 2px;
}

/* ---------- P6 编辑提示条 ---------- */
.edit-toast {
  position: fixed;
  left: 50%;
  bottom: calc(26px + env(safe-area-inset-bottom, 0px));
  z-index: 60;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: min(440px, calc(100vw - 32px));
  padding: 11px 12px 11px 14px;
  border: 1px solid #F1E4C4;
  border-radius: 14px;
  background: #FBF5E6;
  color: #7C5C16;
  font-size: 12.5px;
  line-height: 1.65;
  box-shadow: 0 18px 42px -24px rgba(26, 35, 48, 0.5);
  transform: translateX(-50%);
}

.edit-toast__text {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}

.edit-toast__close {
  flex: 0 0 auto;
  width: 22px;
  height: 22px;
  margin-top: -1px;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: #8A6417;
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
}

.edit-toast__close:hover {
  background: rgba(26, 35, 48, 0.1);
}

.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translate(-50%, 8px);
}

.result-notes {
  margin-top: 16px;
}

.feedback-dock {
  z-index: 5;
  margin: 12px -10px 0;
  padding: 10px 10px calc(10px + env(safe-area-inset-bottom, 0px));
}

.feedback-dock__label {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0 3px 7px;
  color: #6E7387;
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.02em;
}

.feedback-dock__dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--teal);
}

.result-footnote {
  margin: 14px 4px 0;
  color: #8E8A84;
  font-size: 10.5px;
  line-height: 1.65;
  text-align: center;
}

@media (min-width: 921px) {
  /*
   * 路线图跟随视口滚动，但不参与右栏高度撑开：外层地图列仍铺满整行，
   * 这样长行程滚动到预算和住宿时，地图不会被裁切或滚出视野。
   */
  .map-panel__sticky {
    position: sticky;
    top: 16px;
    height: clamp(560px, calc(100vh - 32px), 880px);
  }
}

@media (max-width: 1040px) {
  .result-layout {
    width: min(1180px, calc(100% - 28px));
  }

  .plan-panel {
    padding: 24px 22px 0;
  }

  .plan-head__bar {
    flex-wrap: wrap;
  }
}

@media (max-width: 920px) {
  .result-view {
    padding-top: 12px;
  }

  .result-layout {
    width: 100%;
  }

  .result-card {
    display: block;
    overflow: visible;
    border: 0;
    border-radius: 0;
    background: transparent;
    box-shadow: none;
  }

  .map-panel {
    height: clamp(210px, 30vh, 270px);
    overflow: hidden;
    border: 0;
    border-radius: 20px 20px 0 0;
  }

  .map-panel :deep(.itinerary-map) {
    height: 100%;
    min-height: 0;
  }

  .plan-panel {
    z-index: 2;
    margin-top: -16px;
    padding: 18px 18px 0;
    border: 0;
    border-radius: 20px 20px 0 0;
    box-shadow: 0 -12px 26px -22px rgba(26, 35, 48, 0.25);
  }

  .day-tabs {
    scroll-snap-type: x proximity;
  }

  .day-tab {
    scroll-snap-align: start;
  }

  /*
   * 手机上右栏是一张长纸，反馈输入贴住视口底部才不用每次都滚到页尾。
   * 用不透明底色盖住经过卡片的内容，避免旧渐变方案在输入框上方露字。
   */
  .feedback-dock {
    position: sticky;
    bottom: 0;
    margin: 14px -20px 0;
    padding: 9px 20px calc(10px + env(safe-area-inset-bottom, 0px));
    border-top: 1px solid rgba(32, 36, 43, 0.07);
    background: #FAFBFD;
    box-shadow: 0 -14px 24px -20px rgba(32, 36, 43, 0.35);
  }

  .result-footnote {
    padding: 0 20px;
  }

  .edit-toast {
    bottom: calc(100px + env(safe-area-inset-bottom, 0px));
  }
}

@media (max-width: 560px) {
  .result-view {
    padding-top: 0;
    padding-bottom: 0;
  }

  .plan-panel {
    padding: 16px 16px 0;
  }

  .plan-head__bar {
    flex-wrap: nowrap;
    align-items: center;
    gap: 8px;
  }

  .plan-head__eyebrow {
    flex: 1 1 auto;
    width: auto;
    min-width: 0;
    margin-top: 0;
    padding: 6px 10px;
    font-size: 11px;
    white-space: nowrap;
  }

  .plan-head__actions {
    flex: 0 0 auto;
    width: auto;
    justify-content: flex-end;
  }

  /* 手机上「再排一版」顶栏已有入口，这里只留分享，避免一排大按钮 */
  .plan-head__actions .text-btn {
    display: none;
  }

  .share-btn {
    min-height: 34px;
    padding: 0 13px;
    font-size: 12px;
  }

  .plan-head__title {
    margin: 12px 0 10px;
    font-size: 25px;
  }

  .meta-strip {
    gap: 6px;
  }

  .meta-strip__item {
    padding: 5px 10px;
    font-size: 11px;
  }

  .reply-bubble {
    margin-top: 12px;
    padding: 12px;
    border-radius: 14px;
  }

  .reply-bubble__text {
    font-size: 12.5px;
  }

  /* 手机上的按天切换改回单行横滑，省掉两行卡片占的纵向空间 */
  .day-tabs {
    display: flex;
    gap: 8px;
    margin: 14px -16px 0;
    padding: 2px 16px 6px;
    overflow-x: auto;
    scrollbar-width: none;
  }

  .day-tabs::-webkit-scrollbar {
    display: none;
  }

  .day-tab {
    flex: 0 0 138px;
    padding: 10px 12px;
  }

  .weather-bar {
    margin-top: 8px;
    padding: 9px 12px;
    gap: 4px 8px;
  }

  .weather-bar__sun {
    display: none;
  }

  .feedback-dock {
    margin-right: -16px;
    margin-left: -16px;
    padding: 8px 16px calc(10px + env(safe-area-inset-bottom, 0px));
  }

  .feedback-dock__label {
    display: none;
  }

  .result-footnote {
    padding: 0 16px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .text-btn,
  .share-btn,
  .day-tab,
  .hotel-form__btn {
    transition: none;
  }

  .day-panel {
    animation: none;
  }

  .toast-enter-active,
  .toast-leave-active {
    transition: none;
  }
}
</style>
