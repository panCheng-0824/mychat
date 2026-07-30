<script setup lang="ts">
/**
 * RealtimeOrb —— 缩小版 + 粒子环绕 + 悬停磁性 + 点击涟漪 + 状态爆发。
 */
import { computed, ref, onMounted, onBeforeUnmount } from 'vue';

export type OrbState =
  | 'idle' | 'connecting' | 'listening' | 'user-speaking'
  | 'processing' | 'ai-speaking' | 'error';

const props = withDefaults(defineProps<{
  state?: OrbState;
  disabled?: boolean;
  audioLevel?: number;
  /** 静音倒计时 0~1，0=说话中，>0=安静倒计时中 */
  countdown?: number;
}>(), {
  state: 'idle',
  disabled: false,
  audioLevel: 0,
  countdown: 0,
});

const emit = defineEmits<{ click: [] }>();

const STATE_GLOW: Record<OrbState, string> = {
  idle: '#34d399', connecting: '#facc15', listening: '#22d3ee',
  'user-speaking': '#22d3ee', processing: '#f59e0b',
  'ai-speaking': '#8b7dff', error: '#ff6a75',
};

const STATE_CLASS: Record<OrbState, string> = {
  idle: 'state-idle', connecting: 'state-connecting', listening: 'state-listening',
  'user-speaking': 'state-user-speaking', processing: 'state-processing',
  'ai-speaking': 'state-ai-speaking', error: 'state-error',
};

const stateClass = computed(() => STATE_CLASS[props.state] || 'state-idle');
const glow = computed(() => STATE_GLOW[props.state] || '#34d399');

// ── 悬停磁性 ──────────────────────────────────────────
const orbEl = ref<HTMLElement | null>(null);
const mouseX = ref(0);
const mouseY = ref(0);
const hoverActive = ref(false);

function onMouseMove(e: MouseEvent) {
  if (!orbEl.value) return;
  const rect = orbEl.value.getBoundingClientRect();
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  mouseX.value = (e.clientX - cx) / rect.width; // -0.5..0.5
  mouseY.value = (e.clientY - cy) / rect.height;
}

function onMouseEnter() { hoverActive.value = true; }
function onMouseLeave() {
  hoverActive.value = false;
  mouseX.value = 0;
  mouseY.value = 0;
}

// ── 点击涟漪 ──────────────────────────────────────────
const ripples = ref<number[]>([]);
let rippleSeq = 0;

function onClick() {
  // 涟漪
  const id = ++rippleSeq;
  ripples.value.push(id);
  setTimeout(() => { ripples.value = ripples.value.filter(r => r !== id); }, 900);
  emit('click');
}

// ── 粒子系统 ──────────────────────────────────────────
interface Particle {
  id: number; x: number; y: number; r: number; speedX: number;
  speedY: number; alpha: number; life: number; maxLife: number;
}
const particles = ref<Particle[]>([]);
let particleRaf = 0;
let particleSeq = 0;
const MAX_PARTICLES = 22;

function spawnParticle(centerX: number, centerY: number, radius: number) {
  const angle = Math.random() * Math.PI * 2;
  const dist = radius * (0.9 + Math.random() * 1.2);
  const p: Particle = {
    id: ++particleSeq,
    x: centerX + Math.cos(angle) * dist,
    y: centerY + Math.sin(angle) * dist,
    r: 0.8 + Math.random() * 2.2,
    speedX: Math.cos(angle) * (0.15 + Math.random() * 0.4),
    speedY: Math.sin(angle) * (0.15 + Math.random() * 0.4) - 0.1,
    alpha: 0.15 + Math.random() * 0.4,
    life: 0,
    maxLife: 180 + Math.random() * 200,
  };
  particles.value = [...particles.value, p];
  while (particles.value.length > MAX_PARTICLES) {
    particles.value.shift();
  }
}

