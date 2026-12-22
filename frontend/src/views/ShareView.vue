<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import BrandMark from '@/components/BrandMark.vue'
import DayTimeline from '@/components/DayTimeline.vue'
import ItineraryMap, { type MapViewMode } from '@/components/ItineraryMap.vue'
import {
  formatDateSpan,
  formatWeekday,
  partyLabel,
} from '@/domain/format'
import { isSpotHead } from '@/domain/itinerary'
import { buildShareSnapshot } from '@/services/share'
import { ApiError } from '@/services/http'
import { readShareSnapshot, saveShareSnapshot } from '@/services/storage'
import { tripApi } from '@/services/tripApi'
import type { ItineraryDay, ShareResult, Weather } from '@/types/api'

type ShareState = 'loading' | 'ready' | 'unavailable' | 'error'

const THREAD_ID = /^[A-Za-z0-9_-]{8,80}$/
// 路由表已用 props: true 注入，和 /s/:threadId 保持同一份参数来源。
const props = defineProps<{ threadId: string }>()
const router = useRouter()

const state = ref<ShareState>('loading')
const data = ref<ShareResult | null>(null)
const title = ref('')
const errorDetail = ref('')
const activeDay = ref(0)
const mapMode = ref<MapViewMode>('fallback')
let requestSeq = 0

const days = computed<ItineraryDay[]>(() => data.value?.itinerary?.days ?? [])
const constraints = computed(() => data.value?.constraints ?? {})
const activeIndex = computed(() => Math.min(Math.max(activeDay.value, 0), Math.max(days.value.length - 1, 0)))
const currentDay = computed<ItineraryDay | null>(() => days.value[activeIndex.value] ?? null)
const currentWeather = computed<Weather | null>(() => {
  const date = currentDay.value?.date
  return date ? (data.value?.weather?.[date] ?? null) : null
})
const titleText = computed(() => {
  if (title.value) return title.value
  const city = constraints.value.city?.trim()
  const total = constraints.value.days ?? days.value.length
  if (city && total) return `${city} · ${total}天行程`
  return city || (total ? `${total}天行程` : '分享的行程')
})
const dateLabel = computed(() => {
  const first = days.value[0]?.date ?? constraints.value.start_date
  const last = days.value[days.value.length - 1]?.date
  return formatDateSpan(first, last)
})
const party = computed(() => partyLabel(constraints.value.party))
const totalSpots = computed(() => {
  const backendTotal = data.value?.itinerary?.totals?.spot_count
  if (backendTotal != null) return backendTotal
  return days.value.reduce((sum, day) => sum + (day.items ?? []).filter(isSpotHead).length, 0)
})
const weatherTemps = computed(() => {
  const weather = currentWeather.value
  if (!weather) return ''
  if (weather.temp_min == null && weather.temp_max == null) return ''
  if (weather.temp_min == null) return `${weather.temp_max}°C`
  if (weather.temp_max == null) return `${weather.temp_min}°C`
  return `${weather.temp_min}–${weather.temp_max}°C`
})
const weatherSun = computed(() => {
  const weather = currentWeather.value
  const parts = [
    weather?.sunrise ? `日出 ${weather.sunrise}` : '',
    weather?.sunset ? `日落 ${weather.sunset}` : '',
  ].filter(Boolean)
  return parts.join(' · ')
})

function daySpotCount(day: ItineraryDay): number {
  return (day.items ?? []).filter(isSpotHead).length
}

function selectDay(index: number): void {
  if (index < 0 || index >= days.value.length) return
  activeDay.value = index
}

function selectStop(payload: { dayIndex: number; itemIndex: number }): void {
  selectDay(payload.dayIndex)
  void nextTick(() => {
    const target = document.getElementById(`stop-${payload.dayIndex}-${payload.itemIndex}`)
    target?.scrollIntoView({
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
      block: 'nearest',
    })
  })
}

function applySnapshot(snapshot: { title: string; data: ShareResult }): void {
  data.value = snapshot.data
  title.value = snapshot.title
  activeDay.value = 0
  mapMode.value = 'fallback'
  state.value = 'ready'
}

