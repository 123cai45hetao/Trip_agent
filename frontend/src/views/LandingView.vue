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
        <p class="hero__sub">
          去哪儿、玩几天、预算多少，直接说。路线、顺序和花销，我来排清楚。
        </p>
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
  gap: 9px;
  margin-bottom: 10px;
}

.hero__kicker-line {
  width: 26px;
  height: 1px;
  background: var(--orange);
  opacity: 0.7;
}

.hero__title {
  font-size: clamp(32px, 3.6vw, 48px);
  font-weight: 760;
  line-height: 1.18;
  letter-spacing: -0.015em;
  color: var(--ink);
}

.hero__title-break {
  display: none;
}

.hero__title span {
  color: var(--orange-deep);
}

.hero__sub {
  max-width: 720px;
  margin: 10px auto 0;
  font-size: clamp(13px, 1.15vw, 14.5px);
  line-height: 1.75;
  color: var(--muted);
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
  width: min(830px, 100%);
  margin-top: clamp(14px, 2vh, 20px);
}

.hero__foot {
  width: min(1000px, 100%);
  margin-top: clamp(18px, 3vh, 30px);
  padding-top: 18px;
  border-top: 1px solid var(--line);
}

.highlights {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 18px;
}

.highlight {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.highlight__no {
  flex: 0 0 auto;
  padding-top: 2px;
  font-size: 10px;
  color: var(--orange-deep);
}

.highlight__text {
  display: grid;
  gap: 4px;
}

.highlight__text strong {
  font-size: 12.5px;
  font-weight: 650;
  color: var(--ink-2);
}

.highlight__text small {
  font-size: 11px;
  line-height: 1.65;
  color: var(--muted);
}

.hero__disclaimer {
  margin-top: 16px;
  text-align: center;
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--muted-light);
}

@media (max-width: 900px) {
  .highlights {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px 22px;
  }
}

@media (max-width: 640px) {
  .landing {
    padding: 5px 0 28px;
  }

  .hero__intro {
    text-align: left;
    justify-self: stretch;
  }

  .hero__kicker {
    margin-bottom: 8px;
    font-size: 10px;
    letter-spacing: 0.15em;
  }

  .hero__title {
    font-size: clamp(30px, 8.8vw, 38px);
    line-height: 1.22;
  }

  .hero__title-break {
    display: initial;
  }

  .hero__sub {
    margin-top: 8px;
    font-size: 13px;
    line-height: 1.75;
  }

  .hero__carousel {
    margin-top: 14px;
  }

  .hero__composer {
    margin-top: 14px;
  }

  .hero__ideas {
    margin-top: 16px;
  }

  .hero__foot {
    margin-top: 18px;
    padding-top: 14px;
  }

  .highlights {
    display: none;
  }

  .hero__disclaimer {
    margin-top: 0;
    text-align: left;
  }
}
</style>