function tickParticles() {
  if (!orbEl.value) { particleRaf = requestAnimationFrame(tickParticles); return; }
  const rect = orbEl.value.getBoundingClientRect();
  const cx = rect.width / 2;
  const cy = rect.height / 2;
  const r = rect.width / 2;

  // 持续生成粒子
  if (props.state === 'listening' || props.state === 'user-speaking' || props.state === 'ai-speaking') {
    if (Math.random() < 0.35) spawnParticle(cx, cy, r);
  } else if (props.state === 'processing') {
    if (Math.random() < 0.25) spawnParticle(cx, cy, r);
  } else if (props.state === 'idle') {
    if (Math.random() < 0.08) spawnParticle(cx, cy, r);
  }

  // 更新粒子位置和生命
  const now = Date.now();
  particles.value = particles.value
    .map(p => ({
      ...p,
      x: p.x + p.speedX,
      y: p.y + p.speedY,
      life: p.life + 1,
      alpha: p.alpha * (1 - p.life / p.maxLife),
    }))
    .filter(p => p.life < p.maxLife);

  particleRaf = requestAnimationFrame(tickParticles);
}

// ── 状态转换爆发 ──────────────────────────────────────
const burstId = ref(0);
const prevState = ref<OrbState>(props.state);
const burstActive = computed(() => prevState.value !== props.state);

// watch state to trigger burst
import { watch } from 'vue';
watch(() => props.state, (s) => {
  if (s !== prevState.value) {
    prevState.value = s;
    burstId.value++;
  }
});

onMounted(() => {
  particleRaf = requestAnimationFrame(tickParticles);
});
onBeforeUnmount(() => {
  cancelAnimationFrame(particleRaf);
});

// ── 倒计时环 ──────────────────────────────────────
const COUNTDOWN_RADIUS = 44; // viewBox 0 0 100 100
const COUNTDOWN_CIRCUMFERENCE = 2 * Math.PI * COUNTDOWN_RADIUS; // ≈ 276.5

/**
 * 倒计时环：countdown 0→1 时，环从完整收缩到消失
 * countdown=0.01 → 环几乎完整；countdown=1 → 环消失
 */
const countdownDashoffset = computed(() => {
  if (!props.countdown || props.countdown <= 0) return 0; // 完整
  return COUNTDOWN_CIRCUMFERENCE * props.countdown; // 0→276.5 收缩
});

/** 倒计时 > 80% 时颜色从 glow 渐变到橙红警告色 */
const countdownColor = computed(() => {
  if (props.countdown <= 0.8) return 'currentColor';
  const t = (props.countdown - 0.8) / 0.2; // 0→1
  return `color-mix(in srgb, currentColor ${(1 - t) * 100}%, #ff6a75)`;
});

const orbTransform = computed(() => {
  if (!hoverActive.value) return '';
  const mx = mouseX.value * 6; // max 3px shift
  const my = mouseY.value * 6;
  return `translate(${mx}px, ${my}px)`;
});
</script>

<template>
  <div
    ref="orbEl"
    class="orb-stage"
    :style="{ '--glow': glow, '--audio-level': props.audioLevel }"
    @mousemove="onMouseMove"
    @mouseenter="onMouseEnter"
    @mouseleave="onMouseLeave"
  >
    <!-- ★ 粒子层 -->
    <svg class="particle-canvas" viewBox="0 0 100 100" preserveAspectRatio="xMidYMid slice">
      <circle
        v-for="p in particles"
        :key="p.id"
        :cx="p.x / (orbEl?.clientWidth || 100) * 100"
        :cy="p.y / (orbEl?.clientHeight || 100) * 100"
        :r="p.r * 0.3"
        :fill="glow"
        :opacity="p.alpha"
      />
    </svg>

    <!-- 状态转换爆发环 -->
    <div class="burst-ring" :key="'burst-' + burstId" />

    <!-- ★ 静音倒计时环（说完话后安静 → 逐渐收窄 → 满圈触发发送） -->
    <svg
      v-if="countdown > 0"
      class="countdown-ring"
      viewBox="0 0 100 100"
      preserveAspectRatio="xMidYMid slice"
    >
      <circle
        cx="50" cy="50"
        :r="COUNTDOWN_RADIUS"
        fill="none"
        :stroke="countdownColor"
        stroke-width="2.5"
        stroke-linecap="round"
        :stroke-dasharray="COUNTDOWN_CIRCUMFERENCE"
        :stroke-dashoffset="countdownDashoffset"
      />
    </svg>

    <!-- 辉光 -->
    <div class="circle-glow" />

    <!-- 点击涟漪 -->
    <div v-for="rid in ripples" :key="rid" class="ripple" />

    <button
      class="circle"
      :class="stateClass"
      :disabled="disabled"
      :style="{ transform: orbTransform }"
      :aria-label="state === 'idle' ? '开始语音对话' : state === 'error' ? '点击重试' : '语音对话中'"
      @click="onClick"
    >
      <!-- 悬浮阴影 -->
      <span class="circle-shadow" />
      <span class="circle-ring" />
      <span class="circle-ring-outer" />
      <span class="circle-core">
        <span class="circle-indicator">
          <svg class="ind ind-mic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
            <rect x="9" y="2" width="6" height="12" rx="3" fill="currentColor" stroke="none" />
            <path d="M5 10a7 7 0 0 0 14 0" /><line x1="12" y1="19" x2="12" y2="22" /><line x1="8" y1="22" x2="16" y2="22" />
          </svg>
          <span class="ind ind-spinner" />
          <span class="ind ind-bars">
            <span class="bar" style="--h:var(--bar0)" /><span class="bar" style="--h:var(--bar1)" />
            <span class="bar" style="--h:var(--bar2)" /><span class="bar" style="--h:var(--bar3)" />
            <span class="bar" style="--h:var(--bar4)" />
          </span>
          <span class="ind ind-thinking">
            <span class="dot" /><span class="dot" /><span class="dot" />
          </span>
          <svg class="ind ind-voice" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 10v4a1 1 0 0 0 1 1h3l5 4V5L7 9H4a1 1 0 0 0-1 1z" fill="currentColor" stroke="none" />
            <path class="wave wave-1" d="M16 8a5 5 0 0 1 0 8" />
            <path class="wave wave-2" d="M19 5a9 9 0 0 1 0 14" />
          </svg>
          <svg class="ind ind-error" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="9" /><line x1="12" y1="8" x2="12" y2="13" /><line x1="12" y1="16" x2="12" y2="16" />
          </svg>
        </span>
      </span>
    </button>
  </div>
