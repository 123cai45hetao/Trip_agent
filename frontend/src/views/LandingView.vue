<script setup lang="ts">
import { ref } from 'vue'

import IdeaCards from '@/components/IdeaCards.vue'
import InspirationCarousel from '@/components/InspirationCarousel.vue'
import MessageComposer from '@/components/MessageComposer.vue'
import { useTripStore } from '@/stores/trip'

const store = useTripStore()
const composerRef = ref<InstanceType<typeof MessageComposer> | null>(null)

const highlights = [
  { no: '01', title: '按体力排节奏', note: '带娃、陪爸妈，都不会排成拉练' },
  { no: '02', title: '路线顺序一目了然', note: '每天先去哪、再去哪，看得明明白白' },
  { no: '03', title: '推荐理由有出处', note: '值得去在哪里，尽量把依据说清楚' },
  { no: '04', title: '预算超了会提醒', note: '花了多少、哪里没核实，不藏也不编' },
]

function pickIdea(text: string): void {
  store.draft.value = text
  composerRef.value?.focus()
}

async function submit(): Promise<void> {
  await store.send()
}

async function openRecent(threadId: string): Promise<void> {
  await store.openRecent(threadId)
}
</script>

<template>
  <div class="landing">
    <section class="hero wrap">
      <div class="hero__intro">
        <p class="eyebrow eyebrow--orange hero__kicker">
          <span class="hero__kicker-line" aria-hidden="true" />
          下一程灵感 · 从一句话开始
        </p>
        <h1 class="hero__title">
          想去哪玩？<br class="hero__title-break" /><span>说一句，我来排。</span>
        </h1>
      </div>

      <div class="hero__composer">
        <MessageComposer
          ref="composerRef"
          v-model="store.draft.value"
          variant="hero"
          placeholder="比如：下周五带爸妈去杭州玩三天，节奏慢一点，预算5000，少走路……"
          aria-label="说说你的旅行想法"
          @submit="submit"
        />
      </div>

      <InspirationCarousel class="hero__carousel" />

      <div class="hero__ideas">
        <IdeaCards :recents="store.recentTrips.value" @pick="pickIdea" @open="openRecent" />
      </div>

      <div class="hero__foot">
        <div class="highlights" aria-label="服务特点">
          <div v-for="item in highlights" :key="item.no" class="highlight">
            <span class="highlight__no mono">{{ item.no }}</span>
            <span class="highlight__text">
              <strong>{{ item.title }}</strong>
              <small>{{ item.note }}</small>
            </span>
          </div>
        </div>
        <p class="hero__disclaimer">
          行程优先展示真实地图；无法定位时会改用按日程顺序绘制的示意图。开放时间、票价与交通请在出发前再核对。
        </p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.landing {
  padding: clamp(6px, 1.8vh, 20px) 0 36px;
  overflow-x: clip;
}

.hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  justify-items: center;
}

.hero__intro {
  width: 100%;
  text-align: center;
}

.hero__kicker {
  display: inline-flex;
  align-items: center;
  gap: 11px;
  margin-bottom: 20px;
  color: var(--teal-deep);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.2em;
}

.hero__kicker::after {
  width: 26px;
  height: 1px;
  content: '';
  background: linear-gradient(90deg, var(--teal), transparent);
}

.hero__kicker-line {
  width: 26px;
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--teal));
  opacity: 1;
}

.hero__title {
  font-size: clamp(32px, 4vw, 46px);
  font-weight: 800;
  line-height: 1.22;
  letter-spacing: -0.022em;
  color: var(--ink);
}

.hero__title-break {
  display: none;
}

.hero__title span {
  color: transparent;
  background: linear-gradient(100deg, #7592e3, #3a59ae 45%, #52a5e8 106%);
  -webkit-background-clip: text;
  background-clip: text;
}

.hero__carousel {
  width: min(740px, 100%);
  margin-top: clamp(14px, 2vh, 20px);
}

.hero__composer {
  width: min(760px, 100%);
  margin-top: clamp(14px, 2.2vh, 22px);
}

.hero__ideas {
  width: min(1000px, 100%);
  margin-top: clamp(18px, 2.6vh, 28px);
}

.hero__foot {
  width: min(1000px, 100%);
  margin-top: clamp(26px, 4vh, 42px);
  padding-top: 26px;
  border-top: 1px solid var(--line);
}

.highlights {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 24px;
}

.highlight {
  display: block;
}

.highlight__no {
  display: block;
  margin-bottom: 10px;
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.1em;
  color: var(--teal-deep);
}

.highlight__text {
  display: block;
}

.highlight__text strong {
  display: block;
  margin-bottom: 6px;
  font-size: 14.5px;
  font-weight: 800;
  letter-spacing: -0.005em;
  color: var(--ink);
}

.highlight__text small {
  display: block;
  font-size: 12px;
  line-height: 1.7;
  color: var(--muted);
}

.hero__disclaimer {
  margin-top: clamp(20px, 3vh, 30px);
  text-align: center;
  font-size: 11px;
  line-height: 1.8;
  color: var(--faint);
}

@media (max-width: 900px) {
  .highlights {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px 22px;
  }
}

@media (max-width: 640px) {
  .landing {
    padding: 10px 0 30px;
  }

  .hero__intro {
    text-align: left;
    justify-self: stretch;
  }

  /* 移动端收掉眉标，让首屏只有标题 + 输入框，留白更干净 */
  .hero__kicker {
    display: none;
  }

  .hero__title {
    font-size: clamp(28px, 8.2vw, 34px);
    line-height: 1.24;
  }

  .hero__title-break {
    display: initial;
  }

  /* 移动端不展示灵感轮播：把首屏留给标题、输入框和抄作业卡片；电脑端保留 */
  .hero__carousel {
    display: none;
  }

  .hero__composer {
    margin-top: 18px;
  }

  .hero__ideas {
    margin-top: 26px;
  }

  .hero__foot {
    margin-top: 22px;
    padding-top: 16px;
  }

  .highlights {
    display: none;
  }

  .hero__disclaimer {
    margin-top: 0;
    text-align: left;
    font-size: 10.5px;
    line-height: 1.7;
  }
}
</style>
