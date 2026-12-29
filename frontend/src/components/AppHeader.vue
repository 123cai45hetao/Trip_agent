<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import BrandMark from '@/components/BrandMark.vue'
import { useTripStore } from '@/stores/trip'

const store = useTripStore()
const route = useRoute()
const router = useRouter()
const restartDialog = ref<HTMLDialogElement | null>(null)
const keepWaitingButton = ref<HTMLButtonElement | null>(null)
const newTripButton = ref<HTMLButtonElement | null>(null)
const feedback = ref('')
let feedbackTimer: ReturnType<typeof setTimeout> | null = null
let previousBodyOverflow = ''

const healthLabel = computed(() => {
  if (store.health.value === 'online') return '服务可用'
  if (store.health.value === 'offline') return '暂时连不上'
  return '连接中'
})

const hasUnfinishedTrip = computed(
  () =>
    store.busy.value ||
    store.pendingSubmission.value !== null ||
    store.hasRecoverablePoll.value ||
    store.phase.value === 'waiting_clarify',
)

const waitingReason = computed(() => {
  if (store.pendingSubmission.value) return '刚才那条消息还在确认是否送达，可能马上就会开始排。'
  if (store.hasRecoverablePoll.value) return '行程还在后台排着，只是暂时连不上服务。'
  if (store.phase.value === 'waiting_clarify') return '还有几个问题没回答，行程现在还没开始排。'
  return '现在正在为你排行程，结果还没出来。'
})

function showFeedback(message: string): void {
  feedback.value = message
  if (feedbackTimer) clearTimeout(feedbackTimer)
  feedbackTimer = setTimeout(() => {
    feedback.value = ''
    feedbackTimer = null
  }, 3600)
}

function openRestartDialog(): void {
  const dialog = restartDialog.value
  if (!dialog) return
  previousBodyOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  if (typeof dialog.showModal === 'function') dialog.showModal()
  else dialog.setAttribute('open', '')
  void nextTick(() => keepWaitingButton.value?.focus())
}

function finishDialog(): void {
  const dialog = restartDialog.value
  document.body.style.overflow = previousBodyOverflow
  if (dialog?.open && typeof dialog.close === 'function') dialog.close()
  newTripButton.value?.focus()
}

function keepWaiting(): void {
  finishDialog()
  showFeedback('好的，接着等。排好后会自动翻开行程。')
}

async function resetToHome(): Promise<void> {
  store.restart()
  if (route.name !== 'home') await router.push({ name: 'home' })
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

async function confirmRestart(): Promise<void> {
  finishDialog()
  await resetToHome()
}

async function startNewTrip(): Promise<void> {
  if (hasUnfinishedTrip.value) {
    openRestartDialog()
    return
  }
  if (route.name === 'home' && store.phase.value === 'idle') {
    showFeedback('已经在首页了，直接在输入框里说想去哪儿就行。')
    window.scrollTo({ top: 0, behavior: 'smooth' })
    document.querySelector<HTMLTextAreaElement>('.landing textarea')?.focus({ preventScroll: true })
    return
  }
  await resetToHome()
}

onBeforeUnmount(() => {
  if (feedbackTimer) clearTimeout(feedbackTimer)
  if (restartDialog.value?.open) {
    finishDialog()
  }
})
</script>

<template>
  <header class="app-header">
    <div class="app-header__inner">
      <RouterLink :to="{ name: 'home' }" class="brand" aria-label="拾程首页">
        <BrandMark class="brand__mark" />
        <span class="brand__text">
          <span class="brand__name">拾程</span>
          <span class="brand__en mono">TRIPICK</span>
        </span>
      </RouterLink>

      <div class="app-header__right">
        <span class="service-status" :class="`service-status--${store.health.value}`" :title="`后端服务状态：${healthLabel}`">
          <span class="service-status__dot" aria-hidden="true" />
          <span class="service-status__label">{{ healthLabel }}</span>
        </span>
        <button
          ref="newTripButton"
          type="button"
          class="btn btn--ghost btn--sm new-trip-btn"
          @click="startNewTrip"
        >
          <svg class="icon" viewBox="0 0 20 20" fill="none" aria-hidden="true">
            <path d="M10 4.2v11.6M4.2 10h11.6" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
          </svg>
          新行程
        </button>
      </div>
    </div>
    <Transition name="header-feedback">
      <p v-if="feedback" class="header-feedback" role="status">{{ feedback }}</p>
    </Transition>

    <dialog
      ref="restartDialog"
      class="restart-dialog"
      aria-labelledby="restart-dialog-title"
      aria-describedby="restart-dialog-desc"
      @cancel.prevent="keepWaiting"
    >
      <div class="restart-dialog__body">
        <div class="restart-dialog__mark" aria-hidden="true">↺</div>
        <p class="eyebrow eyebrow--orange">重新开始</p>
        <h2 id="restart-dialog-title" class="restart-dialog__title">
          这条行程还在处理，要现在放弃吗？
        </h2>
        <p id="restart-dialog-desc" class="restart-dialog__desc">
          {{ waitingReason }}继续等待不会丢进度；如果放弃，会取消后台正在跑的任务、不再占着名额，并回到首页清掉当前对话。
        </p>
        <div class="restart-dialog__actions">
          <button
            ref="keepWaitingButton"
            type="button"
            class="btn btn--primary"
            @click="keepWaiting"
          >
            继续等待
          </button>
          <button
            type="button"
            class="btn btn--ghost restart-dialog__danger"
            @click="confirmRestart"
          >
            放弃并重新开始
          </button>
        </div>
      </div>
    </dialog>
  </header>
</template>

<style scoped>
.app-header {
  position: relative;
  z-index: 40;
}

.app-header__inner {
  display: flex;
  width: min(1220px, 100%);
  min-height: 76px;
  margin: 0 auto;
  padding: 18px clamp(18px, 4vw, 34px) 12px;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 11px;
  border-radius: 12px;
  color: var(--ink);
  text-decoration: none;
}

.brand__mark {
  width: 36px;
  height: 36px;
  flex: 0 0 auto;
  filter: drop-shadow(0 10px 14px rgba(58, 89, 174, 0.5));
}

.brand__text {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
}

.brand__name {
  font-size: 18px;
  font-weight: 800;
  line-height: 1.1;
  letter-spacing: 0.02em;
}

.brand__en {
  font-size: 9.5px;
  font-weight: 600;
  line-height: 1;
  letter-spacing: 0.26em;
  color: var(--muted);
}

.app-header__right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.service-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 4px 4px 8px;
  border-radius: var(--radius-pill);
  font-size: 11.5px;
  color: var(--muted);
  white-space: nowrap;
}