</template>

<style scoped>
/* ── 缩小版：~200px 基础，clamp 下限降低 ──── */
.orb-stage {
  --accent: #8b7dff;
  width: clamp(110px, min(28vw, 38vh), 200px);
  max-width: 200px;
  aspect-ratio: 1 / 1;
  position: relative;
  display: grid;
  place-items: center;
  /* 悬浮磁性过渡 */
  transition: transform 0.4s cubic-bezier(0.23, 1, 0.32, 1);
}

/* ★ 粒子层 ──────────────────────────────────── */
.particle-canvas {
  position: absolute;
  inset: -20%;
  width: 140%;
  height: 140%;
  pointer-events: none;
  z-index: 0;
  filter: blur(1px);
}

/* ★ 状态转换爆发环 ──────────────────────────── */
.burst-ring {
  position: absolute;
  inset: -15%;
  border-radius: 50%;
  border: 1px solid var(--glow, var(--accent));
  opacity: 0;
  pointer-events: none;
  animation: burst 0.75s ease-out forwards;
}
@keyframes burst {
  0%   { transform: scale(0.4); opacity: 0.7; border-width: 6px; }
  60%  { opacity: 0.25; }
  100% { transform: scale(1.5); opacity: 0; border-width: 0.5px; }
}

/* ★ 点击涟漪 ────────────────────────────────── */
.ripple {
  position: absolute;
  inset: -8%;
  border-radius: 50%;
  border: 2px solid var(--glow, var(--accent));
  opacity: 0;
  pointer-events: none;
  animation: ripple-out 0.9s ease-out forwards;
}
@keyframes ripple-out {
  0%   { transform: scale(0.5); opacity: 0.5; border-width: 3px; }
  100% { transform: scale(1.35); opacity: 0; border-width: 0.3px; }
}

/* ★ 静音倒计时环 ─────────────────────────────── */
.countdown-ring {
  position: absolute;
  inset: -12%;
  width: 124%;
  height: 124%;
  pointer-events: none;
  z-index: 2;
  color: var(--glow, var(--accent));
  transform: rotate(-90deg); /* 从顶部 12 点方向开始倒计时 */
  filter: drop-shadow(0 0 6px color-mix(in srgb, var(--glow, var(--accent)) 60%, transparent));
  /* 脉冲呼吸 */
  animation: cd-pulse 1.5s ease-in-out infinite;
}
.countdown-ring circle {
  transition: stroke 0.3s;
}
@keyframes cd-pulse {
  0%, 100% { opacity: 0.65; }
  50%      { opacity: 1; }
}

