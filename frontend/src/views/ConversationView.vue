<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'

import BrandMark from '@/components/BrandMark.vue'
import ClarifyCard from '@/components/ClarifyCard.vue'
import MessageComposer from '@/components/MessageComposer.vue'
import ProgressCard from '@/components/ProgressCard.vue'
import { useTripStore } from '@/stores/trip'

const trip = useTripStore()
const streamEnd = ref<HTMLElement | null>(null)
const composerRef = ref<InstanceType<typeof MessageComposer> | null>(null)

const hasClarify = computed(
  () => trip.phase.value === 'waiting_clarify' && trip.clarify.value !== null,
)
const hasPendingSubmission = computed(
  () => trip.error.value?.kind === 'submission' && trip.pendingSubmission.value !== null,
)
const showBottomComposer = computed(
  () => !hasClarify.value && !hasPendingSubmission.value && !trip.hasRecoverablePoll.value,
)
const clarifyHasSelection = computed(
  () => Object.keys(trip.selectedClarifyAnswers.value).length > 0,
)

// 仅用于无障碍标题；视觉上让对话本身成为主角，不再重复大标题。
const heading = computed(() => {
  if (hasClarify.value) return '先对一下几个小问题'
  if (trip.busy.value) return '正在把你的想法变成行程'
  if (trip.error.value) return '这次没排出来'
  return '一起把行程排明白'
})

const presenceLine = computed(() => {
  if (hasClarify.value) return '在等你补两句，慢慢说'
  if (trip.busy.value) return '正在帮你排这趟行程'
  if (trip.error.value) return '刚才没排成，我们再试一次'
  return '在线，有想法就慢慢说'
})

const presenceTone = computed(() => {
  if (trip.busy.value) return 'working'
  if (trip.error.value) return 'error'
  if (hasClarify.value) return 'waiting'
  return 'idle'
})

const composerPlaceholder = computed(() => {
  if (trip.error.value?.kind === 'failed') return '把刚才的想法改一改，再发我一次…'
  if (trip.busy.value) return '正在排行程，稍等一下…'
  return '还想补充什么？继续说，比如“第二天别太赶”…'
})

const statusAnnouncement = computed(() => {
  if (hasClarify.value) return `还差几项，需要确认，第 ${trip.clarify.value?.round ?? 1} 轮`
  if (trip.busy.value) return trip.nextAction.value || '正在排行程'
  if (trip.error.value) return `出了点状况：${trip.error.value.message}`
  return ''
})

function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  )
}

async function scrollToEnd(smooth = true): Promise<void> {
  await nextTick()
  streamEnd.value?.scrollIntoView({
    block: 'end',
    behavior: smooth && !prefersReducedMotion() ? 'smooth' : 'auto',
  })
}

function focusComposerAfterFailure(): void {
  composerRef.value?.focus()
}

watch(
  () => [trip.messages.value.length, trip.phase.value] as const,
  () => {
    void scrollToEnd(trip.messages.value.length > 1)
  },
)

watch(
  () => [trip.stage.value, trip.error.value] as const,
  () => {
    if (trip.busy.value || trip.error.value) void scrollToEnd()
  },
)

onMounted(() => {
  void scrollToEnd(false)
})
</script>