.service-status__dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #B0BAC5;
}

.service-status--online .service-status__dot {
  background: #3BAE8A;
  box-shadow: 0 0 0 3px rgba(59, 174, 138, 0.16);
}

.service-status--offline {
  color: var(--teal-ink);
  background: var(--teal-soft);
}

.service-status--offline .service-status__dot {
  background: var(--teal);
}

.service-status--checking .service-status__dot {
  animation: soft-pulse 1.5s ease-in-out infinite;
  background: var(--faint);
}

.new-trip-btn {
  min-height: 38px;
  padding: 0 16px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: #fff;
  box-shadow: var(--shadow-soft);
  color: var(--ink);
  font-size: 12.5px;
  font-weight: 600;
}

.new-trip-btn:hover:not(:disabled) {
  transform: translateY(-2px);
  box-shadow: var(--shadow-float);
  border-color: var(--line);
}

.new-trip-btn .icon {
  width: 15px;
  height: 15px;
  color: var(--teal);
}

.new-trip-btn:focus-visible {
  border-color: var(--teal);
  box-shadow: 0 0 0 4px rgba(74, 110, 210, 0.14);
  outline: none;
}

.header-feedback {
  position: absolute;
  top: calc(100% - 4px);
  right: clamp(18px, 4vw, 34px);
  z-index: 3;
  max-width: min(360px, calc(100vw - 36px));
  margin: 0;
  padding: 10px 14px;
  border: 1px solid #CED5E7;
  border-radius: 14px;
  background: #F6F8FC;
  color: #2E3C70;
  box-shadow: 0 16px 36px -22px rgba(26, 35, 48, 0.5);
  font-size: 13px;
  line-height: 1.65;
}

.header-feedback-enter-active,
.header-feedback-leave-active {
  transition:
    opacity 0.18s ease,
    transform 0.18s ease;
}

.header-feedback-enter-from,
.header-feedback-leave-to {
  opacity: 0;
  transform: translateY(-5px);
}

.restart-dialog {
  width: min(470px, calc(100vw - 32px));
  padding: 0;
  border: 1px solid rgba(255, 255, 255, 0.95);
  border-radius: 24px;
  background: #fff;
  color: var(--ink);
  box-shadow: 0 36px 90px -28px rgba(26, 35, 48, 0.45);
}

.restart-dialog::backdrop {
  background: rgba(25, 29, 38, 0.46);
  backdrop-filter: blur(3px);
}

.restart-dialog__body {
  padding: 28px 28px 24px;
  background:
    radial-gradient(320px 170px at 0% 0%, rgba(74, 110, 210, 0.12), transparent 72%),
    #FFFFFF;
}

.restart-dialog__mark {
  display: grid;
  width: 40px;
  height: 40px;
  margin-bottom: 16px;
  place-items: center;
  border: 1px solid #CED5E8;
  border-radius: 13px;
  background: #F2F5FB;
  color: var(--teal-deep);
  font-size: 20px;
  font-weight: 700;
}

.restart-dialog__title {
  margin: 8px 0 0;
  font-size: 23px;
  font-weight: 760;
  letter-spacing: -0.5px;
  line-height: 1.4;
  text-wrap: balance;
}

.restart-dialog__desc {
  margin: 12px 0 0;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.9;
}

.restart-dialog__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 24px;
}

.restart-dialog__danger {
  border-color: #D4D9E6;
  color: #364681;
  background: transparent;
}

.restart-dialog__danger:hover {
  border-color: #AFB9D4;
  background: #F1F3FA;
  color: #273770;
}

.restart-dialog__actions .btn:focus-visible {
  outline: 3px solid rgba(26, 35, 48, 0.35);
  outline-offset: 2px;
}

@media (max-width: 560px) {
  .app-header__inner {
    min-height: 64px;
    padding-top: 14px;
    padding-bottom: 8px;
  }

  .brand__mark {
    width: 30px;
    height: 30px;
  }

  .brand__name {
    font-size: 17px;
  }

  .brand__en {
    display: none;
  }

  .service-status__label {
    display: none;
  }

  .service-status {
    padding: 7px;
  }

  .new-trip-btn {
    padding-inline: 12px;
  }

  .header-feedback {
    top: calc(100% - 2px);
    right: 12px;
    font-size: 12.5px;
  }

  .restart-dialog__body {
    padding: 24px 20px 20px;
  }

  .restart-dialog__title {
    font-size: 21px;
  }

  .restart-dialog__actions {
    flex-direction: column-reverse;
  }

  .restart-dialog__actions .btn {
    width: 100%;
    justify-content: center;
  }
}

@media (prefers-reduced-motion: reduce) {
  .header-feedback-enter-active,
  .header-feedback-leave-active {
    transition: none;
  }
}
</style>
