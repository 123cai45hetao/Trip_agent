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
      slug: 'hangzhou',
      title: '杭州 · 带爸妈慢游',
      meta: '3 天 · 带爸妈',
      image: '/images/westlake.jpg',
      alt: '杭州西湖边的绿树与湖水',
      prompt: `${shortDate(friday)}带爸妈去杭州玩三天。`,
    },
    {
      slug: 'xiamen',
      title: '厦门 · 和朋友看海',
      meta: '3 天 · 朋友同行',
      image: '/images/xiamen.jpg',
      alt: '厦门环岛路旁的海滩',
      prompt: `${shortDate(saturday)}和朋友去厦门玩三天，想看海。`,
    },
    {
      slug: 'qingdao',
      title: '青岛 · 情侣吹海风',
      meta: '2 天 · 情侣同行',
      image: '/images/szbay.jpg',
      alt: '海边日落',
      prompt: `${shortDate(later)}和对象去青岛玩两天。`,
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
  font-size: 15px;
  font-weight: 800;
  letter-spacing: -0.005em;
  color: var(--ink);
}

.recents__hint {
  font-size: 11.5px;
  color: var(--muted);
}

.ideas__row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
}

.idea {
  position: relative;
  display: flex;
  min-width: 0;
  padding: 11px 12px 11px 11px;
  align-items: center;
  gap: 12px;
  text-align: left;
  border: 1px solid rgba(255, 255, 255, 0.95);
  border-radius: 18px;
  background: rgba(255, 255, 255, 0.9);
  box-shadow: var(--shadow-soft);
  transition:
    transform 0.25s ease,
    box-shadow 0.25s ease,
    background-color 0.25s ease;
}

.idea:hover {
  background: #fff;
  box-shadow: 0 28px 46px -26px rgba(26, 35, 48, 0.32);
  transform: translateY(-4px);
}

.idea__img {
  width: 62px;
  height: 62px;
  flex: 0 0 auto;
  border-radius: 14px;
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
  font-size: 14px;
  font-weight: 800;
  line-height: 1.45;
  letter-spacing: -0.005em;
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.idea__meta {
  overflow: hidden;
  margin-top: 3px;
  font-size: 11.5px;
  line-height: 1.4;
  color: var(--muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.idea__arrow {
  display: grid;
  width: 30px;
  height: 30px;
  flex: 0 0 auto;
  place-items: center;
  border-radius: 50%;
  color: var(--ink-2);
  background: var(--canvas-2);
  transition:
    color 0.25s ease,
    background-color 0.25s ease,
    transform 0.25s ease;
}

.idea:hover .idea__arrow {
  color: #fff;
  background: var(--teal);
  transform: rotate(45deg);
}

.idea__arrow svg {
  width: 13px;
  height: 13px;
}

.recents {
  margin-top: 18px;
  padding: 18px 24px 8px;
  border: 1px solid rgba(255, 255, 255, 0.95);
  border-radius: 22px;
  background: rgba(255, 255, 255, 0.86);
  box-shadow: var(--shadow-soft);
}

.recents__head {
  margin-bottom: 4px;
}

.recents__list {
  display: grid;
  gap: 0;
}

.recent {
  display: flex;
  width: 100%;
  padding: 12px 2px;
  align-items: center;
  gap: 12px;
  border-top: 1px dashed var(--line);
  border-radius: 0;
  text-align: left;
  background: transparent;
  transition: padding-left 0.25s ease;
}

.recents__list li:first-child .recent {
  border-top: none;
}

.recent:hover {
  padding-left: 8px;
  background: transparent;
}

.recent__dot {
  width: 8px;
  height: 8px;
  flex: 0 0 auto;
  border: 2px solid var(--teal);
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
  font-size: 13.5px;
  font-weight: 700;
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.recent__text small {
  flex: 0 0 auto;
  font-size: 12px;
  color: var(--muted);
}

.recent__arrow {
  width: 16px;
  height: 16px;
  flex: 0 0 auto;
  color: var(--faint);
  transition: color 0.25s ease, transform 0.25s ease;
}

.recent:hover .recent__arrow {
  color: var(--teal);
  transform: translateX(4px);
}

@media (max-width: 900px) {
  /* 移动/窄屏：抄作业卡片改成纵向单列，三张完整展开，不做横向滚动 */
  .ideas__row {
    grid-template-columns: 1fr;
    gap: 10px;
  }

  .idea {
    background: #fff;
  }
}

@media (max-width: 560px) {
  .ideas__row {
    gap: 10px;
  }

  .ideas__title,
  .recents__title {
    font-size: 14px;
  }

  .idea {
    padding: 10px 12px 10px 10px;
    gap: 11px;
  }

  .idea__img {
    width: 52px;
    height: 52px;
    border-radius: 12px;
  }

  .idea__title {
    font-size: 13.5px;
  }

  .idea__meta {
    margin-top: 2px;
    font-size: 11px;
  }

  .idea__arrow {
    width: 26px;
    height: 26px;
  }

  .recents {
    margin-top: 14px;
    padding: 14px 18px 4px;
    border-radius: 18px;
  }

  .recents__hint {
    display: none;
  }

  .recent {
    padding: 11px 2px;
  }

  .recent__text small {
    display: none;
  }
}
</style>