/* ── 辉光层 ──────────────────────────────────── */
.circle-glow {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: radial-gradient(circle at center, var(--glow, var(--accent)) 0%, transparent 60%);
  filter: blur(22px);
  opacity: 0.45;
  transform: scale(1);
  transition: opacity 0.3s, background 0.3s, transform 1.4s ease-in-out;
  pointer-events: none;
  z-index: 0;
}

/* ── 球体按钮 ────────────────────────────────── */
.circle {
  position: relative;
  width: 100%;
  aspect-ratio: 1 / 1;
  border-radius: 50%;
  border: none;
  background: transparent;
  padding: 0;
  cursor: pointer;
  outline: none;
  display: grid;
  place-items: center;
  color: var(--glow, var(--accent));
  transition: transform 0.18s ease, filter 0.18s ease;
  -webkit-tap-highlight-color: transparent;
  touch-action: manipulation;
  z-index: 1;
}
.circle:hover { filter: brightness(1.1); }

/* ★ 悬浮吸附阴影 ─────────────────────────────── */
.circle-shadow {
  position: absolute;
  inset: 5%;
  border-radius: 50%;
  background: radial-gradient(ellipse at center, var(--glow, var(--accent)) 0%, transparent 70%);
  filter: blur(18px);
  opacity: 0;
  transform: scale(0.85);
  transition: opacity 0.4s ease, transform 0.4s ease;
  pointer-events: none;
  z-index: -1;
}
.circle:hover .circle-shadow { opacity: 0.35; transform: scale(1); }

.circle:active { transform: scale(0.95); filter: brightness(0.9); }
.circle:focus-visible .circle-core {
  outline: 2px solid var(--glow, var(--accent));
  outline-offset: 6px;
}
.circle[disabled] { cursor: default; opacity: 0.7; }

/* ── 双环 ────────────────────────────────────── */
.circle-ring,
.circle-ring-outer {
  position: absolute; top: 50%; left: 50%; border-radius: 50%;
  transform: translate(-50%, -50%);
  pointer-events: none;
  transition: opacity 0.4s, border-color 0.4s, transform 0.3s;
}
.circle-ring {
  width: 82%; height: 82%;
  border: 1.5px solid color-mix(in srgb, var(--glow, var(--accent)) 35%, transparent);
  opacity: 0.35;
}
.circle-ring-outer {
  width: 94%; height: 94%;
  border: 1px solid color-mix(in srgb, var(--glow, var(--accent)) 22%, transparent);
  opacity: 0;
}

/* ── 核心球 ──────────────────────────────────── */
.circle-core {
  position: relative;
  width: 72%; height: 72%; border-radius: 50%;
  background: radial-gradient(
    circle at 35% 28%,
    color-mix(in srgb, var(--glow, var(--accent)) 28%, transparent),
    color-mix(in srgb, var(--glow, var(--accent)) 10%, transparent) 55%,
    color-mix(in srgb, var(--glow, var(--accent)) 5%, transparent)
  );
  border: 2px solid color-mix(in srgb, var(--glow, var(--accent)) 40%, transparent);
  display: grid; place-items: center;
  box-shadow:
    0 0 24px color-mix(in srgb, var(--glow, var(--accent)) 18%, transparent),
    inset 0 0 20px color-mix(in srgb, var(--glow, var(--accent)) 14%, transparent);
  transition: background 0.4s, border-color 0.4s, box-shadow 0.4s, transform 0.4s;
}

/* ── 指示器插槽 ──────────────────────────────── */
.circle-indicator {
  position: relative;
  width: 44%; height: 44%;
  display: grid; place-items: center;
  color: var(--glow, var(--accent));
}
.circle-indicator > .ind {
  grid-area: 1 / 1;
  opacity: 0; transform: scale(0.85);
  transition: opacity 0.25s, transform 0.25s;
  pointer-events: none;
}
.circle-indicator > svg.ind { width: 60%; height: 60%; }

/* ── spinner ─────────────────────────────────── */
.ind-spinner {
  width: 48%; height: 48%;
  border: 3px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%; opacity: 0;
  animation: ind-spin 0.9s linear infinite;
}
@keyframes ind-spin {
  from { transform: scale(1) rotate(0deg) !important; }
  to   { transform: scale(1) rotate(360deg) !important; }
}

