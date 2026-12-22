<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

interface Slide {
  src: string
  alt: string
  place: string
  caption: string
}

const slides: Slide[] = [
  { src: '/images/szbay.jpg', alt: '深圳湾的日落与海面', place: '深圳湾 · 日落', caption: '把周末交给海风' },
  { src: '/images/westlake.jpg', alt: '杭州西湖的湖光与绿树', place: '杭州 · 西湖', caption: '去湖边慢慢走' },
  { src: '/images/xiamen.jpg', alt: '厦门环岛路旁的海滩与蓝天', place: '厦门 · 环岛路', caption: '沿着海岸线看海' },
]

const active = ref(0)
const paused = ref(false)
let timer: ReturnType<typeof setInterval> | null = null
let reduceMotion = false

const ordered = computed(() => ({
  prev: slides[(active.value + slides.length - 1) % slides.length],
  current: slides[active.value],
  next: slides[(active.value + 1) % slides.length],
}))

function goTo(index: number): void {
  active.value = (index + slides.length) % slides.length
}

function stopTimer(): void {
  if (timer !== null) {
    clearInterval(timer)
    timer = null
  }
}

function startTimer(): void {
  stopTimer()
  if (reduceMotion || paused.value || document.hidden) return
  timer = setInterval(() => goTo(active.value + 1), 6000)
}

function onVisibility(): void {
  if (document.hidden) stopTimer()
  else startTimer()
}

onMounted(() => {
  reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  startTimer()
  document.addEventListener('visibilitychange', onVisibility)
})

onBeforeUnmount(() => {
  stopTimer()
  document.removeEventListener('visibilitychange', onVisibility)
})

function pause(): void {
  paused.value = true
  stopTimer()
}

function resume(): void {
  paused.value = false
  startTimer()
}
</script>

<template>
  <section
    class="carousel"
    aria-roledescription="carousel"
    aria-label="目的地灵感"
    @mouseenter="pause"
    @mouseleave="resume"
    @focusin="pause"
    @focusout="resume"
  >
    <div class="carousel__stage">
      <button
        type="button"
        class="carousel__slide carousel__slide--side carousel__slide--prev"
        :aria-label="`上一张：${ordered.prev.place}`"
        @click="goTo(active - 1)"
      >
        <img :src="ordered.prev.src" :alt="ordered.prev.alt" draggable="false" />
        <span class="carousel__place">{{ ordered.prev.place }}</span>
      </button>

      <figure :key="active" class="carousel__slide carousel__slide--main">
        <img :src="ordered.current.src" :alt="ordered.current.alt" draggable="false" />
        <figcaption class="carousel__caption">
          <span class="carousel__kicker">灵感目的地</span>
          <strong>{{ ordered.current.place }}</strong>
          <span>{{ ordered.current.caption }}</span>
        </figcaption>
      </figure>

      <button
        type="button"
        class="carousel__slide carousel__slide--side carousel__slide--next"
        :aria-label="`下一张：${ordered.next.place}`"
        @click="goTo(active + 1)"
      >
        <img :src="ordered.next.src" :alt="ordered.next.alt" draggable="false" />
        <span class="carousel__place">{{ ordered.next.place }}</span>
      </button>
    </div>

    <div class="carousel__controls">
      <button type="button" class="carousel__arrow" aria-label="上一张灵感" @click="goTo(active - 1)">
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path d="m12 5-5 5 5 5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
      <div class="carousel__dots" role="tablist" aria-label="选择灵感">
        <button
          v-for="(slide, index) in slides"
          :key="slide.src"
          type="button"
          role="tab"
          class="carousel__dot"
          :class="{ 'is-active': index === active }"
          :aria-selected="index === active"
          :aria-label="`第 ${index + 1} 张：${slide.place}`"
          @click="goTo(index)"
        />
      </div>
      <button type="button" class="carousel__arrow" aria-label="下一张灵感" @click="goTo(active + 1)">
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path d="m8 5 5 5-5 5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    </div>
    <p class="sr-only" aria-live="polite">当前灵感：{{ ordered.current.place }}</p>
  </section>
</template>

<style scoped>
.carousel {
  position: relative;
}

.carousel__stage {
  position: relative;
  height: clamp(172px, 16.5vw, 224px);
  isolation: isolate;
}

.carousel__slide {
  position: absolute;
  overflow: hidden;
  padding: 0;
  margin: 0;
  border: 0;
  border-radius: 16px;
  background: #d8dfe7;
  box-shadow: 0 16px 36px -26px rgba(31, 41, 55, 0.58);
}

.carousel__slide img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  user-select: none;
}

