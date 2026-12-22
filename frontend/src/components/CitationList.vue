<script setup lang="ts">
import type { Citation } from '@/types/api'
import { formatMonthDay, safeHttpUrl } from '@/domain/format'

const props = defineProps<{
  citations: Citation[]
}>()

function displayDate(raw?: string | null): string | null {
  return formatMonthDay(raw) || null
}
</script>

<template>
  <ol class="citation-list">
    <li
      v-for="(citation, index) in props.citations"
      :key="citation.ev_id || index"
      class="citation-item"
      :data-citation-index="index"
    >
      <span class="citation-item__number" aria-hidden="true">{{ index + 1 }}</span>
      <div class="citation-item__body">
        <a
          v-if="safeHttpUrl(citation.url)"
          class="citation-item__title"
          :href="safeHttpUrl(citation.url) ?? undefined"
          target="_blank"
          rel="noopener noreferrer"
        >
          {{ citation.title || '未命名来源' }}
          <span aria-hidden="true">↗</span>
        </a>
        <span v-else class="citation-item__title citation-item__title--plain">
          {{ citation.title || '未命名来源' }}
        </span>
        <p class="citation-item__meta">
          <span v-if="displayDate(citation.publish_date)">发布于 {{ displayDate(citation.publish_date) }}</span>
          <span v-if="displayDate(citation.fetched_at)">收录于 {{ displayDate(citation.fetched_at) }}</span>
          <span v-if="citation.is_stale" class="citation-item__stale">旧文，仅供参考</span>
        </p>
      </div>
    </li>
  </ol>
</template>

<style scoped>
.citation-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: 12px;
}
.citation-item {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: 10px;
  align-items: start;
}
.citation-item__number {
  width: 24px;
  height: 24px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: #f8eee3;
  color: #b76b32;
  font: 700 11px/1 var(--font-mono);
}
.citation-item__body {
  min-width: 0;
}
.citation-item__title {
  color: var(--ink);
  font-size: 13px;
  font-weight: 650;
  line-height: 1.55;
  text-decoration: underline;
  text-decoration-color: rgba(255, 122, 69, 0.38);
  text-underline-offset: 3px;
  overflow-wrap: anywhere;
}
.citation-item__title:hover {
  color: var(--orange-deep);
}
.citation-item__title--plain {
  text-decoration: none;
}
.citation-item__meta {
  margin: 3px 0 0;
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.6;
}
.citation-item__stale {
  color: #ad6b22;
}
</style>
