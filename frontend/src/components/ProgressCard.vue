<script setup lang="ts">
import type { JobPhase } from '@/types/ui'

withDefaults(
  defineProps<{
    phase: JobPhase
    nextAction: string
    done: string[]
    elapsed: number
    slow: boolean
    busyNotice?: string | null
    pollNotice?: string | null
  }>(),
  {
    busyNotice: null,
    pollNotice: null,
  },
)
</script>

<template>
  <section class="progress-card surface-card" aria-live="polite" aria-busy="true">
    <header class="progress-card__head">
      <div class="progress-card__orbit" aria-hidden="true">
        <span class="progress-card__dot progress-card__dot--one" />
        <span class="progress-card__dot progress-card__dot--two" />
        <svg viewBox="0 0 48 48" fill="none">
          <circle cx="24" cy="24" r="19" stroke="currentColor" stroke-opacity=".18" stroke-dasharray="3 5" />
          <path d="M13 25.5 21 33l14-18" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </div>
      <div class="progress-card__heading">
        <p class="eyebrow eyebrow--orange">拾程正在排行程</p>
        <h2 class="progress-card__title">{{ nextAction || '正在准备你的行程' }}</h2>
      </div>
      <span v-if="elapsed >= 3" class="progress-card__elapsed mono" aria-label="已用时间">{{ elapsed }}s</span>
    </header>

    <p class="progress-card__lead" :class="{ 'is-slow': slow }">
      <template v-if="slow">已经想了 {{ elapsed }} 秒，还在核对信息，没有卡住。可以先喝口水，结果会自动出现。</template>
      <template v-else-if="phase === 'pending'">排队中，很快就轮到你。先别急着刷新或关闭页面。</template>
      <template v-else>一般需要 10–30 秒，路线、天气和预算会一起核对。完成后会自动展示行程。</template>
    </p>

    <ol v-if="done.length || nextAction" class="progress-steps">
      <li v-for="(label, index) in done" :key="`${index}-${label}`" class="progress-step is-done">
        <span class="progress-step__mark" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none">
            <path d="m5.5 10.3 3 3 6-6.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </span>
        <span>{{ label }}</span>
      </li>
      <li v-if="nextAction" class="progress-step is-current">
        <span class="progress-step__mark" aria-hidden="true"><span class="spinner spinner--sm" /></span>
        <span>{{ nextAction }}</span>
      </li>
    </ol>

    <p v-if="busyNotice" class="progress-card__note">{{ busyNotice }}</p>
    <p v-if="pollNotice" class="progress-card__note">{{ pollNotice }}</p>

    <footer class="progress-card__foot">
      <span class="progress-card__pulse" aria-hidden="true" />
      <span>别急着刷新，完成后会自动出现行程；页面意外刷新也能接着等。</span>
    </footer>
  </section>
</template>

<style scoped>
.progress-card {
  position: relative;
  padding: 28px 30px 24px;
  overflow: hidden;
  border-radius: 24px;
  background:
    radial-gradient(380px 180px at 100% 0%, rgba(255, 122, 69, 0.12), transparent 70%),
    #fff;
}

.progress-card::before {
  position: absolute;
  top: 0;
  left: 0;
  width: 4px;
  height: 100%;
  background: linear-gradient(var(--orange), #ffb170);
  content: '';
}

.progress-card__head {
  display: flex;
  align-items: center;
  gap: 15px;
}

.progress-card__orbit {
  position: relative;
  display: grid;
  flex: 0 0 auto;
  width: 52px;
  height: 52px;
  place-items: center;
  color: var(--orange-deep);
  background: var(--orange-soft);
  border-radius: 18px;
}

.progress-card__orbit svg {
  width: 46px;
  height: 46px;
}

.progress-card__dot {
  position: absolute;
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.progress-card__dot--one {
  top: 5px;
  right: 7px;
  background: var(--blue);
}

.progress-card__dot--two {
  bottom: 7px;
  left: 4px;
  background: var(--orange);
}

.progress-card__heading {
  min-width: 0;
  flex: 1;
}

.progress-card__title {
  margin-top: 3px;
  font-size: clamp(19px, 2.2vw, 23px);
  font-weight: 700;
  line-height: 1.35;
  letter-spacing: -0.02em;
}

.progress-card__elapsed {
  align-self: flex-start;
  flex: 0 0 auto;
  padding: 4px 10px;
  font-size: 12px;
  color: var(--orange-ink);
  background: var(--orange-soft);
  border-radius: var(--radius-pill);
}

.progress-card__lead {
  margin-top: 18px;
  font-size: 13.5px;
  line-height: 1.8;
  color: var(--ink-2);
}

.progress-card__lead.is-slow {
  color: var(--orange-ink);
}

.progress-steps {
  display: grid;
  gap: 10px;
  margin-top: 20px;
  padding: 16px 18px;
  background: rgba(246, 246, 242, 0.78);
  border: 1px solid var(--line-2);
  border-radius: 16px;
}

.progress-step {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  font-size: 13px;
  line-height: 1.55;
  color: var(--muted);
}

.progress-step.is-done {
  color: var(--ink-2);
}

.progress-step.is-current {
  font-weight: 650;
  color: var(--ink);
}

.progress-step__mark {
  display: grid;
  flex: 0 0 auto;
  width: 20px;
  height: 20px;
  margin-top: 0;
  place-items: center;
  border-radius: 50%;
}

.is-done .progress-step__mark {
  color: var(--orange-deep);
  background: var(--orange-soft);
}

.is-done .progress-step__mark svg {
  width: 16px;
  height: 16px;
}

.progress-card__note {
  margin-top: 14px;
  padding: 10px 13px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--ink-2);
  background: var(--blue-soft);
  border-radius: 12px;
}

.progress-card__foot {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 18px;
  font-size: 12px;
  line-height: 1.65;
  color: var(--muted);
}

.progress-card__pulse {
  flex: 0 0 auto;
  width: 7px;
  height: 7px;
  margin-top: 5px;
  background: var(--orange);
  border-radius: 50%;
  box-shadow: 0 0 0 4px rgba(255, 122, 69, 0.14);
  animation: soft-pulse 1.8s ease-in-out infinite;
}

@media (max-width: 560px) {
  .progress-card {
    padding: 22px 18px 18px 21px;
    border-radius: 20px;
  }

  .progress-card__head {
    gap: 11px;
  }

  .progress-card__orbit {
    width: 44px;
    height: 44px;
    border-radius: 15px;
  }

  .progress-card__orbit svg {
    width: 38px;
    height: 38px;
  }

  .progress-card__title {
    font-size: 18px;
  }

  .progress-card__elapsed {
    padding: 3px 7px;
    font-size: 11px;
  }

  .progress-steps {
    padding: 13px 14px;
  }
}
</style>
