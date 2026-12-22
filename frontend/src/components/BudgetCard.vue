<script setup lang="ts">
import { computed } from 'vue'

import { budgetStatus, formatMoney } from '@/domain/format'
import type { Budget } from '@/types/api'

const props = defineProps<{
  budget: Budget
}>()

const status = computed(() => budgetStatus(props.budget))
const currency = computed(() => props.budget.currency || 'CNY')
const hasBudgetLimit = computed(() => props.budget.budget_total != null)
const items = computed(() => props.budget.items ?? [])
const warnings = computed(() => props.budget.warnings ?? [])

function amountClass(amount?: number | null): string {
  return amount == null || !Number.isFinite(amount) ? 'is-unverified' : ''
}
</script>

<template>
  <section class="budget" aria-labelledby="budget-title">
    <header class="budget__head">
      <div>
        <p class="eyebrow eyebrow--orange">预算估算</p>
        <h3 id="budget-title" class="budget__title">钱花在哪儿，先算明白</h3>
      </div>
      <span class="budget__status" :class="`budget__status--${status.tone}`">{{ status.text }}</span>
    </header>

    <div class="budget__figures">
      <div class="budget__figure budget__figure--main">
        <span class="budget__label">已估算</span>
        <strong class="budget__amount mono" :class="amountClass(budget.estimated_total)">
          {{ formatMoney(budget.estimated_total, currency) }}
        </strong>
      </div>
      <div class="budget__figure">
        <span class="budget__label">总预算</span>
        <strong class="budget__limit mono" :class="{ 'is-unset': !hasBudgetLimit }">
          {{ hasBudgetLimit ? formatMoney(budget.budget_total, currency) : '未设置' }}
        </strong>
      </div>
    </div>

    <p class="budget__scope">
      <template v-if="budget.persons != null">按 {{ budget.persons }} 人估算 · </template>
      仅含餐饮与市内交通，门票、大交通和购物先不计入。
    </p>

    <ul v-if="items.length" class="budget__items" aria-label="费用明细">
      <li v-for="(item, index) in items" :key="`${item.category}-${index}`" class="budget__item">
        <div class="budget__item-main">
          <span class="budget__item-category">{{ item.category }}</span>
          <span v-if="item.note" class="budget__item-note">{{ item.note }}</span>
        </div>
        <span class="budget__item-amount mono" :class="amountClass(item.amount)">
          {{ formatMoney(item.amount, currency) }}
        </span>
      </li>
    </ul>

    <div v-if="warnings.length" class="budget__warnings">
      <p class="budget__warnings-title">
        <svg viewBox="0 0 18 18" fill="none" aria-hidden="true">
          <path d="M9 2.6 16 15H2L9 2.6Z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
          <path d="M9 7.2v3.6M9 13v.1" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
        </svg>
        预算这件事，还得啰嗦两句
      </p>
      <ul class="budget__warning-list">
        <li v-for="(warning, index) in warnings" :key="`${index}-${warning}`">{{ warning }}</li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.budget {
  padding: 20px 22px 21px;
  background:
    radial-gradient(280px 140px at 100% 0%, rgba(255, 122, 69, 0.09), transparent 70%),
    #fffdfa;
  border: 1px solid #f0dfcf;
  border-radius: 20px;
}

.budget__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 14px;
}

.budget__title {
  margin-top: 3px;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.5;
  letter-spacing: -0.02em;
  color: var(--ink);
}

.budget__status {
  flex: 0 0 auto;
  padding: 5px 11px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
  border-radius: var(--radius-pill);
}

.budget__status--remaining {
  color: #1f6e54;
  background: #e3f3eb;
}

.budget__status--over {
  color: #a23625;
  background: #fde8e1;
}

.budget__status--unbounded {
  color: var(--muted-strong);
  background: #f0f1f3;
}

.budget__status--unknown {
  color: #8a5a17;
  background: #fcf0d8;
}

.budget__figures {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 0.9fr);
  gap: 10px;
  margin-top: 16px;
}

.budget__figure {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  padding: 12px 14px;
  background: rgba(255, 255, 255, 0.72);
  border: 1px solid #f1e7dc;
  border-radius: 14px;
}

.budget__figure--main {
  background: #fff;
}

.budget__label {
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--muted);
}

.budget__amount {
  font-size: clamp(22px, 3vw, 29px);
  font-weight: 650;
  line-height: 1.3;
  letter-spacing: -0.035em;
  color: var(--ink);
  white-space: nowrap;
}

.budget__limit {
  font-size: 16px;
  font-weight: 600;
  line-height: 1.8;
  color: var(--ink-2);
  white-space: nowrap;
}

.budget__limit.is-unset {
  font-family: var(--font-sans);
  font-size: 13.5px;
  font-weight: 500;
  color: var(--muted);
}

.is-unverified {
  font-family: var(--font-sans);
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0;
  color: #a26718;
}

.budget__scope {
  margin-top: 10px;
  font-size: 11.5px;
  line-height: 1.75;
  color: var(--muted);
}

.budget__items {
  margin-top: 13px;
  border-top: 1px dashed #ecdfd2;
}

.budget__item {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding: 10px 0;
  border-bottom: 1px solid rgba(236, 223, 210, 0.68);
}

.budget__item:last-child {
  padding-bottom: 3px;
  border-bottom: 0;
}

.budget__item-main {
  min-width: 0;
}

.budget__item-category {
  display: block;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.6;
  color: var(--ink-2);
}

.budget__item-note {
  display: block;
  margin-top: 2px;
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--muted);
  white-space: pre-line;
  overflow-wrap: anywhere;
}

.budget__item-amount {
  flex: 0 0 auto;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.6;
  color: var(--ink);
  white-space: nowrap;
}

.budget__warnings {
  margin-top: 14px;
  padding: 11px 13px;
  background: #fff6e9;
  border: 1px solid #f2dfc1;
  border-radius: 12px;
}

.budget__warnings-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 650;
  line-height: 1.6;
  color: #85531a;
}

.budget__warnings-title svg {
  flex: 0 0 auto;
  width: 15px;
  height: 15px;
}

.budget__warning-list {
  margin-top: 6px;
  padding-left: 20px;
  list-style: disc;
}

.budget__warning-list li {
  margin-top: 3px;
  padding-left: 1px;
  font-size: 11.5px;
  line-height: 1.75;
  color: #765a3a;
  overflow-wrap: anywhere;
}

.budget__warning-list li:first-child {
  margin-top: 0;
}

@media (max-width: 560px) {
  .budget {
    padding: 17px 15px 17px;
    border-radius: 18px;
  }

  .budget__title {
    font-size: 16.5px;
  }

  .budget__figures {
    gap: 8px;
  }

  .budget__figure {
    padding: 10px 11px;
  }

  .budget__amount {
    font-size: 22px;
  }

  .budget__limit {
    font-size: 14px;
  }
}
</style>