async function load(rawId: unknown): Promise<void> {
  const seq = ++requestSeq
  const threadId = typeof rawId === 'string' ? rawId : ''
  data.value = null
  title.value = ''
  errorDetail.value = ''
  activeDay.value = 0
  mapMode.value = 'fallback'
  if (!THREAD_ID.test(threadId)) {
    state.value = 'unavailable'
    return
  }
  state.value = 'loading'
  // 同源缓存已经是公开白名单，先展示可少等一次网络；换设备、无痕窗口再回退到后端。
  const cached = readShareSnapshot(threadId)
  if (cached) {
    applySnapshot(cached)
    return
  }
  try {
    const thread = await tripApi.getThread(threadId)
    if (seq !== requestSeq) return
    const latest = thread.latest
    if (latest?.status === 'done' && latest.result) {
      const snapshot = buildShareSnapshot(threadId, latest.result)
      saveShareSnapshot(snapshot)
      applySnapshot(snapshot)
      return
    }
    state.value = 'unavailable'
  } catch (error) {
    if (seq !== requestSeq) return
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) {
      state.value = 'unavailable'
      return
    }
    state.value = 'error'
    errorDetail.value = error instanceof ApiError ? error.message : ''
  }
}

function reload(): void {
  void load(props.threadId)
}

function startMine(): void {
  requestSeq += 1
  router.push({ name: 'home' })
}

onMounted(() => {
  void load(props.threadId)
})
watch(() => props.threadId, (id) => {
  void load(id)
})
onBeforeUnmount(() => {
  requestSeq += 1
})
</script>