<template>
  <div class="chat-view">
    <section class="chat-shell" aria-labelledby="chat-title">
      <h1 id="chat-title" class="sr-only">{{ heading }}</h1>
      <p class="sr-only" role="status" aria-live="polite">{{ statusAnnouncement }}</p>

      <header class="chat-presence">
        <span class="chat-presence__mark" aria-hidden="true"><BrandMark /></span>
        <div class="chat-presence__text">
          <p class="chat-presence__name">拾程</p>
          <p class="chat-presence__line" :class="`is-${presenceTone}`">
            <i aria-hidden="true" />{{ presenceLine }}
          </p>
        </div>
      </header>

      <div class="chat-stream">
        <div class="assistant-turn assistant-turn--intro">
          <span class="assistant-avatar" aria-hidden="true"><BrandMark /></span>
          <div class="assistant-turn__content">
            <div class="assistant-bubble">
              <p>嗨，我是拾程。想到什么就说什么——去哪儿、玩几天、和谁一起、预算多少，我边听边帮你排。</p>
              <p>不用一次说全，我也会追问。</p>
            </div>
          </div>
        </div>

        <article
          v-for="message in trip.messages.value"
          :key="message.id"
          class="user-message"
          aria-label="你的消息"
        >
          <p class="user-message__bubble">{{ message.text }}</p>
        </article>

        <div v-if="trip.busy.value" class="assistant-turn assistant-turn--progress">
          <span class="assistant-avatar" aria-hidden="true"><BrandMark /></span>
          <div class="assistant-turn__content">
            <ProgressCard
              :phase="trip.phase.value"
              :next-action="trip.nextAction.value"
              :done="trip.progressDone.value"
              :elapsed="trip.elapsed.value"
              :slow="trip.isSlow.value"
              :busy-notice="trip.busyNotice.value"
              :poll-notice="trip.pollNotice.value"
            />
          </div>
        </div>

        <div
          v-else-if="hasClarify && trip.clarify.value"
          class="assistant-turn assistant-turn--clarify"
        >
          <span class="assistant-avatar" aria-hidden="true"><BrandMark /></span>
          <div class="assistant-turn__content">
            <ClarifyCard
              :clarify="trip.clarify.value"
              :selected="trip.selectedClarifyAnswers.value"
              @toggle="trip.toggleClarifyAnswer"
            />
            <div class="clarify-reply">
              <p class="clarify-reply__label">补充回答</p>
              <MessageComposer
                v-model="trip.draft.value"
                variant="inline"
                placeholder="把答案写在这里，或再补一句…"
                aria-label="补充回答，点击发送会把选好的选项一起发给我"
                :allow-empty="clarifyHasSelection"
                @submit="trip.send()"
              />
              <p class="clarify-reply__hint">
                点选上面的选项后可以直接发送；还想补充，就写在输入框里，一起发我也行。
              </p>
            </div>
          </div>
        </div>

        <div v-else-if="trip.error.value" class="assistant-turn assistant-turn--error" role="alert">
          <span class="assistant-avatar" aria-hidden="true"><BrandMark /></span>
          <div class="assistant-turn__content">
            <section class="error-card">
              <p class="error-card__message">{{ trip.error.value.message }}</p>
              <p v-if="hasPendingSubmission" class="error-card__hint">
                刚才那条还没确认送到。点“重试发送”会沿用同一条消息编号，不会重复生成。
              </p>
              <p v-else-if="trip.hasRecoverablePoll.value" class="error-card__hint">
                行程还在后台排着，重新连上后我会继续更新，不用从头再说一遍。
              </p>
              <p v-else class="error-card__hint">
                前面聊的内容还在。把想法改一改，再从下面发一次就好。
              </p>
              <div class="error-card__actions">
                <button
                  v-if="hasPendingSubmission"
                  type="button"
                  class="btn btn--primary"
                  @click="trip.retryPendingSubmission()"
                >
                  重试发送
                  <span aria-hidden="true">→</span>
                </button>
                <button
                  v-else-if="trip.hasRecoverablePoll.value"
                  type="button"
                  class="btn btn--primary"
                  @click="trip.recoverPolling()"
                >
                  重新连接
                  <span aria-hidden="true">→</span>
                </button>
                <button
                  v-else
                  type="button"
                  class="btn btn--ghost"
                  @click="focusComposerAfterFailure"
                >
                  去修改想法
                </button>
              </div>
            </section>
          </div>
        </div>

        <span ref="streamEnd" class="chat-stream__end" aria-hidden="true" />
      </div>

      <footer v-if="showBottomComposer" class="chat-dock">
        <div class="chat-composer">
          <MessageComposer
            ref="composerRef"
            v-model="trip.draft.value"
            variant="inline"
            :placeholder="composerPlaceholder"
            :busy="trip.busy.value"
            aria-label="继续说你的行程想法"
            @submit="trip.send()"
          />
          <p class="chat-composer__hint">
            <template v-if="trip.busy.value">正在排行程，等结果出来再继续改也不迟。</template>
            <template v-else>Enter 发送，Shift + Enter 换行。说错了也没关系，后面随时能调整。</template>
          </p>
        </div>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.chat-view {
  min-height: calc(100vh - 76px);
  padding: 0 24px;
  background:
    radial-gradient(760px 360px at 10% 0%, rgba(74, 110, 210, 0.07), transparent 72%),
    radial-gradient(680px 360px at 92% 8%, rgba(62, 164, 229, 0.06), transparent 70%),
    var(--canvas);
}

