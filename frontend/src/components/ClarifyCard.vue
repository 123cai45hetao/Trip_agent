<script setup lang="ts">
import { computed } from 'vue'

import { clarifyOptions } from '@/domain/clarifyOptions'
import type { ClarifyPayload } from '@/types/api'

const props = defineProps<{
  clarify: ClarifyPayload
  selected: Record<string, string>
}>()

const emit = defineEmits<{
  toggle: [field: string, value: string]
}>()

const questions = computed(() =>
  props.clarify.questions.map((question) => ({
    ...question,
    options: clarifyOptions(question.field),
  })),
)

function pick(field: string, value: string): void {
  emit('toggle', field, value)
}
</script>

<template>
  <section class="clarify surface-card" aria-labelledby="clarify-title">
    <header class="clarify__head">
      <div class="clarify__avatar" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none">
          <path
            d="M5 11.5c0-4 3-7.1 7-7.1s7 3.1 7 7.1-3 7.1-7 7.1c-.9 0-1.8-.15-2.6-.44L5 20l1.1-3.2A6.8 6.8 0 0 1 5 11.5Z"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linejoin="round"
          />
          <path d="M9 11.8h.01M12 11.8h.01M15 11.8h.01" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" />
        </svg>
      </div>
      <div>
        <p class="eyebrow eyebrow--orange">再对齐一下，就能开排</p>
        <h2 id="clarify-title" class="clarify__title">
          还差几项，想跟您确认一下（第 {{ clarify.round }}/{{ clarify.max_rounds }} 轮）
        </h2>
      </div>
    </header>

    <p class="clarify__lead">点选下面的快捷回答，或在下方补充框里一次说全。不想点也行，直接打字最自由。</p>

    <ol class="clarify__questions">
      <li v-for="(question, index) in questions" :key="`${question.field}-${index}`" class="slot">
        <div class="slot__head">
          <span class="slot__index mono" aria-hidden="true">{{ String(index + 1).padStart(2, '0') }}</span>
          <p class="slot__text">{{ question.text }}</p>
        </div>
        <div v-if="question.options.length" class="slot__options">
          <button
            v-for="option in question.options"
            :key="option.value"
            type="button"
            class="choice"
            :class="{ 'is-picked': selected[question.field] === option.value }"
            :aria-pressed="selected[question.field] === option.value"
            @click="pick(question.field, option.value)"
          >
            <span>{{ option.label }}</span>
            <svg v-if="selected[question.field] === option.value" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <path d="m3.5 8.2 2.6 2.6 6.4-6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
        </div>
        <p v-else class="slot__free">这个由你来说，写在下面的输入框里就好。</p>
      </li>
    </ol>

    <p class="clarify__tip">
      <svg viewBox="0 0 18 18" fill="none" aria-hidden="true">
        <circle cx="9" cy="9" r="7" stroke="currentColor" stroke-width="1.5" />
        <path d="M9 8v4M9 5.5v.1" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
      </svg>
      选好的答案会和补充内容合成一条消息发出，不会替你改动任何一个字。
    </p>
  </section>
</template>

<style scoped>
.clarify {
  padding: 28px 30px 26px;
  border-radius: 24px;
  background:
    radial-gradient(340px 170px at 100% 0%, rgba(255, 122, 69, 0.09), transparent 72%),
    #fff;
  animation: rise-in 0.28s ease both;
}

.clarify__head {
  display: flex;
  align-items: flex-start;
  gap: 14px;
}

.clarify__avatar {
  display: grid;
  flex: 0 0 auto;
  width: 44px;
  height: 44px;
  place-items: center;
  color: var(--orange-deep);
  background: var(--orange-soft);
  border-radius: 15px;
}

.clarify__avatar svg {
  width: 25px;
  height: 25px;
}

.clarify__title {
  margin-top: 4px;
  font-size: clamp(19px, 2.3vw, 24px);
  font-weight: 720;
  line-height: 1.45;
  letter-spacing: -0.02em;
}

.clarify__lead {
  margin-top: 14px;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--ink-2);
}

.clarify__questions {
  display: grid;
  gap: 12px;
  margin-top: 20px;
}

.slot {
  padding: 15px 16px;
  background: #fbfbf9;
  border: 1px solid var(--line);
  border-radius: 16px;
}

.slot__head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.slot__index {
  flex: 0 0 auto;
  margin-top: 1px;
  padding: 2px 6px;
  font-size: 10.5px;
  line-height: 1.5;
  color: var(--orange-ink);
  background: var(--orange-soft);
  border-radius: 6px;
}

.slot__text {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.7;
  color: var(--ink);
}

.slot__options {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
  padding-left: 33px;
}

.choice {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 36px;
  padding: 7px 13px;
  font-size: 12.5px;
  line-height: 1.3;
  color: var(--ink-2);
  background: #fff;
  border: 1px solid var(--line);
  border-radius: var(--radius-pill);
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    color 0.16s ease,
    transform 0.16s ease;
}

.choice:hover {
  color: var(--ink);
  border-color: #f0bfa6;
  transform: translateY(-1px);
}

.choice.is-picked {
  font-weight: 600;
  color: var(--orange-ink);
  background: var(--orange-soft);
  border-color: #f4b08c;
}

.choice svg {
  width: 13px;
  height: 13px;
}

.slot__free {
  margin-top: 8px;
  padding-left: 33px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--muted);
}

.clarify__tip {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-top: 16px;
  font-size: 12px;
  line-height: 1.65;
  color: var(--muted);
}

.clarify__tip svg {
  flex: 0 0 auto;
  width: 15px;
  height: 15px;
  margin-top: 2px;
}

@media (max-width: 560px) {
  .clarify {
    padding: 22px 17px 20px;
    border-radius: 20px;
  }

  .clarify__avatar {
    width: 38px;
    height: 38px;
    border-radius: 13px;
  }

  .clarify__title {
    font-size: 18px;
  }

  .slot {
    padding: 13px;
  }

  .slot__options,
  .slot__free {
    padding-left: 0;
  }
}
</style>