.carousel__slide--main {
  z-index: 3;
  top: 0;
  left: 50%;
  width: min(410px, 58%);
  height: 100%;
  transform: translateX(-50%) rotate(-0.8deg);
  border: 4px solid #fff;
  animation: slide-in 0.45s cubic-bezier(0.22, 0.7, 0.2, 1) both;
}

.carousel__slide--side {
  z-index: 1;
  top: 10%;
  width: min(220px, 32%);
  height: 80%;
  cursor: pointer;
  opacity: 0.92;
  transition:
    transform 0.28s ease,
    opacity 0.28s ease;
}

.carousel__slide--side::after {
  position: absolute;
  inset: 0;
  content: '';
  background: linear-gradient(to top, rgba(20, 30, 42, 0.52), transparent 48%);
}

.carousel__slide--prev {
  left: 8%;
  transform: rotate(-4deg) scale(0.96);
}

.carousel__slide--next {
  right: 8%;
  transform: rotate(4deg) scale(0.96);
}

.carousel__slide--side:hover {
  opacity: 1;
  transform: rotate(0) scale(0.99);
}

.carousel__slide--prev:hover {
  transform: rotate(-2deg) scale(0.99);
}

.carousel__slide--next:hover {
  transform: rotate(2deg) scale(0.99);
}

.carousel__slide--side img {
  filter: saturate(0.85) brightness(0.9);
}

.carousel__slide--main::after {
  position: absolute;
  inset: 0;
  content: '';
  border-radius: 11px;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.22);
  background: linear-gradient(to top, rgba(14, 25, 37, 0.76) 0%, rgba(14, 25, 37, 0.12) 44%, transparent 65%);
  pointer-events: none;
}

.carousel__caption {
  position: absolute;
  z-index: 2;
  left: 18px;
  right: 18px;
  bottom: 14px;
  display: grid;
  gap: 1px;
  color: #fff;
  text-align: left;
  pointer-events: none;
}

.carousel__caption strong {
  font-size: clamp(17px, 1.8vw, 22px);
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: 0.02em;
  text-shadow: 0 2px 16px rgba(0, 0, 0, 0.35);
}

.carousel__caption > span:last-child {
  font-size: 11.5px;
  opacity: 0.88;
}

.carousel__kicker {
  width: max-content;
  margin-bottom: 3px;
  padding: 2px 8px;
  border: 1px solid rgba(255, 255, 255, 0.28);
  border-radius: var(--radius-pill);
  background: rgba(255, 255, 255, 0.14);
  font-size: 9px;
  letter-spacing: 0.15em;
  backdrop-filter: blur(8px);
}

.carousel__place {
  position: absolute;
  z-index: 2;
  left: 12px;
  bottom: 10px;
  color: #fff;
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-shadow: 0 1px 10px rgba(0, 0, 0, 0.45);
}

.carousel__controls {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-top: 4px;
}

.carousel__arrow {
  display: inline-grid;
  place-items: center;
  width: 26px;
  height: 26px;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: 50%;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.82);
  transition:
    border-color 0.18s ease,
    background-color 0.18s ease;
}

.carousel__arrow:hover {
  border-color: #ccd6e0;
  background: #fff;
}

.carousel__arrow svg {
  width: 14px;
  height: 14px;
}

.carousel__dots {
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 4px 2px;
}

.carousel__dot {
  position: relative;
  width: 20px;
  height: 20px;
  padding: 0;
  background: transparent;
}

.carousel__dot::after {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 6px;
  height: 6px;
  border-radius: 999px;
  content: '';
  background: #bdc7d2;
  transform: translate(-50%, -50%);
  transition:
    width 0.24s ease,
    background-color 0.24s ease;
}

.carousel__dot.is-active::after {
  width: 18px;
  background: var(--orange);
}

@keyframes slide-in {
  from {
    opacity: 0.55;
    transform: translateX(-50%) rotate(0.9deg) scale(0.985);
  }
  to {
    opacity: 1;
    transform: translateX(-50%) rotate(-0.8deg) scale(1);
  }
}

@media (max-width: 760px) {
  .carousel__stage {
    height: clamp(148px, 43vw, 174px);
  }

  .carousel__slide--main {
    width: 68%;
    border-width: 3px;
  }

  .carousel__slide--side {
    top: 13%;
    width: 36%;
    height: 74%;
    border-radius: 12px;
  }

  .carousel__slide--prev {
    left: -7%;
  }

  .carousel__slide--next {
    right: -7%;
  }

  .carousel__caption {
    left: 12px;
    right: 12px;
    bottom: 10px;
  }

  .carousel__caption strong {
    font-size: 18px;
  }

  .carousel__caption > span:last-child {
    font-size: 10.5px;
  }

  .carousel__kicker {
    display: none;
  }

  .carousel__controls {
    margin-top: 3px;
  }
}
</style>