.chat-shell {
  display: flex;
  flex-direction: column;
  width: min(760px, 100%);
  min-height: calc(100vh - 76px);
  margin: 0 auto;
  padding: 10px 0 28px;
}

/* 对话页只保留一条安静的在线状态，不再用大标题和卡片把对话切开。 */
.chat-presence {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 4px 20px;
}

.chat-presence__mark {
  display: grid;
  flex: 0 0 36px;
  width: 36px;
  height: 36px;
  place-items: center;
  border-radius: 11px;
  background: linear-gradient(150deg, #7592e3, #2f4682);
  color: #fff;
  box-shadow: 0 10px 18px -10px rgba(58, 89, 174, 0.75);
}

.chat-presence__mark :deep(svg) {
  width: 25px;
  height: 25px;
}

.chat-presence__text {
  min-width: 0;
}

.chat-presence__name {
  margin: 0;
  color: var(--ink);
  font-size: 16px;
  font-weight: 750;
  letter-spacing: 0.02em;
  line-height: 1.35;
}

.chat-presence__line {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 3px 0 0;
  color: #7D8792;
  font-size: 12.5px;
  line-height: 1.6;
}

.chat-presence__line i {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #72B79B;
}

.chat-presence__line.is-working i {
  background: var(--teal);
  box-shadow: 0 0 0 4px rgba(74, 110, 210, 0.13);
  animation: presence-pulse 1.6s ease-in-out infinite;
}

.chat-presence__line.is-waiting i {
  background: #D9A441;
}

.chat-presence__line.is-error i {
  background: #D8664B;
}

.chat-stream {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 22px;
  min-height: 240px;
  padding: 8px 0 26px;
}

.chat-stream__end {
  display: block;
  height: 1px;
  scroll-margin-bottom: 28px;
}

.assistant-turn {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr);
  align-items: start;
  gap: 10px;
  width: 100%;
  min-width: 0;
  animation: message-in 0.3s ease both;
}