<template>
  <div class="share-page">
    <nav class="share-nav" aria-label="分享页导航">
      <button type="button" class="share-nav__brand" aria-label="拾程首页，排一版我自己的行程" @click="startMine">
        <BrandMark class="share-nav__mark" />
        <span class="share-nav__name">拾程</span>
        <span class="share-nav__latin">TRIPICK</span>
      </button>
      <button type="button" class="share-nav__action" @click="startMine">我也要排一版 <span aria-hidden="true">→</span></button>
    </nav>

    <main class="share-main">
      <section v-if="state === 'loading'" class="share-state" role="status" aria-live="polite">
        <span class="share-state__spinner" aria-hidden="true"></span>
        <p>正在打开这份行程…</p>
      </section>

      <section v-else-if="state === 'unavailable' || state === 'error'" class="share-state" role="alert">
        <span class="share-state__glyph" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none"><path d="M7 3.8h7.6L19 8.2V20a.8.8 0 0 1-.8.8H8.2a.8.8 0 0 1-.8-.8V4.6a.8.8 0 0 1 .8-.8Z" stroke="currentColor" stroke-width="1.5" /><path d="M10 13h5M10 16h3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
        </span>
        <p class="eyebrow">分享的行程</p>
        <h1>{{ state === 'unavailable' ? '这份行程暂时打不开' : '网络开小差了' }}</h1>
        <p class="share-state__copy">
          {{ state === 'unavailable'
            ? '可能是链接不完整，或者这份行程还没排好。你可以自己排一版新的。'
            : '暂时连接不上行程服务，请稍后再试一次。' }}
        </p>
        <p v-if="state === 'error' && errorDetail" class="share-state__detail">{{ errorDetail }}</p>
        <div class="share-state__actions">
          <button v-if="state === 'error'" type="button" class="share-button share-button--primary" @click="reload">再试一次</button>
          <button type="button" class="share-button" :class="{ 'share-button--primary': state === 'unavailable' }" @click="startMine">用我的想法排一版</button>
        </div>
      </section>

      <article v-else-if="data" class="share-sheet">
        <header class="share-hero">
          <div class="share-hero__map">
            <ItineraryMap
              :days="days"
              :active-day="activeIndex"
              :city="constraints.city"
              :map="data.itinerary?.map ?? null"
              map-id="share-map"
              :show-footnote="false"
              @select-day="selectDay"
              @select-stop="selectStop"
              @mode-change="mapMode = $event"
            />
            <div v-if="mapMode !== 'real'" class="share-hero__map-tag">
              <span class="share-hero__dot" aria-hidden="true"></span>
              <div>
                <strong>{{ constraints.city || '行程' }} · 路线示意</strong>
                <small>按日程顺序排列，不是实际地理位置</small>
              </div>
            </div>
          </div>

          <div class="share-hero__intro">
            <p class="eyebrow">朋友分享的行程</p>
            <h1 id="share-title">{{ titleText }}</h1>
            <p class="share-hero__lead">
              每天的路线、停留时间和路上花多久，都在这份行程里。照着走，或者按自己的节奏改一改。
            </p>
            <ul class="share-meta" aria-label="行程概况">
              <li v-if="dateLabel">{{ dateLabel }}</li>
              <li>{{ days.length }} 天</li>
              <li>{{ totalSpots }} 个地点</li>
              <li v-if="party">{{ party }}</li>
            </ul>
            <div class="share-hero__note">
              <span class="share-hero__note-mark" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none"><path d="M12 21s6.5-5.2 6.5-10.5a6.5 6.5 0 1 0-13 0C5.5 15.8 12 21 12 21Z" stroke="currentColor" stroke-width="1.6" /><circle cx="12" cy="10.4" r="2.2" stroke="currentColor" stroke-width="1.6" /></svg>
              </span>
              <p>先选一天看看安排；地图上的号码和时间轴一一对应，点一下就能跳过去。</p>
            </div>
          </div>
        </header>

        <section class="share-plan" aria-labelledby="share-plan-title">
          <div class="share-plan__head">
            <div>
              <p class="eyebrow">Daily plan</p>
              <h2 id="share-plan-title">每天的安排</h2>
            </div>
            <p class="share-plan__hint">每天先去哪、待多久，一眼看清。</p>
          </div>

          <div class="share-tabs" role="tablist" aria-label="选择要看的日程">
            <button
              v-for="(day, index) in days"
              :id="`share-tab-${index}`"
              :key="`day-${day.day ?? index}-${index}`"
              type="button"
              role="tab"
              class="share-tab"
              :class="{ 'is-active': activeIndex === index }"
              :aria-selected="activeIndex === index"
              :aria-controls="`share-day-${index}`"
              @click="selectDay(index)"
            >
              <span class="share-tab__day">DAY {{ day.day ?? index + 1 }}</span>
              <span class="share-tab__meta">{{ formatWeekday(day.date) || `${daySpotCount(day)} 个地点` }}<template v-if="formatWeekday(day.date)"> · {{ daySpotCount(day) }} 站</template></span>
            </button>
          </div>

          <div v-if="currentWeather" class="share-weather" role="group" aria-label="当天天气">
            <span class="share-weather__icon" aria-hidden="true">
              <svg v-if="/雨|阵雨|雷/.test(currentWeather.text ?? '')" viewBox="0 0 24 24" fill="none"><path d="M7 15.5h9.5a3.5 3.5 0 0 0 .3-7 5 5 0 0 0-9.6 1.2A3 3 0 0 0 7 15.5Z" stroke="currentColor" stroke-width="1.6" /><path d="m9 18.5-1 2M13 18.5l-1 2M17 18.5l-1 2" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" /></svg>
              <svg v-else viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="4.2" stroke="currentColor" stroke-width="1.6" /><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" /></svg>
            </span>
            <span class="share-weather__main">
              <strong>{{ currentWeather.text || '天气' }}</strong>
              <span v-if="weatherTemps">{{ weatherTemps }}</span>
              <span v-if="currentWeather.rain_prob != null">降水 {{ currentWeather.rain_prob }}%</span>
            </span>
            <span v-if="weatherSun" class="share-weather__sun">{{ weatherSun }}</span>
          </div>

          <div :id="`share-day-${activeIndex}`" class="share-timeline" role="tabpanel" :aria-labelledby="`share-tab-${activeIndex}`">
            <DayTimeline :days="days" :active-day="activeIndex" public-mode />
          </div>

          <p v-if="mapMode === 'real'" class="share-footnote">
            <span aria-hidden="true">＊</span>
            地图点位与连线来自腾讯地图，按本次日程顺序显示。开放时间、票价与交通请在出发前再核对。
          </p>
          <p v-else class="share-footnote">
            <span aria-hidden="true">＊</span>
            圆点和连线只表达日程先后，不是真实地图定位。开放时间、票价与交通请在出发前再核对。
          </p>
        </section>

        <footer class="share-footer">
          <div class="share-footer__cta">
            <div>
              <p class="eyebrow">Your turn</p>
              <h2>也想按自己的节奏来一版？</h2>
              <p>说一句想去哪儿、玩几天、预算多少就行。顺序和花销交给拾程排。</p>
            </div>
            <button type="button" class="share-button share-button--primary" @click="startMine">用我的想法排一版 <span aria-hidden="true">→</span></button>
          </div>
          <div class="share-footer__fine">
            <span>拾程 · 分享的行程</span>
            <span>只展示安排与天气，不含预算、住宿推荐和聊天记录。</span>
          </div>
        </footer>
      </article>
    </main>
  </div>
