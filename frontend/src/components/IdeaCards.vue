<script setup lang="ts">
import { computed } from 'vue'

import type { RecentTrip } from '@/types/ui'

const props = defineProps<{
  recents: RecentTrip[]
}>()

const emit = defineEmits<{
  pick: [text: string]
  open: [threadId: string]
}>()

function upcomingSaturday(weekOffset = 0): Date {
  const date = new Date()
  date.setHours(12, 0, 0, 0)
  const daysUntilSaturday = (6 - date.getDay() + 7) % 7 || 7
  date.setDate(date.getDate() + daysUntilSaturday + weekOffset * 7)
  return date
}

function upcomingFriday(): Date {
  const date = upcomingSaturday(1)
  date.setDate(date.getDate() - 1)
  return date
}

function shortDate(date: Date): string {
  return `${date.getMonth() + 1}月${date.getDate()}日`
}

const ideas = computed(() => {
  const saturday = upcomingSaturday()
  const friday = upcomingFriday()
  const later = upcomingSaturday(2)
  return [
    {
      slug: 'shenzhen',
      title: '深圳 · 周末看海',
      meta: '2 天 · 朋友同行 · 预算 ¥3,000',
      image: '/images/szbay.jpg',
      alt: '深圳湾海边的日落',
      prompt: `${shortDate(saturday)}去深圳玩两天，和朋友一起，预算3000，想看海、逛创意园和老街。`,
    },
    {
      slug: 'hangzhou',
      title: '杭州 · 陪爸妈慢游',
      meta: '3 天 · 带爸妈 · 预算 ¥5,000',
      image: '/images/westlake.jpg',
      alt: '杭州西湖边的绿树与湖水',
      prompt: `${shortDate(friday)}带爸妈去杭州玩三天，节奏慢一点，预算5000，少走路。`,
    },
    {
      slug: 'xiamen',
      title: '厦门 · 一个人放空',
      meta: '3 天 · 一个人 · 预算 ¥1,500',
      image: '/images/xiamen.jpg',
      alt: '厦门环岛路旁的海滩',
      prompt: `${shortDate(later)}一个人去厦门看海，玩三天，预算1500，想躺平一点。`,
    },
  ]
})

function openRecent(threadId: string): void {
  emit('open', threadId)
}
</script>

<template>
  <div class="ideas-block">
    <section class="ideas" aria-labelledby="ideas-title">
      <div class="ideas__head">
        <h2 id="ideas-title" class="ideas__title">没想好？先抄个作业</h2>
        <span class="ideas__hint">点一下填进输入框，还能接着改</span>
      </div>
      <div class="ideas__row">
        <button
          v-for="idea in ideas"
          :key="idea.slug"
          type="button"
          class="idea"
          :aria-label="`用这个灵感：${idea.title}`"
          @click="emit('pick', idea.prompt)"
        >
          <img class="idea__img" :src="idea.image" :alt="idea.alt" draggable="false" />
          <span class="idea__body">
            <strong class="idea__title">{{ idea.title }}</strong>
            <span class="idea__meta">{{ idea.meta }}</span>
          </span>
          <span class="idea__arrow" aria-hidden="true">
            <svg viewBox="0 0 20 20" fill="none">
              <path d="M5 15 15 5M8 5h7v7" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </span>
        </button>
      </div>
    </section>

    <section v-if="props.recents.length" class="recents" aria-labelledby="recents-title">
      <div class="recents__head">
        <h2 id="recents-title" class="recents__title">最近看过的行程</h2>
        <span class="recents__hint">只保存在这台设备上</span>
      </div>
      <ul class="recents__list">
        <li v-for="trip in props.recents" :key="trip.threadId">
          <button type="button" class="recent" @click="openRecent(trip.threadId)">
            <span class="recent__dot" aria-hidden="true" />
            <span class="recent__text">
              <strong>{{ trip.title }}</strong>
              <small>{{ trip.days }} 天 · {{ trip.city }}</small>
            </span>
            <svg class="recent__arrow" viewBox="0 0 20 20" fill="none" aria-hidden="true">
              <path d="M4.5 10h11M11 5.5l4.5 4.5-4.5 4.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.ideas-block {
  display: grid;
  gap: 16px;
}

