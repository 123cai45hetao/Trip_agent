<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useRoute } from 'vue-router'

import AppHeader from '@/components/AppHeader.vue'
import BrandMark from '@/components/BrandMark.vue'
import { useTripStore } from '@/stores/trip'

const store = useTripStore()
const route = useRoute()
const isSitePage = computed(() => route.name !== 'share')
let healthTimer: ReturnType<typeof setInterval> | null = null

onMounted(() => {
  void store.initialize()
  healthTimer = setInterval(() => {
    if (document.visibilityState === 'visible') void store.refreshHealth()
  }, 30_000)
  document.addEventListener('visibilitychange', onVisibilityChange)
})

onBeforeUnmount(() => {
  if (healthTimer !== null) clearInterval(healthTimer)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  store.stopBackground()
})

function onVisibilityChange(): void {
  if (document.visibilityState === 'visible') void store.refreshHealth()
}

async function startFreshFromRestore(): Promise<void> {
  store.restart()
  await store.refreshHealth()
}
</script>

<template>
  <div id="tripick-app" class="app-frame" :class="{ 'app-frame--share': !isSitePage }">
    <template v-if="isSitePage">
      <section
        v-if="store.initializing.value && !store.restoreError.value"
        class="app-boot"
        role="status"
        aria-live="polite"
      >
        <div class="app-boot__card">
          <div class="app-boot__mark" aria-hidden="true"><BrandMark /></div>
          <p class="eyebrow eyebrow--orange">拾程 · 你的行程搭子</p>
          <h1>正在找回上次的行程…</h1>
          <p>刚排到一半也没关系，接上后台任务就能继续等。</p>
          <span class="spinner" aria-hidden="true" />
        </div>
      </section>

      <section v-else-if="store.restoreError.value" class="app-boot" role="alert">
        <div class="app-boot__card">
          <div class="app-boot__mark app-boot__mark--muted" aria-hidden="true">!</div>
          <p class="eyebrow eyebrow--orange">暂时没连上</p>
          <h1>上次的行程还没找回来</h1>
          <p>{{ store.restoreError.value }}</p>
          <div class="app-boot__actions">
            <button
              type="button"
              class="btn btn--primary"
              :disabled="store.initializing.value"
              @click="store.retryRestore()"
            >
              再连一次
              <span aria-hidden="true">→</span>
            </button>
            <button type="button" class="btn btn--ghost" @click="startFreshFromRestore">
              重新开始
            </button>
          </div>
        </div>
      </section>

      <template v-else>
        <AppHeader />
        <main class="app-main">
          <RouterView />
        </main>
      </template>
    </template>

    <RouterView v-else />
  </div>
</template>

<style scoped>
.app-frame {
  display: flex;
  min-height: 100vh;
  flex-direction: column;
}

.app-main {
  flex: 1;
  min-width: 0;
}

.app-frame--share {
  min-height: 100dvh;
  background: var(--paper);
}

.app-boot {
  display: grid;
  flex: 1;
  min-height: 100vh;
  padding: 32px 20px;
  place-items: center;
  background:
    radial-gradient(760px 360px at 50% 0%, rgba(255, 122, 69, 0.12), transparent 70%),
    var(--paper);
}

.app-boot__card {
  width: min(480px, 100%);
  padding: 44px 36px 38px;
  border: 1px solid var(--line);
  border-radius: 28px;
  background: #fff;
  box-shadow: var(--shadow-sm);
  text-align: center;
}

.app-boot__mark {
  display: grid;
  width: 58px;
  height: 58px;
  margin: 0 auto 20px;
  place-items: center;
  border: 1px solid #ffdac2;
  border-radius: 20px;
  background: #fff4ea;
  color: var(--orange);
}

.app-boot__mark :deep(svg) {
  width: 34px;
  height: 34px;
}

.app-boot__mark--muted {
  border-color: var(--line);
  background: #fff7f2;
  color: #c65120;
  font-family: var(--font-mono);
  font-size: 24px;
  font-weight: 800;
}

.app-boot h1 {
  margin: 10px 0 0;
  color: var(--ink);
  font-size: clamp(24px, 4vw, 30px);
  font-weight: 760;
  letter-spacing: -0.7px;
}

.app-boot p:not(.eyebrow) {
  margin: 12px auto 0;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.85;
}

.app-boot .spinner {
  display: inline-block;
  margin-top: 24px;
  color: var(--orange);
}

.app-boot__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 24px;
}

@media (max-width: 520px) {
  .app-boot__card {
    padding: 34px 22px 30px;
    border-radius: 24px;
  }
}
</style>