</template>

<style scoped>
.share-page {
  min-height: 100vh;
  padding-bottom: 36px;
  background:
    radial-gradient(circle at 8% 4%, rgba(255, 122, 69, 0.08), transparent 28rem),
    radial-gradient(circle at 94% 12%, rgba(124, 176, 255, 0.09), transparent 26rem),
    var(--paper);
  color: var(--ink);
}

.share-nav {
  width: min(1120px, calc(100% - 48px));
  height: 76px;
  margin: 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.share-nav__brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 4px;
  border: 0;
  border-radius: 12px;
  background: transparent;
  color: var(--ink);
  cursor: pointer;
}

.share-nav__mark {
  width: 38px;
  height: 38px;
  flex: none;
}

.share-nav__name {
  font-size: 20px;
  font-weight: 800;
  letter-spacing: 0.04em;
}

.share-nav__latin {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.28em;
  color: var(--muted);
}

.share-nav__action {
  min-height: 40px;
  padding: 0 18px;
  border: 1px solid var(--line);
  border-radius: var(--radius-pill);
  background: var(--card);
  color: var(--ink-2);
  font-size: 13px;
  font-weight: 650;
  cursor: pointer;
  box-shadow: var(--shadow-soft);
}

.share-main {
  width: min(1120px, calc(100% - 48px));
  margin: 0 auto;
}

.share-sheet {
  overflow: clip;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 26px;
  box-shadow: var(--shadow-card);
}

.share-hero {
  display: grid;
  grid-template-columns: minmax(0, 1.06fr) minmax(0, 0.94fr);
  min-height: 430px;
  border-bottom: 1px solid var(--line);
}

.share-hero__map {
  position: relative;
  min-height: 430px;
  overflow: hidden;
  background: #edf2f7;
  border-right: 1px solid var(--line);
}

.share-hero__map :deep(.itinerary-map) {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  min-height: 0;
}

.share-hero__map-tag {
  position: absolute;
  top: 22px;
  left: 22px;
  z-index: 3;
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 11px 14px;
  border: 1px solid rgba(255, 255, 255, 0.9);
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.92);
  box-shadow: var(--shadow-soft);
  backdrop-filter: blur(8px);
}

.share-hero__dot {
  width: 7px;
  height: 7px;
  margin-top: 5px;
  border-radius: 50%;
  background: var(--orange);
  flex: none;
}

.share-hero__map-tag strong {
  display: block;
  font-size: 12px;
  font-weight: 750;
  line-height: 1.45;
}

.share-hero__map-tag small {
  display: block;
  margin-top: 2px;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.5;
}

.share-hero__intro {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 42px 42px 38px;
  background:
    radial-gradient(circle at 92% 4%, rgba(255, 122, 69, 0.09), transparent 15rem),
    linear-gradient(180deg, #fffdfb, #fff);
}

.eyebrow {
  margin: 0;
  color: var(--orange-deep);
  font-size: 11px;
  font-weight: 750;
  letter-spacing: 0.16em;
  text-transform: uppercase;
}

.share-hero h1 {
  margin: 10px 0 12px;
  font-size: clamp(30px, 3.2vw, 42px);
  line-height: 1.18;
  letter-spacing: -0.03em;
  font-weight: 850;
}

.share-hero__lead {
  margin: 0;
  max-width: 34em;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.8;
}

.share-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 20px 0 0;
  padding: 0;
  list-style: none;
}

