<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    disabled?: boolean
    busy?: boolean
    variant?: 'hero' | 'inline'
    ariaLabel?: string
    autofocus?: boolean
    maxlength?: number
    /** 追问阶段可能只点了快捷选项，此时输入框为空也应允许提交。 */
    allowEmpty?: boolean
  }>(),
  {
    placeholder: '',
    disabled: false,
    busy: false,
    variant: 'hero',
    ariaLabel: '说说你的旅行想法',
    autofocus: false,
    maxlength: 2000,
    allowEmpty: false,
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: string]
  submit: []
}>()

const textareaRef = ref<HTMLTextAreaElement | null>(null)
const composing = ref(false)

const trimmed = computed(() => props.modelValue.trim())
const canSend = computed(
  () => (trimmed.value.length > 0 || props.allowEmpty) && props.modelValue.length <= props.maxlength,
)
const showCount = computed(() => props.modelValue.length >= props.maxlength - 200)

function resize(): void {
  const el = textareaRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 168)}px`
  el.style.overflowY = el.scrollHeight > 168 ? 'auto' : 'hidden'
}

function onInput(event: Event): void {
  emit('update:modelValue', (event.target as HTMLTextAreaElement).value)
  resize()
}

function submit(): void {
  if (props.disabled || props.busy || !canSend.value) return
  emit('submit')
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Enter' || event.shiftKey || composing.value || event.isComposing) return
  event.preventDefault()
  submit()
}

function focus(): void {
  textareaRef.value?.focus()
}

watch(
  () => props.modelValue,
  () => void nextTick(resize),
)

onMounted(() => {
  resize()
  if (props.autofocus) focus()
})

defineExpose({ focus })
</script>

<template>
  <div class="composer-wrap" :class="`composer-wrap--${variant}`">
    <form class="composer" :class="[`composer--${variant}`, { 'is-busy': busy }]" @submit.prevent="submit">
      <label class="sr-only" for="trip-message">{{ ariaLabel }}</label>
      <textarea
        id="trip-message"
        ref="textareaRef"
        class="composer__input"
        :value="modelValue"
        :placeholder="placeholder"
        :maxlength="maxlength"
        rows="1"
        enterkeyhint="send"
        :disabled="disabled"
        :aria-label="ariaLabel"
        @input="onInput"
        @keydown="onKeydown"
        @compositionstart="composing = true"
        @compositionend="composing = false"
      />
      <button
        type="submit"
        class="composer__send"
        :disabled="disabled || busy || !canSend"
        :aria-label="busy ? '正在排行程' : '发送'"
      >
        <span v-if="busy" class="spinner spinner--light spinner--sm" aria-hidden="true" />
        <svg v-else class="composer__arrow" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M12 19V5M6.5 10.5 12 5l5.5 5.5" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    </form>
    <div v-if="variant === 'hero'" class="composer-wrap__meta">
      <span>不知道从哪说起也没关系，先讲想去哪儿、玩几天。</span>
      <span v-if="showCount" class="composer-wrap__count mono">{{ modelValue.length }}/{{ maxlength }}</span>
      <span v-else class="composer-wrap__keys">Enter 发送 · Shift + Enter 换行</span>
    </div>
  </div>
</template>

<style scoped>
.composer-wrap {
  width: 100%;
}

.composer {
  position: relative;
  display: flex;
  align-items: flex-end;
  background: #fff;
  border: 1px solid var(--line);
  box-shadow: 0 20px 42px -30px rgba(31, 41, 55, 0.4);
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.composer:focus-within {
  border-color: #f5b89b;
  box-shadow:
    0 0 0 4px rgba(255, 122, 69, 0.1),
    0 22px 42px -30px rgba(31, 41, 55, 0.42);
}

.composer--hero {
  border-radius: 24px;
  padding: 0;
}

.composer--inline {
  border-radius: 20px;
  box-shadow: var(--shadow-soft);
}

.composer__input {
  display: block;
  width: 100%;
  min-height: 28px;
  max-height: 168px;
  border: 0;
  outline: 0;
  resize: none;
  background: transparent;
  color: var(--ink);
  line-height: 1.65;
  overflow-y: hidden;
}

.composer__input::placeholder {
  color: var(--muted);
  opacity: 1;
}

.composer__input:disabled {
  opacity: 0.62;
}

.composer--hero .composer__input {
  min-height: 64px;
  padding: 19px 76px 19px 24px;
  font-size: 15.5px;
}

.composer--inline .composer__input {
  padding: 14px 60px 14px 18px;
  font-size: 14px;
}

.composer__send {
  position: absolute;
  right: 11px;
  bottom: 11px;
  display: inline-grid;
  place-items: center;
  width: 44px;
  height: 44px;
  padding: 0;
  border-radius: 50%;
  color: #fff;
  background: var(--orange);
  box-shadow: 0 10px 20px -10px rgba(233, 97, 43, 0.8);
  transition:
    background-color 0.18s ease,
    transform 0.18s ease,
    opacity 0.18s ease;
}

.composer--inline .composer__send {
  width: 40px;
  height: 40px;
  right: 8px;
  bottom: 8px;
}

.composer__send:hover:not(:disabled) {
  background: var(--orange-deep);
  transform: translateY(-1px);
}

.composer__send:disabled {
  color: #fff;
  background: #c5ccd4;
  box-shadow: none;
}

.composer.is-busy .composer__send:disabled {
  background: var(--orange);
  opacity: 0.82;
}

.composer__arrow {
  width: 20px;
  height: 20px;
}

.composer-wrap__meta {
  display: flex;
  padding: 10px 6px 0;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--muted);
}

.composer-wrap__keys,
.composer-wrap__count {
  flex: 0 0 auto;
  white-space: nowrap;
}

.composer-wrap__count {
  color: var(--orange-deep);
}

@media (max-width: 560px) {
  .composer-wrap__keys {
    display: none;
  }

  .composer--hero .composer__input {
    padding-left: 18px;
    padding-right: 68px;
    font-size: 15px;
  }
}
</style>
