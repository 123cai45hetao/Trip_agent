<script setup lang="ts">
import { computed } from 'vue'

import ConversationView from '@/views/ConversationView.vue'
import LandingView from '@/views/LandingView.vue'
import ResultView from '@/views/ResultView.vue'
import { useTripStore } from '@/stores/trip'

const trip = useTripStore()
const showResult = computed(() => trip.phase.value === 'done' && trip.result.value !== null)
const showConversation = computed(
  () => !showResult.value && trip.phase.value !== 'idle',
)
</script>

<template>
  <div class="home-view">
    <div v-if="trip.homeNotice.value" class="home-notice" role="status">
      <span>{{ trip.homeNotice.value }}</span>
      <button type="button" class="home-notice__close" @click="trip.dismissHomeNotice()">
        知道了
      </button>
    </div>
    <LandingView v-if="trip.phase.value === 'idle'" />
    <ResultView v-else-if="showResult" />
    <ConversationView v-else-if="showConversation" />
  </div>
</template>

<style scoped>
.home-view {
  min-height: calc(100vh - 76px);
}

.home-notice {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  padding: 10px 24px;
  background: #fff4ea;
  color: #7c3d1f;
  font-size: 13px;
  line-height: 1.6;
  text-align: center;
}

.home-notice__close {
  flex: none;
  padding: 3px 10px;
  border: 1px solid #f3c6a5;
  border-radius: 999px;
  background: #fff;
  color: #8a451f;
  font: inherit;
  cursor: pointer;
}

.home-notice__close:hover {
  border-color: var(--orange);
  color: var(--orange-deep);
}
</style>