.share-meta li {
  padding: 7px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-pill);
  background: #fbfcfd;
  color: var(--ink-2);
  font-size: 12px;
  line-height: 1.25;
}

.share-hero__note {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-top: 24px;
  padding-top: 18px;
  border-top: 1px solid var(--line-2);
  color: var(--ink-2);
  font-size: 12.5px;
  line-height: 1.75;
}

.share-hero__note p {
  margin: 0;
}

.share-hero__note-mark {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  flex: none;
  border-radius: 9px;
  background: var(--orange-soft);
  color: var(--orange-deep);
}

.share-hero__note-mark svg {
  width: 16px;
  height: 16px;
}

.share-plan {
  padding: 30px 46px 26px;
}

.share-plan__head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 18px;
}

.share-plan__head h2,
.share-footer__cta h2 {
  margin: 5px 0 0;
  font-size: 22px;
  font-weight: 800;
  letter-spacing: -0.02em;
}

.share-plan__hint {
  margin: 0 0 3px;
  color: var(--muted);
  font-size: 12.5px;
}

.share-tabs {
  display: flex;
  gap: 10px;
  overflow-x: auto;
  padding: 2px 2px 10px;
  scrollbar-width: thin;
}

.share-tab {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  min-width: 170px;
  flex: 1 0 170px;
  padding: 11px 16px;
  border: 1px solid var(--line);
  border-radius: 13px;
  background: #fbfcfd;
  color: var(--ink-2);
  text-align: left;
  cursor: pointer;
  transition: border-color 0.18s ease, background 0.18s ease, color 0.18s ease;
}

.share-tab:hover {
  border-color: var(--line-strong);
}

.share-tab.is-active {
  border-color: var(--ink);
  background: var(--card);
  color: var(--ink);
  box-shadow: 0 8px 18px -16px rgba(31, 41, 55, 0.5);
}

.share-tab__day {
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.12em;
}

.share-tab__meta {
  color: var(--muted);
  font-size: 11.5px;
}

.share-weather {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 9px 12px;
  margin-top: 4px;
  padding: 11px 15px;
  border: 1px solid #dcebf8;
  border-radius: 13px;
  background: #f3f9ff;
  color: var(--ink-2);
  font-size: 12px;
}

.share-weather__icon {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  flex: none;
  border-radius: 8px;
  background: rgba(63, 169, 245, 0.14);
  color: var(--blue-ink);
}

.share-weather__icon svg {
  width: 17px;
  height: 17px;
}

.share-weather__main {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 9px;
}

.share-weather__main strong {
  color: var(--ink);
  font-size: 13px;
}

.share-weather__sun {
  margin-left: auto;
  color: var(--muted);
}

.share-timeline {
  margin-top: 14px;
}

.share-footnote {
  margin: 14px 0 0;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.7;
}

.share-footnote span {
  margin-right: 4px;
  color: var(--orange-deep);
}

.share-footer {
  padding: 0 46px 24px;
}

.share-footer__cta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 24px 26px;
  border: 1px solid #ffe1d0;
  border-radius: 18px;
  background:
    radial-gradient(circle at 94% 10%, rgba(255, 122, 69, 0.15), transparent 12rem),
    var(--paper-warm);
}

.share-footer__cta :deep(.eyebrow),
.share-footer__cta .eyebrow {
  color: var(--orange-ink);
}

.share-footer__cta p:not(.eyebrow) {
  margin: 8px 0 0;
  max-width: 34em;
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.7;
}

.share-footer__fine {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px 18px;
  margin-top: 18px;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.6;
}

.share-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 44px;
  flex: none;
  padding: 0 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius-pill);
  background: var(--card);
  color: var(--ink);
  font-family: inherit;
  font-size: 13px;
  font-weight: 700;
  white-space: nowrap;
  cursor: pointer;
  transition: transform 0.18s ease, box-shadow 0.18s ease, background 0.18s ease;
}