/* ── 思考点 ──────────────────────────────────── */
.ind-thinking {
  display: flex; align-items: center; justify-content: center;
  gap: 8px; width: 60%; height: 60%;
}
.ind-thinking .dot {
  width: 10px; height: 10px; border-radius: 50%;
  background: currentColor; opacity: 0.3;
  animation: thinking-dot 1.25s ease-in-out infinite;
}
.ind-thinking .dot:nth-child(1) { animation-delay: 0s; }
.ind-thinking .dot:nth-child(2) { animation-delay: 0.16s; }
.ind-thinking .dot:nth-child(3) { animation-delay: 0.32s; }

/* ── 频谱条 ──────────────────────────────────── */
.ind-bars {
  display: flex; align-items: center; gap: 5px; height: 42%;
}
.ind-bars .bar {
  width: 4px; min-height: 4px; border-radius: 3px;
  background: currentColor;
  --h: var(--bar0, 0);
  height: calc(4px + var(--h) * 36px);
  transition: height 0.08s ease-out, opacity 0.08s ease-out;
  opacity: calc(0.55 + 0.45 * var(--h));
}

/* ── 声波 ────────────────────────────────────── */
.ind-voice .wave {
  transform-origin: 50% 50%;
  animation: voice-wave 1.35s ease-out infinite;
}
.ind-voice .wave-1 { animation-delay: 0s; }
.ind-voice .wave-2 { animation-delay: 0.35s; }

/* ── idle 图标弱提亮 ───────────────────────────── */
.ind-mic { color: color-mix(in srgb, var(--glow, var(--accent)) 85%, white); }

/* ── 可见性 ─────────────────────────────────── */
.state-idle             .ind-mic,
.state-connecting       .ind-spinner,
.state-listening        .ind-bars,
.state-user-speaking    .ind-bars,
.state-processing       .ind-thinking,
.state-ai-speaking      .ind-voice,
.state-error            .ind-error { opacity: 1; transform: scale(1); }

/* ── 动画增强 ────────────────────────────────── */
.state-idle .circle-ring { animation: breathe 2.8s ease-in-out infinite; }

.state-connecting .circle-glow,
.state-listening .circle-glow,
.state-user-speaking .circle-glow { animation: breathe 2s ease-in-out infinite; }

.state-processing .circle-ring-outer {
  opacity: 0.35; animation: ring-out 1.8s ease-out infinite;
}
.state-processing .circle-ring { animation: breathe 1.8s ease-in-out infinite; }

.state-ai-speaking .circle-glow {
  opacity: calc(0.4 + var(--audio-level, 0) * 0.55);
  transform: scale(calc(1 + var(--audio-level, 0) * 0.18));
  transition: opacity 0.08s ease-out, transform 0.12s ease-out, background 0.25s;
  animation: none;
}
.state-ai-speaking .circle-core { animation: core-breathe 1.6s ease-in-out infinite; }
.state-ai-speaking .circle-ring-outer {
  opacity: 0.35; animation: ring-out 1.6s ease-out infinite;
}

.state-error .circle-glow {
  opacity: 0.7; animation: error-pulse 1s ease-in-out infinite;
}

/* ★ 悬停时辉光增强 ────────────────────────────── */
.circle:hover ~ .circle-glow {
  opacity: 0.7;
  filter: blur(16px);
}

/* ── 关键帧 ──────────────────────────────────── */
@keyframes breathe {
  0%, 100% { transform: translate(-50%, -50%) scale(1); opacity: 0.4; }
  50%      { transform: translate(-50%, -50%) scale(1.06); opacity: 0.15; }
}
@keyframes core-breathe {
  0%, 100% { transform: scale(1); }
  50%      { transform: scale(1.04); }
}
@keyframes ring-out {
  0%   { transform: translate(-50%, -50%) scale(1); opacity: 0.35; }
  100% { transform: translate(-50%, -50%) scale(1.2); opacity: 0; }
}
@keyframes thinking-dot {
  0%, 100% { opacity: 0.3; transform: scale(0.8); }
  50%      { opacity: 1; transform: scale(1.2); }
}
@keyframes voice-wave {
  0%, 100% { opacity: 0.15; }
  50%      { opacity: 0.7; }
}
@keyframes error-pulse {
  0%, 100% { opacity: 0.7; }
  50%      { opacity: 0.3; }
}
</style>