.ideas__head,
.recents__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.ideas__title,
.recents__title {
  font-size: 13px;
  font-weight: 650;
  letter-spacing: 0.01em;
  color: var(--ink-2);
}

.ideas__hint,
.recents__hint {
  font-size: 11.5px;
  color: var(--muted);
}

.ideas__row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.idea {
  position: relative;
  display: flex;
  min-width: 0;
  padding: 8px;
  align-items: center;
  gap: 11px;
  text-align: left;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.86);
  box-shadow: 0 12px 26px -24px rgba(31, 41, 55, 0.4);
  transition:
    transform 0.2s ease,
    border-color 0.2s ease,
    box-shadow 0.2s ease,
    background-color 0.2s ease;
}

.idea:hover {
  border-color: #f3c4ad;
  background: #fff;
  box-shadow: 0 18px 28px -22px rgba(193, 100, 57, 0.45);
  transform: translateY(-2px);
}

.idea__img {
  width: 54px;
  height: 54px;
  flex: 0 0 auto;
  border-radius: 12px;
  object-fit: cover;
}

.idea__body {
  display: grid;
  min-width: 0;
  gap: 3px;
  flex: 1;
}

.idea__title {
  overflow: hidden;
  font-size: 13px;
  font-weight: 650;
  line-height: 1.45;
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.idea__meta {
  overflow: hidden;
  font-size: 10.5px;
  line-height: 1.4;
  color: var(--muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.idea__arrow {
  display: grid;
  width: 24px;
  height: 24px;
  flex: 0 0 auto;
  place-items: center;
  border-radius: 50%;
  color: var(--muted);
  background: var(--paper);
  transition:
    color 0.2s ease,
    background-color 0.2s ease;
}

.idea:hover .idea__arrow {
  color: #fff;
  background: var(--orange);
}

.idea__arrow svg {
  width: 13px;
  height: 13px;
}

.recents {
  margin-top: 2px;
  padding: 14px 16px;
  border: 1px dashed #d9e1e8;
  border-radius: 18px;
  background: rgba(255, 255, 255, 0.5);
}

.recents__head {
  margin-bottom: 6px;
}

.recents__list {
  display: grid;
  gap: 2px;
}

.recent {
  display: flex;
  width: 100%;
  padding: 9px 6px;
  align-items: center;
  gap: 10px;
  border-radius: 10px;
  text-align: left;
  background: transparent;
  transition: background-color 0.18s ease;
}

.recent:hover {
  background: #fff;
}

.recent__dot {
  width: 8px;
  height: 8px;
  flex: 0 0 auto;
  border: 2px solid var(--orange);
  border-radius: 50%;
  background: #fff;
}

.recent__text {
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: baseline;
  gap: 8px;
}

.recent__text strong {
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.recent__text small {
  flex: 0 0 auto;
  font-size: 11px;
  color: var(--muted);
}

.recent__arrow {
  width: 15px;
  height: 15px;
  flex: 0 0 auto;
  color: var(--muted);
}

@media (max-width: 900px) {
  .ideas__row {
    display: flex;
    margin-inline: calc(clamp(18px, 4vw, 34px) * -1);
    padding: 2px clamp(18px, 4vw, 34px) 8px;
    overflow-x: auto;
    scroll-snap-type: x mandatory;
    scrollbar-width: none;
  }

  .ideas__row::-webkit-scrollbar {
    display: none;
  }

  .idea {
    flex: 0 0 min(268px, 76vw);
    scroll-snap-align: start;
    background: #fff;
  }
}

@media (max-width: 560px) {
  .ideas__hint {
    display: none;
  }

  .recent__text small {
    display: none;
  }
}
</style>
