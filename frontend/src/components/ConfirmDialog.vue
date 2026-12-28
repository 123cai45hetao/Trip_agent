<script setup lang="ts">
import { onMounted, ref } from 'vue'

const props = withDefaults(
  defineProps<{
    title: string
    message: string
    confirmLabel?: string
    busy?: boolean
    danger?: boolean
  }>(),
  {
    confirmLabel: '确认',
    busy: false,
    danger: false,
  },
)

const emit = defineEmits<{
  confirm: []
  close: []
}>()

const dialogRef = ref<HTMLDialogElement | null>(null)
const confirmRef = ref<HTMLButtonElement | null>(null)

function close(): void {
  dialogRef.value?.close()
}

function confirm(): void {
  if (props.busy) return
  emit('confirm')
}

function onBackdrop(event: MouseEvent): void {
  if (event.target === dialogRef.value && !props.busy) close()
}

onMounted(() => {
  dialogRef.value?.showModal()
  confirmRef.value?.focus()
})
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialogRef"
      class="confirm-dialog"
      aria-labelledby="confirm-dialog-title"
      @close="emit('close')"
      @click="onBackdrop"
    >
      <h2 id="confirm-dialog-title">{{ props.title }}</h2>
      <p class="confirm-dialog__message">{{ props.message }}</p>
      <div class="confirm-dialog__actions">
        <button type="button" class="confirm-dialog__btn" :disabled="props.busy" @click="close">先不</button>
        <button
          ref="confirmRef"
          type="button"
          class="confirm-dialog__btn confirm-dialog__btn--primary"
          :class="{ 'confirm-dialog__btn--danger': props.danger }"
          :disabled="props.busy"
          @click="confirm"
        >
          {{ props.busy ? '处理中…' : props.confirmLabel }}
        </button>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.confirm-dialog {
  width: min(400px, calc(100vw - 32px));
  padding: 24px 24px 20px;
  border: 1px solid var(--line);
  border-radius: 22px;
  color: var(--ink);
  background: #fffdf9;
  box-shadow: 0 28px 80px rgba(35, 30, 24, 0.24);
}

.confirm-dialog::backdrop {
  background: rgba(24, 24, 27, 0.44);
  backdrop-filter: blur(3px);
}

.confirm-dialog h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 750;
  letter-spacing: -0.02em;
}

.confirm-dialog__message {
  margin: 10px 0 0;
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.75;
  overflow-wrap: anywhere;
}

.confirm-dialog__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 20px;
}

.confirm-dialog__btn {
  min-height: 38px;
  padding: 0 16px;
  border-radius: 999px;
  border: 1px solid rgba(32, 36, 43, 0.12);
  background: rgba(255, 255, 255, 0.8);
  color: var(--ink-2);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 650;
  cursor: pointer;
  transition: background 0.18s ease, border-color 0.18s ease, color 0.18s ease;
}

.confirm-dialog__btn:hover:not(:disabled) {
  background: #fff;
  border-color: var(--orange-soft);
}

.confirm-dialog__btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.confirm-dialog__btn--primary {
  border-color: var(--orange);
  background: var(--orange);
  color: #fff;
}

.confirm-dialog__btn--primary:hover:not(:disabled) {
  background: var(--orange-deep);
  border-color: var(--orange-deep);
}

.confirm-dialog__btn--danger {
  border-color: var(--danger);
  background: var(--danger);
}

.confirm-dialog__btn--danger:hover:not(:disabled) {
  background: #b03d26;
  border-color: #b03d26;
}

.confirm-dialog__btn:focus-visible {
  outline: 2px solid var(--orange);
  outline-offset: 2px;
}
</style>
