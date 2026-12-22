<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import CitationList from '@/components/CitationList.vue'
import { uniqueStrings } from '@/domain/format'
import type { TripResult } from '@/types/api'

const props = defineProps<{
  result: TripResult
}>()

const rootRef = ref<HTMLElement | null>(null)
const citationsOpen = ref(false)
const assumptionsOpen = ref(false)
const queriesOpen = ref(false)
const activeCitation = ref<number | null>(null)

const citations = computed(() => props.result.citations ?? [])
const assumptions = computed(() =>
  uniqueStrings([
    ...(props.result.assumptions ?? []),
    ...(props.result.itinerary?.assumptions ?? []),
    ...(props.result.budget?.assumptions ?? []),
  ]),
)
const queries = computed(() => uniqueStrings(props.result.search_queries ?? []))

/** 将知识库事实压成一行说明；具体的景点名、命中词条仍保留原文，不在前端另造内容。 */
const knowledgeNote = computed(() => {
  const kb = props.result.kb
  if (!kb) return null
  const city = kb.city || props.result.constraints?.city || '目的地'
  const terms = (kb.matched_terms ?? [])
    .map((entry) => (typeof entry === 'string' ? entry : entry.term))
    .filter((term): term is string => Boolean(term))
  const hasSpots = (kb.spots ?? []).length > 0
  const hasExamples = (kb.examples ?? []).length > 0
  if (!hasSpots && !hasExamples && terms.length === 0) return null

  const lead = hasSpots
    ? `参考了${city}的本地景点知识`
    : hasExamples
      ? `${city}暂未收录，参考了相似城市的玩法`
      : `参考了${city}的目的地关键词`
  const matched = terms.length > 0 ? `；命中：${terms.join('、')}` : ''
  return `${lead}${matched}。`
})

const hasExtraNotes = computed(
  () => assumptions.value.length > 0 || queries.value.length > 0,
)

async function openCitation(evId: string): Promise<void> {
  const index = citations.value.findIndex((citation) => citation.ev_id === evId)
  if (index < 0) return
  citationsOpen.value = true
  activeCitation.value = index
  await nextTick()
  const target = rootRef.value?.querySelector<HTMLElement>(
    `[data-citation-index="${index}"]`,
  )
  target?.scrollIntoView?.({
    behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
      ? 'auto'
      : 'smooth',
    block: 'nearest',
  })
}

defineExpose({ openCitation })
</script>

<template>
  <section ref="rootRef" class="notes" aria-labelledby="notes-title">
    <div class="notes__heading">
      <span class="notes__eyebrow">行程说明</span>
      <h3 id="notes-title">把依据和边界也交代清楚</h3>
    </div>

    <details v-if="citations.length" class="notes__details" :open="citationsOpen">
      <summary class="notes__summary" @click.prevent="citationsOpen = !citationsOpen">
        <span class="notes__summary-label">
          <span class="notes__chevron" :class="{ 'is-open': citationsOpen }" aria-hidden="true">›</span>
          参考出处
        </span>
        <span class="notes__count">{{ citations.length }} 条</span>
      </summary>
      <div v-show="citationsOpen" class="notes__body">
        <CitationList :citations="citations" />
      </div>
    </details>

    <details v-if="assumptions.length" class="notes__details" :open="assumptionsOpen">
      <summary class="notes__summary" @click.prevent="assumptionsOpen = !assumptionsOpen">
        <span class="notes__summary-label">
          <span class="notes__chevron" :class="{ 'is-open': assumptionsOpen }" aria-hidden="true">›</span>
          本次采用的假设
        </span>
        <span class="notes__count">{{ assumptions.length }} 条</span>
      </summary>
      <div v-show="assumptionsOpen" class="notes__body">
        <ul class="notes__list">
          <li v-for="(item, index) in assumptions" :key="index">{{ item }}</li>
        </ul>
      </div>
    </details>

    <details v-if="queries.length" class="notes__details" :open="queriesOpen">
      <summary class="notes__summary" @click.prevent="queriesOpen = !queriesOpen">
        <span class="notes__summary-label">
          <span class="notes__chevron" :class="{ 'is-open': queriesOpen }" aria-hidden="true">›</span>
          本次检索过的问题
        </span>
        <span class="notes__count">{{ queries.length }} 条</span>
      </summary>
      <div v-show="queriesOpen" class="notes__body">
        <ul class="notes__queries">
          <li v-for="(query, index) in queries" :key="index">{{ query }}</li>
        </ul>
      </div>
    </details>

    <p v-if="knowledgeNote" class="notes__kb">{{ knowledgeNote }}</p>

    <p v-if="!citations.length && !hasExtraNotes && !knowledgeNote" class="notes__empty">
      这版行程没有额外附注，按上面的安排出发就好。
    </p>
  </section>
</template>

<style scoped>
.notes {
  padding: 19px 20px 4px;
  border-top: 1px solid var(--line);
  margin-top: 8px;
}
.notes__heading {
  margin-bottom: 10px;
}
.notes__eyebrow {
  display: block;
  font-size: 11px;
  color: var(--muted);
  letter-spacing: 0.08em;
}
.notes__heading h3 {
  margin-top: 3px;
  font-size: 16px;
  letter-spacing: -0.02em;
}
.notes__details + .notes__details {
  border-top: 1px dashed rgba(32, 36, 43, 0.09);
}
.notes__summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 0;
  list-style: none;
  cursor: pointer;
  color: var(--ink);
  font-size: 13px;
  font-weight: 650;
  user-select: none;
}
.notes__summary::-webkit-details-marker {
  display: none;
}
.notes__summary:focus-visible {
  outline: 2px solid var(--orange);
  outline-offset: 3px;
  border-radius: 6px;
}
.notes__summary-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.notes__chevron {
  display: inline-block;
  width: 12px;
  font-size: 18px;
  line-height: 1;
  color: var(--muted);
  transition: transform 0.16s ease;
}
.notes__chevron.is-open {
  transform: rotate(90deg);
}
.notes__count {
  font-weight: 500;
  font-size: 11px;
  color: var(--muted);
}
.notes__body {
  padding: 2px 0 14px;
}
.notes__list,
.notes__queries {
  margin: 0;
  padding-left: 18px;
  display: grid;
  gap: 7px;
  color: var(--ink-2);
  font-size: 12px;
  line-height: 1.7;
}
.notes__queries {
  list-style: none;
  padding-left: 0;
  gap: 6px;
}
.notes__queries li {
  padding: 6px 10px;
  border-radius: 9px;
  background: rgba(32, 36, 43, 0.035);
  overflow-wrap: anywhere;
}
.notes__kb {
  margin: 8px 0 0;
  padding-top: 11px;
  border-top: 1px dashed rgba(32, 36, 43, 0.09);
  color: var(--muted);
  font-size: 11px;
  line-height: 1.7;
}
.notes__empty {
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 12px;
}
</style>