.assistant-avatar {
  display: grid;
  width: 34px;
  height: 34px;
  margin-top: 1px;
  place-items: center;
  border-radius: 12px;
  background: linear-gradient(145deg, #7592E3 0%, #4A6ED2 100%);
  color: #fff;
  box-shadow: 0 10px 18px -12px rgba(26, 35, 48, 0.65);
}

.assistant-avatar :deep(svg) {
  width: 21px;
  height: 21px;
}

.assistant-turn__content {
  min-width: 0;
  width: 100%;
}

.assistant-bubble {
  justify-self: start;
  width: fit-content;
  max-width: min(94%, 580px);
  padding: 16px 20px;
  border: 1px solid rgba(255, 255, 255, 0.95);
  border-radius: 5px 20px 20px 20px;
  background: #fff;
  color: var(--ink-2);
  font-size: 14.5px;
  line-height: 1.85;
  box-shadow: var(--shadow-soft);
}

.assistant-bubble p {
  margin: 0;
}

.assistant-bubble p + p {
  margin-top: 3px;
  color: #6F7A87;
  font-size: 14px;
}

.user-message {
  display: flex;
  justify-content: flex-end;
  width: 100%;
  animation: message-in 0.26s ease both;
}

.user-message__bubble {
  max-width: min(82%, 560px);
  margin: 0;
  padding: 13px 20px;
  border: 1px solid rgba(255, 255, 255, 0.9);
  border-radius: 20px 20px 5px 20px;
  background: linear-gradient(135deg, #f1f3fb, #eaf4fc);
  color: var(--ink);
  font-size: 14.5px;
  font-weight: 500;
  line-height: 1.7;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  box-shadow: var(--shadow-soft);
}

/* 进度直接作为助手的一段话出现，步骤保留，外层的卡片壳全部退掉。 */
.assistant-turn--progress .assistant-turn__content {
  padding-top: 2px;
}

.assistant-turn--progress :deep(.progress-card.surface-card) {
  padding: 0;
  overflow: visible;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.assistant-turn--progress :deep(.progress-card::before) {
  display: none;
}

.assistant-turn--progress :deep(.progress-card__head) {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.assistant-turn--progress :deep(.progress-card__orbit) {
  display: none;
}

.assistant-turn--progress :deep(.progress-card__heading) {
  flex: 1;
  min-width: 0;
}

.assistant-turn--progress :deep(.progress-card__heading .eyebrow) {
  display: none;
}

.assistant-turn--progress :deep(.progress-card__title) {
  margin: 0;
  color: var(--ink);
  font-size: clamp(18px, 2.8vw, 21px);
  font-weight: 720;
  letter-spacing: -0.2px;
  line-height: 1.5;
}

.assistant-turn--progress :deep(.progress-card__elapsed) {
  flex: none;
  margin-left: auto;
  padding: 3px 9px;
  border-radius: 999px;
  background: rgba(26, 35, 48, 0.1);
  color: #394D94;
  font-size: 11.5px;
}

.assistant-turn--progress :deep(.progress-card__lead) {
  margin: 6px 0 0;
  padding: 0;
  color: #66717F;
  font-size: 14px;
  line-height: 1.8;
}

.assistant-turn--progress :deep(.progress-card__lead.is-slow) {
  color: #475586;
}

.assistant-turn--progress :deep(.progress-steps) {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 15px 0 0;
  padding: 0;
  list-style: none;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.assistant-turn--progress :deep(.progress-step) {
  display: flex;
  align-items: center;
  gap: 9px;
  margin: 0;
  padding: 0;
  color: #4A5563;
  font-size: 13.5px;
  line-height: 1.65;
}

.assistant-turn--progress :deep(.progress-step__mark) {
  flex: 0 0 18px;
  width: 18px;
  height: 18px;
}

.assistant-turn--progress :deep(.progress-step.is-done) {
  color: #8A94A1;
}

.assistant-turn--progress :deep(.progress-step.is-current) {
  color: var(--ink);
  font-weight: 650;
}

.assistant-turn--progress :deep(.progress-step__mark .spinner) {
  width: 14px;
  height: 14px;
}

.assistant-turn--progress :deep(.progress-card__note) {
  margin: 12px 0 0;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  color: #49547F;
  font-size: 12.5px;
  line-height: 1.75;
}

.assistant-turn--progress :deep(.progress-card__foot) {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin: 13px 0 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: #96A0AC;
  font-size: 12.5px;
  line-height: 1.7;
}

/* 追问：保留原来的选项逻辑与可访问结构，只留问题、轻分隔和胶囊。 */
.assistant-turn--clarify :deep(.clarify.surface-card) {
  padding: 0;
  overflow: visible;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.assistant-turn--clarify :deep(.clarify__head) {
  display: block;
  margin: 0;
}

.assistant-turn--clarify :deep(.clarify__avatar),
.assistant-turn--clarify :deep(.clarify__head .eyebrow),
.assistant-turn--clarify :deep(.clarify__tip) {
  display: none;
}

.assistant-turn--clarify :deep(.clarify__title) {
  margin: 0;
  color: var(--ink);
  font-size: clamp(18px, 2.8vw, 21px);
  font-weight: 720;
  letter-spacing: -0.2px;
  line-height: 1.5;
}

.assistant-turn--clarify :deep(.clarify__lead) {
  margin: 6px 0 0;
  color: #66717F;
  font-size: 14px;
  line-height: 1.8;
}

.assistant-turn--clarify :deep(.clarify__questions) {
  display: flex;
  flex-direction: column;
  gap: 0;
  margin: 16px 0 0;
  padding: 0;
  list-style: none;
}

.assistant-turn--clarify :deep(.slot) {
  display: block;
  margin: 0;
  padding: 13px 0 12px;
  border: 0;
  border-top: 1px solid rgba(210, 222, 248, 0.62);
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.assistant-turn--clarify :deep(.slot:last-child) {
  border-bottom: 1px solid rgba(210, 222, 248, 0.62);
}

.assistant-turn--clarify :deep(.slot__head) {
  display: flex;
  align-items: flex-start;
  gap: 9px;
}

.assistant-turn--clarify :deep(.slot__index) {
  flex: none;
  padding-top: 1px;
  color: #5269BC;
  font-size: 11.5px;
  font-weight: 650;
  letter-spacing: 0.02em;
}

.assistant-turn--clarify :deep(.slot__text) {
  margin: 0;
  color: var(--ink);
  font-size: 15px;
  font-weight: 600;
  line-height: 1.65;
}

.assistant-turn--clarify :deep(.slot__options) {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 10px 0 0 27px;
}

.assistant-turn--clarify :deep(.choice) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-height: 34px;
  padding: 6px 13px;
  border: 1px solid #D6D9E0;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.72);
  color: #475467;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.4;
  box-shadow: none;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    color 0.16s ease;
}

.assistant-turn--clarify :deep(.choice:hover) {
  border-color: #AAB7DA;
  background: #F4F6FC;
  color: #394981;
}

.assistant-turn--clarify :deep(.choice.is-picked) {
  border-color: #9FB4E8;
  background: #ECF0F9;
  color: #384A8A;
  font-weight: 650;
}

.assistant-turn--clarify :deep(.choice svg) {
  width: 13px;
  height: 13px;
}

.assistant-turn--clarify :deep(.slot__free) {
  margin: 8px 0 0 27px;
  color: #919BA7;
  font-size: 12.5px;
  line-height: 1.65;
}

.clarify-reply {
  width: 100%;
  margin-top: 16px;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.clarify-reply__label {
  display: none;
}

.clarify-reply :deep(.composer) {
  border: 1px solid #D9DBE2;
  border-radius: 22px;
  background: #fff;
  box-shadow: 0 18px 34px -30px rgba(26, 35, 48, 0.34);
}

.clarify-reply :deep(.composer:focus-within) {
  border-color: #A4B2D9;
  box-shadow:
    0 0 0 4px rgba(26, 35, 48, 0.08),
    0 18px 34px -30px rgba(26, 35, 48, 0.34);
}

.clarify-reply :deep(.composer--inline .composer__input) {
  min-height: 48px;
  padding: 13px 54px 13px 18px;
  font-size: 14.5px;
}

.clarify-reply :deep(.composer--inline .composer__send) {
  right: 6px;
  bottom: 6px;
  width: 38px;
  height: 38px;
}

.clarify-reply__hint {
  margin: 8px 0 0;
  color: #96A0AC;
  font-size: 12px;
  line-height: 1.65;
  text-align: center;
}

/* 出错时也只是助手语气的一段话，不再另起标题和警示牌。 */
.error-card {
  width: fit-content;
  max-width: min(100%, 580px);
  margin: 0;
  padding: 14px 18px 15px;
  border: 0;
  border-radius: 6px 20px 20px 20px;
  background: #EFF2FA;
  box-shadow: 0 16px 36px -32px rgba(26, 35, 48, 0.4);
}

.error-card__message {
  margin: 0;
  color: var(--ink);
  font-size: 15.5px;
  font-weight: 600;
  line-height: 1.8;
}

.error-card__hint {
  margin: 7px 0 0;
  color: #666872;
  font-size: 13.5px;
  line-height: 1.75;
}

.error-card__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
}

.error-card__actions .btn {
  min-height: 36px;
  padding: 7px 14px;
  border-radius: 12px;
  font-size: 13px;
  box-shadow: none;
}

.error-card__actions .btn--ghost {
  border: 1px solid #BDC6E0;
  background: rgba(255, 255, 255, 0.72);
  color: #3C4A7D;
}

.chat-dock {
  position: sticky;
  bottom: 0;
  z-index: 8;
  margin-top: auto;
  padding: 12px 0 4px;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0) 0%, rgba(255, 255, 255, 0.94) 26%, var(--canvas) 100%);
}

.chat-composer {
  width: 100%;
}

.chat-composer :deep(.composer) {
  border: 1px solid #D7D9E0;
  border-radius: 26px;
  background: #fff;
  box-shadow:
    0 24px 50px -34px rgba(26, 35, 48, 0.45),
    0 2px 6px rgba(26, 35, 48, 0.04);
}

.chat-composer :deep(.composer:focus-within) {
  border-color: #A4B2D9;
  box-shadow:
    0 0 0 4px rgba(26, 35, 48, 0.08),
    0 24px 50px -34px rgba(26, 35, 48, 0.45);
}

.chat-composer :deep(.composer--inline .composer__input) {
  min-height: 52px;
  padding: 15px 60px 15px 20px;
  font-size: 15px;
  line-height: 1.65;
}

.chat-composer :deep(.composer--inline .composer__send) {
  right: 8px;
  bottom: 8px;
  width: 42px;
  height: 42px;
}

.chat-composer__hint {
  margin: 9px 0 0;
  padding: 0 10px;
  color: #96A0AC;
  font-size: 12px;
  line-height: 1.6;
  text-align: center;
}

@keyframes message-in {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes presence-pulse {
  0%,
  100% {
    opacity: 0.55;
    transform: scale(0.9);
  }
  50% {
    opacity: 1;
    transform: scale(1);
  }
}

@media (max-width: 560px) {
  .chat-view {
    padding: 0 14px;
  }

  .chat-shell {
    padding-top: 4px;
    padding-bottom: 16px;
  }

  .chat-presence {
    gap: 10px;
    padding: 8px 2px 16px;
  }

  .chat-presence__mark {
    flex-basis: 36px;
    width: 36px;
    height: 36px;
    border-radius: 12px;
  }

  .chat-presence__mark :deep(svg) {
    width: 22px;
    height: 22px;
  }

  .chat-stream {
    gap: 18px;
    padding-bottom: 20px;
  }

  .assistant-turn {
    grid-template-columns: 30px minmax(0, 1fr);
    gap: 8px;
  }

  .assistant-avatar {
    width: 30px;
    height: 30px;
    border-radius: 10px;
  }

  .assistant-avatar :deep(svg) {
    width: 18px;
    height: 18px;
  }

  .assistant-bubble {
    max-width: 100%;
    padding: 11px 15px 12px;
    font-size: 14.5px;
  }

  .user-message__bubble {
    max-width: 86%;
    padding: 11px 15px;
    font-size: 14.5px;
  }

  .assistant-turn--progress :deep(.progress-card__title),
  .assistant-turn--clarify :deep(.clarify__title) {
    font-size: 18px;
  }

  .assistant-turn--progress :deep(.progress-card__lead),
  .assistant-turn--clarify :deep(.clarify__lead) {
    font-size: 13.5px;
  }

  .assistant-turn--progress :deep(.progress-step) {
    align-items: flex-start;
    font-size: 13px;
  }

  .assistant-turn--clarify :deep(.slot) {
    padding: 12px 0 11px;
  }

  .assistant-turn--clarify :deep(.slot__text) {
    font-size: 14.5px;
  }

  .assistant-turn--clarify :deep(.slot__options),
  .assistant-turn--clarify :deep(.slot__free) {
    margin-left: 0;
  }

  .assistant-turn--clarify :deep(.choice) {
    min-height: 36px;
    padding: 6px 13px;
  }

  .error-card {
    padding: 13px 15px 14px;
  }

  .error-card__message {
    font-size: 15px;
  }

  .chat-dock {
    padding-top: 10px;
  }

  .chat-composer :deep(.composer--inline .composer__input) {
    padding: 13px 54px 13px 17px;
    font-size: 14.5px;
    min-height: 48px;
  }

  .chat-composer :deep(.composer--inline .composer__send) {
    right: 6px;
    bottom: 6px;
    width: 38px;
    height: 38px;
  }

  .chat-composer__hint {
    font-size: 11.5px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .assistant-turn,
  .user-message,
  .chat-presence__line.is-working i {
    animation: none;
  }
}
</style>