.share-button:hover {
  transform: translateY(-1px);
}

.share-button--primary {
  border-color: var(--orange);
  background: var(--orange);
  color: #fff;
  box-shadow: 0 12px 24px -14px rgba(255, 122, 69, 0.8);
}

.share-button--primary:hover {
  background: var(--orange-deep);
}

.share-nav :focus-visible,
.share-button:focus-visible,
.share-tab:focus-visible,
.share-plan button:focus-visible {
  outline: 3px solid rgba(255, 122, 69, 0.32);
  outline-offset: 3px;
}

.share-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 430px;
  padding: 54px 24px;
  border: 1px solid var(--line);
  border-radius: 26px;
  background: var(--card);
  text-align: center;
  box-shadow: var(--shadow-card);
}

.share-state__spinner {
  width: 30px;
  height: 30px;
  margin-bottom: 16px;
  border: 3px solid var(--orange-soft);
  border-top-color: var(--orange);
  border-radius: 50%;
  animation: share-spin 0.8s linear infinite;
}

.share-state__glyph {
  display: grid;
  place-items: center;
  width: 54px;
  height: 54px;
  margin-bottom: 16px;
  border-radius: 18px;
  background: var(--orange-soft);
  color: var(--orange-deep);
}

.share-state__glyph svg {
  width: 27px;
  height: 27px;
}

.share-state h1 {
  margin: 9px 0 10px;
  font-size: 27px;
  font-weight: 820;
  letter-spacing: -0.02em;
}

.share-state__copy {
  margin: 0;
  max-width: 34em;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.75;
}

.share-state__detail {
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 12px;
}

.share-state__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 22px;
}

@keyframes share-spin {
  to { transform: rotate(360deg); }
}

@media (max-width: 900px) {
  .share-hero {
    grid-template-columns: 1fr;
  }

  .share-hero__map {
    min-height: 350px;
    height: 350px;
    border-right: 0;
    border-bottom: 1px solid var(--line);
  }

  .share-hero__intro {
    padding: 28px 24px 26px;
  }

  .share-plan {
    padding: 24px 22px 22px;
  }

  .share-plan__hint {
    display: none;
  }

  .share-footer {
    padding: 0 22px 22px;
  }

  .share-footer__cta {
    flex-direction: column;
    align-items: flex-start;
    gap: 16px;
    padding: 20px;
  }
}

@media (max-width: 560px) {
  .share-page {
    padding-bottom: 20px;
  }

  .share-nav,
  .share-main {
    width: 100%;
  }

  .share-nav {
    height: 64px;
    padding: 0 18px;
  }

  .share-nav__latin {
    display: none;
  }

  .share-nav__action {
    min-height: 36px;
    padding: 0 14px;
    font-size: 12px;
  }

  .share-sheet {
    border-right: 0;
    border-left: 0;
    border-radius: 0;
    box-shadow: none;
  }

  .share-hero__map {
    min-height: 320px;
    height: 320px;
  }

  .share-hero__map-tag {
    top: 14px;
    left: 14px;
    padding: 9px 11px;
  }

  .share-hero__intro {
    padding: 24px 20px;
  }

  .share-hero h1 {
    font-size: 30px;
  }

  .share-hero__note {
    margin-top: 18px;
    padding-top: 15px;
  }

  .share-plan {
    padding: 22px 16px 20px;
  }

  .share-plan__head {
    margin-bottom: 14px;
  }

  .share-tab {
    flex: 1 0 142px;
    min-width: 142px;
    padding: 10px 13px;
    gap: 10px;
  }

  .share-weather__sun {
    width: 100%;
    margin-left: 35px;
  }

  .share-footer {
    padding: 0 16px 20px;
  }

  .share-footer__cta {
    padding: 18px 16px;
  }

  .share-footer__cta .share-button {
    width: 100%;
  }

  .share-state {
    min-height: 380px;
    border-radius: 20px;
    padding: 40px 20px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .share-state__spinner {
    animation-duration: 1.8s;
  }

  .share-button,
  .share-tab {
    transition: none;
  }

  .share-button:hover {
    transform: none;
  }
}
</style>
