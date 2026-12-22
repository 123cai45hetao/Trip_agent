<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps<{
  url: string
  title: string
}>()

const emit = defineEmits<{
  close: []
  preview: []
}>()

const dialogRef = ref<HTMLDialogElement | null>(null)
const linkInput = ref<HTMLInputElement | null>(null)
const copyState = ref<'idle' | 'copied' | 'failed'>('idle')
let copyResetTimer: ReturnType<typeof setTimeout> | null = null

const copyLabel = computed(() => {
  if (copyState.value === 'copied') return '已复制'
  if (copyState.value === 'failed') return '请手动复制'
  return '复制链接'
})

function close(): void {
  dialogRef.value?.close()
  emit('close')
}

function onBackdrop(event: MouseEvent): void {
  if (event.target === dialogRef.value) close()
}

async function copyLink(): Promise<void> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(props.url)
    } else {
      throw new Error('clipboard unavailable')
    }
    copyState.value = 'copied'
  } catch {
    try {
      linkInput.value?.focus()
      linkInput.value?.select()
      const ok = document.execCommand?.('copy')
      if (!ok) throw new Error('copy command failed')
      copyState.value = 'copied'
    } catch {
      copyState.value = 'failed'
      linkInput.value?.focus()
      linkInput.value?.select()
    }
  }
  if (copyResetTimer) clearTimeout(copyResetTimer)
  copyResetTimer = setTimeout(() => {
    copyState.value = 'idle'
  }, 2400)
}

function preview(): void {
  emit('preview')
  close()
}

onMounted(() => {
  dialogRef.value?.showModal()
  void nextTick(() => linkInput.value?.focus())
})

onBeforeUnmount(() => {
  if (copyResetTimer) clearTimeout(copyResetTimer)
  if (dialogRef.value?.open) dialogRef.value.close()
})
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialogRef"
      class="share-dialog"
      aria-labelledby="share-dialog-title"
      @close="emit('close')"
      @click="onBackdrop"
    >
      <button type="button" class="share-dialog__close" aria-label="关闭分享弹窗" @click="close">×</button>
      <p class="share-dialog__eyebrow">分享行程</p>
      <h2 id="share-dialog-title">{{ props.title }}</h2>
      <p class="share-dialog__desc">
        别人打开链接只能看到每天的安排和天气；预算、住宿、提醒、出处与聊天内容不会展示。
      </p>
      <label class="share-dialog__label" for="share-link">分享链接</label>
      <input
        id="share-link"
        ref="linkInput"
        class="share-dialog__link"
        type="text"
        :value="props.url"
        readonly
        @focus="($event.target as HTMLInputElement).select()"
      />
      <p v-if="copyState === 'failed'" class="share-dialog__hint" role="status">
        浏览器没有允许自动复制，链接已选中，手动复制一下就好。
      </p>
      <div class="share-dialog__actions">
        <button type="button" class="btn btn--ghost" @click="copyLink">{{ copyLabel }}</button>
        <button type="button" class="btn btn--dark" @click="preview">打开分享页预览</button>
      </div>
      <p class="share-dialog__foot">链接只包含这趟行程的公开内容，请只发给愿意看到它的人。</p>
    </dialog>
  </Teleport>
</template>

<style scoped>
.share-dialog {
  width: min(480px, calc(100vw - 32px));
  border: 1px solid var(--line);
  border-radius: 24px;
  padding: 28px;
  color: var(--ink);
  background: #fffdf9;
  box-shadow: 0 28px 80px rgba(35, 30, 24, 0.24);
}
.share-dialog::backdrop {
  background: rgba(24, 24, 27, 0.44);
  backdrop-filter: blur(3px);
}
.share-dialog__close {
  position: absolute;
  top: 14px;
  right: 16px;
  width: 32px;
  height: 32px;
  border: 0;
  border-radius: 50%;
  color: var(--muted);
  background: transparent;
  font-size: 22px;
  line-height: 1;
  cursor: pointer;
}
.share-dialog__close:hover {
  background: rgba(32, 36, 43, 0.06);
  color: var(--ink);
}
.share-dialog__eyebrow {
  margin: 0 0 6px;
  color: var(--orange-deep);
  font: 700 11px/1.4 var(--font-mono);
  letter-spacing: 0.1em;
}
.share-dialog h2 {
  margin: 0;
  font-size: 23px;
  letter-spacing: -0.03em;
}
.share-dialog__desc {
  margin: 12px 0 20px;
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.75;
}
.share-dialog__label {
  display: block;
  margin-bottom: 6px;
  color: var(--muted);
  font-size: 11px;
  font-weight: 650;
}
.share-dialog__link {
  width: 100%;
  border: 1px solid var(--line);
  border-radius: 11px;
  padding: 10px 11px;
  color: var(--ink-2);
  background: #f7f4ee;
  font: 12px/1.5 var(--font-mono);
}
.share-dialog__link:focus {
  outline: 2px solid var(--orange);
  outline-offset: 1px;
}
.share-dialog__hint {
  margin: 8px 0 0;
  color: #b85c1e;
  font-size: 12px;
}
.share-dialog__actions {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 9px;
  margin-top: 18px;
}
.share-dialog__foot {
  margin: 16px 0 0;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.65;
}
@media (max-width: 480px) {
  .share-dialog {
    padding: 24px 20px 20px;
  }
  .share-dialog__actions {
    flex-direction: column-reverse;
  }
  .share-dialog__actions .btn {
    width: 100%;
  }
}
</style>
