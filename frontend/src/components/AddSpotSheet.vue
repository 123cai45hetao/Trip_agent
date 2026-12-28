<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'

import type { EditOptionCandidate } from '@/types/api'

const props = defineProps<{
  day: number
  positionLabel: string
  candidates: EditOptionCandidate[]
  loading?: boolean
  error?: string | null
}>()

const emit = defineEmits<{
  close: []
  pick: [poiId: string]
}>()

const dialogRef = ref<HTMLDialogElement | null>(null)
const pickedId = ref<string | null>(null)

function close(): void {
  if (pickedId.value) return
  dialogRef.value?.close()
}

function pick(candidate: EditOptionCandidate): void {
  if (props.loading || pickedId.value) return
  pickedId.value = candidate.poi_id
  emit('pick', candidate.poi_id)
}

function onBackdrop(event: MouseEvent): void {
  if (event.target === dialogRef.value) close()
}

onMounted(() => {
  dialogRef.value?.showModal()
  void nextTick(() => dialogRef.value?.querySelector<HTMLElement>('.add-sheet__item')?.focus())
})
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialogRef"
      class="add-sheet"
      aria-labelledby="add-sheet-title"
      @close="emit('close')"
      @click="onBackdrop"
    >
      <button type="button" class="add-sheet__close" aria-label="关闭添加地点" @click="close">×</button>
      <p class="add-sheet__eyebrow">DAY {{ props.day }} · 添加地点</p>
      <h2 id="add-sheet-title">把哪个地方加进行程？</h2>
      <p class="add-sheet__desc">
        只能从已核实、还没排进行程也没被排除的景点里选；会插到「{{ props.positionLabel }}」，不会自动重排当天顺序。
      </p>

      <p v-if="props.loading" class="add-sheet__state" role="status">正在整理可选景点…</p>
      <p v-else-if="props.error" class="add-sheet__state add-sheet__state--error" role="alert">{{ props.error }}</p>
      <p v-else-if="!props.candidates.length" class="add-sheet__state">候选里的景点都已经安排过了，没有可添加的地点。</p>

      <ul v-else class="add-sheet__list">
        <li v-for="candidate in props.candidates" :key="candidate.poi_id">
          <button
            type="button"
            class="add-sheet__item"
            :class="{ 'is-picked': pickedId === candidate.poi_id }"
            :disabled="Boolean(pickedId)"
            @click="pick(candidate)"
          >
            <span class="add-sheet__item-top">
              <span class="add-sheet__item-name">{{ candidate.name }}</span>
              <span v-if="candidate.category" class="add-sheet__item-category">{{ candidate.category }}</span>
            </span>
            <span v-if="candidate.desc" class="add-sheet__item-desc">{{ candidate.desc }}</span>
            <span v-if="(candidate.tags && candidate.tags.length) || (candidate.best_for && candidate.best_for.length)" class="add-sheet__tags">
              <span v-for="tag in candidate.tags ?? []" :key="`t-${tag}`" class="add-sheet__tag">{{ tag }}</span>
              <span v-for="who in candidate.best_for ?? []" :key="`b-${who}`" class="add-sheet__tag add-sheet__tag--soft">{{ who }}</span>
            </span>
          </button>
        </li>
      </ul>

      <p class="add-sheet__foot">加进来后不会自动锁定；想固定在当天就点卡片上的「锁定」。</p>
    </dialog>
  </Teleport>
</template>

<style scoped>
.add-sheet {
  width: min(520px, calc(100vw - 32px));
  max-height: min(78vh, 680px);
  padding: 26px 24px 20px;
  border: 1px solid var(--line);
  border-radius: 24px;
  color: var(--ink);
  background: #fffdf9;
  box-shadow: 0 28px 80px rgba(35, 30, 24, 0.24);
}

.add-sheet::backdrop {
  background: rgba(24, 24, 27, 0.44);
  backdrop-filter: blur(3px);
}

.add-sheet__close {
  position: absolute;
  top: 13px;
  right: 15px;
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

.add-sheet__close:hover {
  background: rgba(32, 36, 43, 0.06);
  color: var(--ink);
}

.add-sheet__eyebrow {
  margin: 0 0 5px;
  color: var(--orange-deep);
  font: 700 11px/1.4 var(--font-mono);
  letter-spacing: 0.08em;
}

.add-sheet h2 {
  margin: 0;
  padding-right: 30px;
  font-size: 21px;
  font-weight: 780;
  letter-spacing: -0.03em;
}

.add-sheet__desc {
  margin: 9px 0 14px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
}

.add-sheet__state {
  margin: 0;
  padding: 22px 14px;
  border: 1px dashed var(--line-strong);
  border-radius: 14px;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.7;
  text-align: center;
}

.add-sheet__state--error {
  border-color: #f3d2c6;
  background: #fff6f2;
  color: #8c4d3b;
}

.add-sheet__list {
  display: grid;
  gap: 8px;
  max-height: min(48vh, 420px);
  margin: 0;
  padding: 0 2px 0 0;
  overflow: auto;
  list-style: none;
}

.add-sheet__item {
  display: grid;
  gap: 4px;
  width: 100%;
  padding: 11px 13px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: #fff;
  color: var(--ink);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.16s ease, box-shadow 0.16s ease, transform 0.16s ease;
}

.add-sheet__item:hover:not(:disabled),
.add-sheet__item:focus-visible {
  border-color: color-mix(in srgb, var(--orange) 45%, var(--line));
  box-shadow: 0 12px 22px -20px rgba(233, 97, 43, 0.55);
  transform: translateY(-1px);
  outline: none;
}

.add-sheet__item:disabled {
  cursor: default;
  opacity: 0.6;
}

.add-sheet__item.is-picked {
  border-color: var(--orange);
  background: var(--orange-soft);
  opacity: 1;
}

.add-sheet__item-top {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 8px;
}

.add-sheet__item-name {
  font-size: 13.5px;
  font-weight: 680;
  line-height: 1.5;
}

.add-sheet__item-category {
  padding: 1px 7px;
  border-radius: 6px;
  background: #f2f4f7;
  color: var(--muted-strong, #5d6873);
  font-size: 10.5px;
  line-height: 1.6;
}

.add-sheet__item-desc {
  color: var(--ink-2);
  font-size: 12px;
  line-height: 1.65;
}

.add-sheet__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 2px;
}

.add-sheet__tag {
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--orange-soft);
  color: var(--orange-ink);
  font-size: 10px;
  line-height: 1.65;
}

.add-sheet__tag--soft {
  background: var(--blue-soft);
  color: var(--blue-ink);
}

.add-sheet__foot {
  margin: 14px 0 0;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.65;
}

@media (max-width: 560px) {
  .add-sheet {
    padding: 22px 16px 16px;
    border-radius: 20px;
  }
}
</style>
