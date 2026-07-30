<!--
  模式选择器 — ModeSelector.vue
  菜单栏只展示当前主题色块，点击弹出/隐藏主题画廊
  画廊内每个卡片独立渲染自身主题颜色，不受当前应用主题影响
-->
<template>
  <div class="mode-selector" :class="{ 'mode-selector--compact': compact }" role="radiogroup" aria-label="主题模式">
    <!-- 当前已选主题色块 -->
    <button
      class="mode-btn mode-btn--current"
      :style="{ background: currentMode?.color }"
      :title="`${currentMode?.label} — 点击切换主题`"
      @click="galleryOpen = !galleryOpen"
    >
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" :stroke="isLight(currentMode?.value ?? '') ? '#333' : '#fff'" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="20 6 9 17 4 12"/>
      </svg>
    </button>

    <!-- 展开模式下显示主题名称 + 切换箭头 -->
    <span v-if="!compact" class="mode-label" @click="galleryOpen = !galleryOpen">
      {{ currentMode?.label }}
      <svg
        width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"
        class="mode-chevron" :class="{ 'mode-chevron--open': galleryOpen }"
      >
        <polyline points="6 9 12 15 18 9"/>
      </svg>
    </span>
  </div>

  <!-- 主题画廊弹窗 -->
  <Teleport to="body">
    <div v-if="galleryOpen" class="theme-gallery-overlay" @click.self="galleryOpen = false">
      <div class="theme-gallery" :class="`theme-gallery--${activeMode}`">
        <header class="theme-gallery__header">
          <h2>主题画廊</h2>
          <button class="theme-gallery__close" @click="galleryOpen = false">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
        </header>

        <div class="theme-gallery__grid">
          <div
            v-for="mode in allModes"
            :key="mode.value"
            class="theme-card"
            :class="{ 'theme-card--active': activeMode === mode.value }"
            :data-theme-card="mode.value"
            :style="{ '--card-accent': mode.color }"
            @click="previewMode = mode"
          >
            <!-- 预览区域：跑马灯展示主题名+描述 -->
            <div class="theme-card__preview">
              <div class="theme-card__marquee">
                <span class="theme-card__marquee-text">
                  {{ mode.label }} · {{ mode.desc }} &nbsp;&nbsp;│&nbsp;&nbsp;
                  {{ mode.label }} · {{ mode.desc }} &nbsp;&nbsp;│&nbsp;&nbsp;
                  {{ mode.label }} · {{ mode.desc }}
                </span>
              </div>
              <span v-if="activeMode === mode.value" class="theme-card__badge">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>
                使用中
              </span>
            </div>
            <div class="theme-card__info">
              <span class="theme-card__dot" :style="{ background: mode.color }" />
              <span class="theme-card__name">{{ mode.label }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 大图预览浮层 -->
    <div v-if="previewMode" class="theme-preview-overlay" @click.self="previewMode = null">
      <div class="theme-preview" :data-theme-preview="previewMode.value">
        <button class="theme-preview__close" @click="previewMode = null">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
        </button>

        <div class="theme-preview__hero">
          <div class="theme-preview__mock">
            <div class="theme-preview__mock-sidebar" />
            <div class="theme-preview__mock-content">
              <div class="theme-preview__mock-line theme-preview__mock-line--h" />
              <div class="theme-preview__mock-line" />
              <div class="theme-preview__mock-line theme-preview__mock-line--short" />
              <div class="theme-preview__mock-card">
                <div class="theme-preview__mock-card-line" />
                <div class="theme-preview__mock-card-line theme-preview__mock-card-line--s" />
              </div>
            </div>
          </div>
        </div>

        <div class="theme-preview__body">
          <h3>
            <span class="theme-preview__dot" :style="{ background: previewMode.color }" />
            {{ previewMode.label }}
          </h3>
          <p class="theme-preview__desc">{{ previewMode.desc }}</p>
          <div class="theme-preview__actions">
            <button
              class="theme-preview__apply"
              :class="{ 'theme-preview__apply--active': activeMode === previewMode.value }"
              :disabled="activeMode === previewMode.value"
              @click="setMode(previewMode.value); previewMode = null"
            >
              {{ activeMode === previewMode.value ? '已应用' : '应用此主题' }}
            </button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { ref, computed, watchEffect } from 'vue';

defineProps<{
  compact?: boolean;
}>();

type Theme = 'nocturne' | 'obsidian' | 'ember' | 'daylight' | 'verdant' | 'sakura' | 'ocean' | 'lavender' | 'graphite' | 'sunset';

interface ThemeInfo { value: Theme; label: string; color: string; desc: string }

const allModes: ThemeInfo[] = [
  { value: 'nocturne', label: '暗夜紫', color: '#7c5cfc', desc: '深邃紫调，适合专注创作与深夜使用' },
  { value: 'obsidian', label: '炫酷黑', color: '#2a2a3c', desc: '极致暗黑，金色点缀，科技感十足' },
  { value: 'ember', label: '暮光暖', color: '#f08c3c', desc: '暖橙色调，就像夕阳余晖洒在桌面' },
  { value: 'daylight', label: '晨光白', color: '#e8e8ec', desc: '通透明亮，适合白天长时间阅读' },
  { value: 'verdant', label: '森语绿', color: '#5aab7a', desc: '自然绿色，护眼温和，减轻视疲劳' },
  { value: 'sakura', label: '樱花粉', color: '#f0a8c8', desc: '柔粉暖调，温柔甜美，轻松对话' },
  { value: 'ocean', label: '深海蓝', color: '#4a90d9', desc: '深沉蓝调，沉浸专注，适合心流状态' },
  { value: 'lavender', label: '薰衣草', color: '#b8a0d0', desc: '淡紫雅致，柔和优雅，长时阅读不倦' },
  { value: 'graphite', label: '石墨灰', color: '#8888a0', desc: '中性灰阶，极简专业，无干扰工作' },
  { value: 'sunset', label: '日落橙', color: '#e08050', desc: '暖橙奶调，温馨放松，傍晚沉浸式体验' },
];

function getInitialTheme(): Theme {
  const stored = localStorage.getItem('theme-mode') as Theme | null;
  const valid = allModes.map(m => m.value);
  if (stored && valid.includes(stored)) return stored;
  if (window.matchMedia('(prefers-color-scheme: dark)').matches) return 'nocturne';
  return 'daylight';
}

const activeMode = ref<Theme>(getInitialTheme());
const galleryOpen = ref(false);
const previewMode = ref<ThemeInfo | null>(null);

const currentMode = computed(() => allModes.find(m => m.value === activeMode.value) ?? allModes[0]);

/** 应用主题到 <html> */
watchEffect(() => {
  document.documentElement.setAttribute('data-theme', activeMode.value);
  localStorage.setItem('theme-mode', activeMode.value);
});

function setMode(mode: Theme) {
  activeMode.value = mode;
  galleryOpen.value = false;
}

function isLight(mode: Theme) {
  return ['daylight', 'sakura', 'lavender', 'sunset'].includes(mode);
}
</script>

<style scoped>
/* ── 菜单栏：当前主题色块 + 名称 ── */
.mode-selector {
  display: flex; align-items: center; gap: 8px;
  padding: 5px 8px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: border-color .15s;
}
.mode-selector:hover { border-color: var(--text-muted); }

.mode-selector--compact {
  padding: 0;
  background: transparent; border: none;
  flex-direction: column; gap: 0;
}

.mode-btn { flex-shrink: 0; }
.mode-btn--current {
  width: 28px; height: 28px; border-radius: 7px;
  border: 2px solid var(--accent);
  box-shadow: 0 0 12px var(--accent-glow);
  cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  transition: transform .15s;
}
.mode-btn--current:hover { transform: scale(1.1); }
.mode-selector--compact .mode-btn--current {
  width: 22px; height: 22px; border-radius: 6px;
}

.mode-label {
  font-size: 13px; font-weight: 600; color: var(--text-secondary);
  white-space: nowrap;
  display: flex; align-items: center; gap: 4px;
  cursor: pointer;
  user-select: none;
}
.mode-label:hover { color: var(--text-primary); }

.mode-chevron {
  transition: transform .2s;
}
.mode-chevron--open {
  transform: rotate(180deg);
}

/* ═══════════════════════════════════════════════
   主题画廊弹窗 — 外层始终跟随当前应用主题
   ═══════════════════════════════════════════════ */
.theme-gallery-overlay {
  position: fixed; inset: 0; z-index: 9000;
  display: flex; align-items: center; justify-content: center;
  background: rgba(0, 0, 0, 0.6);
  backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
  animation: galleryFadeIn .2s;
}
@keyframes galleryFadeIn { from { opacity: 0 } to { opacity: 1 } }

.theme-gallery {
  width: min(680px, 92vw);
  max-height: 85vh;
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-float);
  overflow: hidden;
  display: flex; flex-direction: column;
  animation: gallerySlideUp .25s var(--ease-out);
}
@keyframes gallerySlideUp { from { opacity: 0; transform: translateY(20px) } to { opacity: 1; transform: translateY(0) } }

.theme-gallery__header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 18px 24px;
  border-bottom: 1px solid var(--border);
}
.theme-gallery__header h2 {
  font-size: 18px; font-weight: 700; letter-spacing: -.01em;
  color: var(--text-primary); margin: 0;
}
.theme-gallery__close {
  width: 36px; height: 36px; border-radius: var(--radius-sm);
  border: 1px solid rgba(var(--border-rgb), .4);
  background: transparent; color: var(--text-muted);
  display: flex; align-items: center; justify-content: center;
  cursor: pointer; transition: background .15s, color .15s;
}
.theme-gallery__close:hover { background: var(--glass-hover); color: var(--text-primary); }

.theme-gallery__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 12px;
  padding: 20px 24px 24px;
  overflow-y: auto;
  scrollbar-width: thin;
  scrollbar-color: var(--text-muted) transparent;
}

/* ── 每个卡片：通过 data-theme-card 覆写变量，独立展示主题颜色 ── */
.theme-card {
  cursor: pointer;
  border-radius: var(--radius-md);
  border-width: 1px;
  border-style: solid;
  overflow: hidden;
  transition: border-color .2s, box-shadow .2s, transform .15s;
  /* 背景和边框由 data-theme-card 覆写 */
}
.theme-card:hover {
  border-color: var(--card-accent);
  box-shadow: 0 4px 16px rgba(0,0,0,.15), 0 0 0 1px var(--card-accent);
  transform: translateY(-2px);
}
.theme-card--active {
  border-color: var(--card-accent);
  box-shadow: 0 0 0 1px var(--card-accent), 0 0 16px color-mix(in srgb, var(--card-accent) 30%, transparent);
}

/* ── 各主题卡片独立颜色覆写 ── */
/* 暗夜紫 */
.theme-card[data-theme-card="nocturne"] {
  background: #1d1838;
  border-color: rgba(40, 36, 82, 0.6);
}
.theme-card[data-theme-card="nocturne"] .theme-card__name { color: #e8e6f4; }
.theme-card[data-theme-card="nocturne"] .theme-card__preview { background: linear-gradient(135deg, #151128 0%, #30285e 100%); }
.theme-card[data-theme-card="nocturne"] .theme-card__marquee-text { color: rgba(255,255,255,.85); text-shadow: 0 1px 4px rgba(0,0,0,.25); }
/* 炫酷黑 */
.theme-card[data-theme-card="obsidian"] {
  background: #1a1712;
  border-color: rgba(45, 40, 32, 0.6);
}
.theme-card[data-theme-card="obsidian"] .theme-card__name { color: #f0efe8; }
.theme-card[data-theme-card="obsidian"] .theme-card__preview { background: linear-gradient(135deg, #120f0c 0%, #2b261e 100%); }
.theme-card[data-theme-card="obsidian"] .theme-card__marquee-text { color: rgba(255,255,255,.85); text-shadow: 0 1px 4px rgba(0,0,0,.25); }
/* 暮光暖 */
.theme-card[data-theme-card="ember"] {
  background: #1d1610;
  border-color: rgba(53, 42, 32, 0.6);
}
.theme-card[data-theme-card="ember"] .theme-card__name { color: #f0e8e0; }
.theme-card[data-theme-card="ember"] .theme-card__preview { background: linear-gradient(135deg, #140e0a 0%, #32261c 100%); }
.theme-card[data-theme-card="ember"] .theme-card__marquee-text { color: rgba(255,255,255,.85); text-shadow: 0 1px 4px rgba(0,0,0,.25); }
/* 晨光白 */
.theme-card[data-theme-card="daylight"] {
  background: #f9fafe;
  border-color: rgba(221, 224, 238, 0.8);
}
.theme-card[data-theme-card="daylight"] .theme-card__name { color: #1a1e30; }
.theme-card[data-theme-card="daylight"] .theme-card__preview { background: linear-gradient(135deg, #f2f5fc 0%, #eceff8 100%); }
.theme-card[data-theme-card="daylight"] .theme-card__marquee-text { color: rgba(0,0,0,.8); text-shadow: 0 1px 3px rgba(255,255,255,.3); }
/* 森语绿 */
.theme-card[data-theme-card="verdant"] {
  background: #141c16;
  border-color: rgba(30, 50, 38, 0.6);
}
.theme-card[data-theme-card="verdant"] .theme-card__name { color: #e4ede6; }
.theme-card[data-theme-card="verdant"] .theme-card__preview { background: linear-gradient(135deg, #0d130f 0%, #253129 100%); }
.theme-card[data-theme-card="verdant"] .theme-card__marquee-text { color: rgba(255,255,255,.85); text-shadow: 0 1px 4px rgba(0,0,0,.25); }
/* 樱花粉 */
.theme-card[data-theme-card="sakura"] {
  background: #fff7f9;
  border-color: rgba(240, 208, 218, 0.8);
}
.theme-card[data-theme-card="sakura"] .theme-card__name { color: #3d2c34; }
.theme-card[data-theme-card="sakura"] .theme-card__preview { background: linear-gradient(135deg, #fcf0f4 0%, #fae4ec 100%); }
.theme-card[data-theme-card="sakura"] .theme-card__marquee-text { color: rgba(0,0,0,.8); text-shadow: 0 1px 3px rgba(255,255,255,.3); }
/* 深海蓝 */
.theme-card[data-theme-card="ocean"] {
  background: #11233e;
  border-color: rgba(26, 52, 88, 0.6);
}
.theme-card[data-theme-card="ocean"] .theme-card__name { color: #e0eaf4; }
.theme-card[data-theme-card="ocean"] .theme-card__preview { background: linear-gradient(135deg, #0c192c 0%, #1f3a64 100%); }
.theme-card[data-theme-card="ocean"] .theme-card__marquee-text { color: rgba(255,255,255,.85); text-shadow: 0 1px 4px rgba(0,0,0,.25); }
/* 薰衣草 */
.theme-card[data-theme-card="lavender"] {
  background: #fbf8fd;
  border-color: rgba(222, 212, 238, 0.8);
}
.theme-card[data-theme-card="lavender"] .theme-card__name { color: #2c2840; }
.theme-card[data-theme-card="lavender"] .theme-card__preview { background: linear-gradient(135deg, #f4f0fa 0%, #ede4f6 100%); }
.theme-card[data-theme-card="lavender"] .theme-card__marquee-text { color: rgba(0,0,0,.8); text-shadow: 0 1px 3px rgba(255,255,255,.3); }
/* 石墨灰 */
.theme-card[data-theme-card="graphite"] {
  background: #24242e;
  border-color: rgba(50, 50, 66, 0.6);
}
.theme-card[data-theme-card="graphite"] .theme-card__name { color: #e6e6ec; }
.theme-card[data-theme-card="graphite"] .theme-card__preview { background: linear-gradient(135deg, #1c1c24 0%, #363644 100%); }
.theme-card[data-theme-card="graphite"] .theme-card__marquee-text { color: rgba(255,255,255,.85); text-shadow: 0 1px 4px rgba(0,0,0,.25); }
/* 日落橙 */
.theme-card[data-theme-card="sunset"] {
  background: #fefbf7;
  border-color: rgba(238, 216, 192, 0.8);
}
.theme-card[data-theme-card="sunset"] .theme-card__name { color: #3a2818; }
.theme-card[data-theme-card="sunset"] .theme-card__preview { background: linear-gradient(135deg, #faf4ea 0%, #f6e8d4 100%); }
.theme-card[data-theme-card="sunset"] .theme-card__marquee-text { color: rgba(0,0,0,.8); text-shadow: 0 1px 3px rgba(255,255,255,.3); }

/* 卡片内的跑马灯预览 */
.theme-card__preview {
  height: 90px; position: relative; overflow: hidden;
  border-bottom: 1px solid rgba(0,0,0,.1);
  display: flex; align-items: center;
}
.theme-card__marquee {
  width: 100%;
  overflow: hidden;
  white-space: nowrap;
  padding: 0 12px;
}
.theme-card__marquee-text {
  display: inline-block;
  font-size: 16px;
  font-weight: 700;
  letter-spacing: .03em;
  animation: themeMarquee 18s linear infinite;
  white-space: nowrap;
}

@keyframes themeMarquee {
  0% { transform: translateX(0); }
  100% { transform: translateX(-50%); }
}

/* 悬停时暂停跑马灯 */
.theme-card:hover .theme-card__marquee-text {
  animation-play-state: paused;
}

.theme-card__badge {
  position: absolute; top: 6px; right: 6px;
  display: flex; align-items: center; gap: 4px;
  padding: 3px 7px; border-radius: 4px;
  background: rgba(0,0,0,.55); color: #fff;
  font-size: 10px; font-weight: 600;
  backdrop-filter: blur(4px); -webkit-backdrop-filter: blur(4px);
}

.theme-card__info {
  display: flex; align-items: center; gap: 7px;
  padding: 10px 12px;
}
.theme-card__dot {
  width: 10px; height: 10px; border-radius: 50%; flex-shrink: 0;
}

/* ═══════════════════════════════════════════════
   大图预览浮层 — 独立渲染目标主题颜色
   ═══════════════════════════════════════════════ */
.theme-preview-overlay {
  position: fixed; inset: 0; z-index: 9100;
  display: flex; align-items: center; justify-content: center;
  background: rgba(0,0,0,.7);
  backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
  animation: galleryFadeIn .15s;
}

.theme-preview {
  width: min(560px, 94vw); position: relative;
  border-radius: var(--radius-xl);
  overflow: hidden;
  animation: gallerySlideUp .2s var(--ease-out);
  /* 背景、文字、边框由 data-theme-preview 覆写 */
}

/* ── 各主题预览独立颜色覆写 ── */
/* 暗夜紫 */
.theme-preview[data-theme-preview="nocturne"] {
  background: #1d1838;
  border: 1px solid rgba(40, 36, 82, 0.5);
  box-shadow: 0 16px 48px rgba(12, 8, 28, 0.65), 0 0 48px rgba(124, 92, 252, 0.12);
}
.theme-preview[data-theme-preview="nocturne"] .theme-preview__hero { background: #151128; }
.theme-preview[data-theme-preview="nocturne"] .theme-preview__body h3 { color: #e8e6f4; }
.theme-preview[data-theme-preview="nocturne"] .theme-preview__desc { color: #9890b8; }
.theme-preview[data-theme-preview="nocturne"] .theme-preview__mock-sidebar { background: #30285e; }
.theme-preview[data-theme-preview="nocturne"] .theme-preview__mock-line--h { background: #e8e6f4; }
.theme-preview[data-theme-preview="nocturne"] .theme-preview__mock-line { background: #9890b8; }
.theme-preview[data-theme-preview="nocturne"] .theme-preview__mock-line--short { background: #60587a; }
.theme-preview[data-theme-preview="nocturne"] .theme-preview__mock-card-line { background: #9890b8; }
.theme-preview[data-theme-preview="nocturne"] .theme-preview__mock-card-line--s { background: #60587a; }

/* 炫酷黑 */
.theme-preview[data-theme-preview="obsidian"] {
  background: #1a1712;
  border: 1px solid rgba(45, 40, 32, 0.5);
  box-shadow: 0 16px 48px rgba(10, 8, 4, 0.75), 0 0 48px rgba(230, 180, 80, 0.12);
}
.theme-preview[data-theme-preview="obsidian"] .theme-preview__hero { background: #120f0c; }
.theme-preview[data-theme-preview="obsidian"] .theme-preview__body h3 { color: #f0efe8; }
.theme-preview[data-theme-preview="obsidian"] .theme-preview__desc { color: #a09888; }
.theme-preview[data-theme-preview="obsidian"] .theme-preview__mock-sidebar { background: #2b261e; }
.theme-preview[data-theme-preview="obsidian"] .theme-preview__mock-line--h { background: #f0efe8; }
.theme-preview[data-theme-preview="obsidian"] .theme-preview__mock-line { background: #a09888; }
.theme-preview[data-theme-preview="obsidian"] .theme-preview__mock-line--short { background: #6a6252; }
.theme-preview[data-theme-preview="obsidian"] .theme-preview__mock-card-line { background: #a09888; }
.theme-preview[data-theme-preview="obsidian"] .theme-preview__mock-card-line--s { background: #6a6252; }

/* 暮光暖 */
.theme-preview[data-theme-preview="ember"] {
  background: #1d1610;
  border: 1px solid rgba(53, 42, 32, 0.5);
  box-shadow: 0 16px 48px rgba(14, 8, 4, 0.7), 0 0 48px rgba(240, 140, 60, 0.12);
}
.theme-preview[data-theme-preview="ember"] .theme-preview__hero { background: #140e0a; }
.theme-preview[data-theme-preview="ember"] .theme-preview__body h3 { color: #f0e8e0; }
.theme-preview[data-theme-preview="ember"] .theme-preview__desc { color: #a89888; }
.theme-preview[data-theme-preview="ember"] .theme-preview__mock-sidebar { background: #32261c; }
.theme-preview[data-theme-preview="ember"] .theme-preview__mock-line--h { background: #f0e8e0; }
.theme-preview[data-theme-preview="ember"] .theme-preview__mock-line { background: #a89888; }
.theme-preview[data-theme-preview="ember"] .theme-preview__mock-line--short { background: #6b5d50; }
.theme-preview[data-theme-preview="ember"] .theme-preview__mock-card-line { background: #a89888; }
.theme-preview[data-theme-preview="ember"] .theme-preview__mock-card-line--s { background: #6b5d50; }

/* 晨光白 */
.theme-preview[data-theme-preview="daylight"] {
  background: #f9fafe;
  border: 1px solid rgba(221, 224, 238, 0.8);
  box-shadow: 0 16px 48px rgba(24, 30, 48, 0.14), 0 0 48px rgba(68, 104, 240, 0.08);
}
.theme-preview[data-theme-preview="daylight"] .theme-preview__hero { background: #f2f5fc; }
.theme-preview[data-theme-preview="daylight"] .theme-preview__body h3 { color: #1a1e30; }
.theme-preview[data-theme-preview="daylight"] .theme-preview__desc { color: #586080; }
.theme-preview[data-theme-preview="daylight"] .theme-preview__mock-sidebar { background: #eceff8; }
.theme-preview[data-theme-preview="daylight"] .theme-preview__mock-line--h { background: #1a1e30; }
.theme-preview[data-theme-preview="daylight"] .theme-preview__mock-line { background: #586080; }
.theme-preview[data-theme-preview="daylight"] .theme-preview__mock-line--short { background: #959ab5; }
.theme-preview[data-theme-preview="daylight"] .theme-preview__mock-card-line { background: #586080; }
.theme-preview[data-theme-preview="daylight"] .theme-preview__mock-card-line--s { background: #959ab5; }

/* 森语绿 */
.theme-preview[data-theme-preview="verdant"] {
  background: #141c16;
  border: 1px solid rgba(30, 50, 38, 0.5);
  box-shadow: 0 16px 48px rgba(8, 14, 10, 0.65), 0 0 48px rgba(90, 171, 122, 0.12);
}
.theme-preview[data-theme-preview="verdant"] .theme-preview__hero { background: #0d130f; }
.theme-preview[data-theme-preview="verdant"] .theme-preview__body h3 { color: #e4ede6; }
.theme-preview[data-theme-preview="verdant"] .theme-preview__desc { color: #8ca896; }
.theme-preview[data-theme-preview="verdant"] .theme-preview__mock-sidebar { background: #253129; }
.theme-preview[data-theme-preview="verdant"] .theme-preview__mock-line--h { background: #e4ede6; }
.theme-preview[data-theme-preview="verdant"] .theme-preview__mock-line { background: #8ca896; }
.theme-preview[data-theme-preview="verdant"] .theme-preview__mock-line--short { background: #56705e; }
.theme-preview[data-theme-preview="verdant"] .theme-preview__mock-card-line { background: #8ca896; }
.theme-preview[data-theme-preview="verdant"] .theme-preview__mock-card-line--s { background: #56705e; }

/* 樱花粉 */
.theme-preview[data-theme-preview="sakura"] {
  background: #fff7f9;
  border: 1px solid rgba(240, 208, 218, 0.8);
  box-shadow: 0 16px 48px rgba(200, 140, 160, 0.25), 0 0 48px rgba(240, 168, 200, 0.12);
}
.theme-preview[data-theme-preview="sakura"] .theme-preview__hero { background: #fcf0f4; }
.theme-preview[data-theme-preview="sakura"] .theme-preview__body h3 { color: #3d2c34; }
.theme-preview[data-theme-preview="sakura"] .theme-preview__desc { color: #8a6e7a; }
.theme-preview[data-theme-preview="sakura"] .theme-preview__mock-sidebar { background: #fae4ec; }
.theme-preview[data-theme-preview="sakura"] .theme-preview__mock-line--h { background: #3d2c34; }
.theme-preview[data-theme-preview="sakura"] .theme-preview__mock-line { background: #8a6e7a; }
.theme-preview[data-theme-preview="sakura"] .theme-preview__mock-line--short { background: #bca0a8; }
.theme-preview[data-theme-preview="sakura"] .theme-preview__mock-card-line { background: #8a6e7a; }
.theme-preview[data-theme-preview="sakura"] .theme-preview__mock-card-line--s { background: #bca0a8; }

/* 深海蓝 */
.theme-preview[data-theme-preview="ocean"] {
  background: #11233e;
  border: 1px solid rgba(26, 52, 88, 0.5);
  box-shadow: 0 16px 48px rgba(6, 14, 28, 0.75), 0 0 48px rgba(74, 144, 217, 0.12);
}
.theme-preview[data-theme-preview="ocean"] .theme-preview__hero { background: #0c192c; }
.theme-preview[data-theme-preview="ocean"] .theme-preview__body h3 { color: #e0eaf4; }
.theme-preview[data-theme-preview="ocean"] .theme-preview__desc { color: #8aacc8; }
.theme-preview[data-theme-preview="ocean"] .theme-preview__mock-sidebar { background: #1f3a64; }
.theme-preview[data-theme-preview="ocean"] .theme-preview__mock-line--h { background: #e0eaf4; }
.theme-preview[data-theme-preview="ocean"] .theme-preview__mock-line { background: #8aacc8; }
.theme-preview[data-theme-preview="ocean"] .theme-preview__mock-line--short { background: #507090; }
.theme-preview[data-theme-preview="ocean"] .theme-preview__mock-card-line { background: #8aacc8; }
.theme-preview[data-theme-preview="ocean"] .theme-preview__mock-card-line--s { background: #507090; }

/* 薰衣草 */
.theme-preview[data-theme-preview="lavender"] {
  background: #fbf8fd;
  border: 1px solid rgba(222, 212, 238, 0.8);
  box-shadow: 0 16px 48px rgba(160, 140, 200, 0.22), 0 0 48px rgba(184, 160, 208, 0.1);
}
.theme-preview[data-theme-preview="lavender"] .theme-preview__hero { background: #f4f0fa; }
.theme-preview[data-theme-preview="lavender"] .theme-preview__body h3 { color: #2c2840; }
.theme-preview[data-theme-preview="lavender"] .theme-preview__desc { color: #7a70a0; }
.theme-preview[data-theme-preview="lavender"] .theme-preview__mock-sidebar { background: #ede4f6; }
.theme-preview[data-theme-preview="lavender"] .theme-preview__mock-line--h { background: #2c2840; }
.theme-preview[data-theme-preview="lavender"] .theme-preview__mock-line { background: #7a70a0; }
.theme-preview[data-theme-preview="lavender"] .theme-preview__mock-line--short { background: #b0a8c8; }
.theme-preview[data-theme-preview="lavender"] .theme-preview__mock-card-line { background: #7a70a0; }
.theme-preview[data-theme-preview="lavender"] .theme-preview__mock-card-line--s { background: #b0a8c8; }

/* 石墨灰 */
.theme-preview[data-theme-preview="graphite"] {
  background: #24242e;
  border: 1px solid rgba(50, 50, 66, 0.5);
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.65), 0 0 40px rgba(136, 136, 160, 0.06);
}
.theme-preview[data-theme-preview="graphite"] .theme-preview__hero { background: #1c1c24; }
.theme-preview[data-theme-preview="graphite"] .theme-preview__body h3 { color: #e6e6ec; }
.theme-preview[data-theme-preview="graphite"] .theme-preview__desc { color: #a0a0b0; }
.theme-preview[data-theme-preview="graphite"] .theme-preview__mock-sidebar { background: #363644; }
.theme-preview[data-theme-preview="graphite"] .theme-preview__mock-line--h { background: #e6e6ec; }
.theme-preview[data-theme-preview="graphite"] .theme-preview__mock-line { background: #a0a0b0; }
.theme-preview[data-theme-preview="graphite"] .theme-preview__mock-line--short { background: #6a6a7a; }
.theme-preview[data-theme-preview="graphite"] .theme-preview__mock-card-line { background: #a0a0b0; }
.theme-preview[data-theme-preview="graphite"] .theme-preview__mock-card-line--s { background: #6a6a7a; }

/* 日落橙 */
.theme-preview[data-theme-preview="sunset"] {
  background: #fefbf7;
  border: 1px solid rgba(238, 216, 192, 0.8);
  box-shadow: 0 16px 48px rgba(200, 160, 120, 0.25), 0 0 48px rgba(224, 128, 80, 0.12);
}
.theme-preview[data-theme-preview="sunset"] .theme-preview__hero { background: #faf4ea; }
.theme-preview[data-theme-preview="sunset"] .theme-preview__body h3 { color: #3a2818; }
.theme-preview[data-theme-preview="sunset"] .theme-preview__desc { color: #8a6e50; }
.theme-preview[data-theme-preview="sunset"] .theme-preview__mock-sidebar { background: #f6e8d4; }
.theme-preview[data-theme-preview="sunset"] .theme-preview__mock-line--h { background: #3a2818; }
.theme-preview[data-theme-preview="sunset"] .theme-preview__mock-line { background: #8a6e50; }
.theme-preview[data-theme-preview="sunset"] .theme-preview__mock-line--short { background: #c0a888; }
.theme-preview[data-theme-preview="sunset"] .theme-preview__mock-card-line { background: #8a6e50; }
.theme-preview[data-theme-preview="sunset"] .theme-preview__mock-card-line--s { background: #c0a888; }

.theme-preview__close {
  position: absolute; top: 14px; right: 14px; z-index: 2;
  width: 36px; height: 36px; border-radius: 50%;
  border: 1px solid rgba(255,255,255,.15);
  background: rgba(0,0,0,.4); color: #fff;
  display: flex; align-items: center; justify-content: center;
  cursor: pointer; transition: background .15s;
  backdrop-filter: blur(4px); -webkit-backdrop-filter: blur(4px);
}
.theme-preview__close:hover { background: rgba(0,0,0,.6); }

.theme-preview__hero {
  position: relative;
  height: 220px; overflow: hidden;
}
.theme-preview__mock {
  display: flex; height: 100%; gap: 10px; padding: 20px;
}
.theme-preview__mock-sidebar {
  width: 50px; border-radius: 8px; opacity: .35;
}
.theme-preview__mock-content {
  flex: 1; display: flex; flex-direction: column; gap: 8px;
}
.theme-preview__mock-line--h {
  height: 16px; width: 40%; border-radius: 6px; opacity: .45;
}
.theme-preview__mock-line {
  height: 8px; width: 75%; border-radius: 4px; opacity: .2;
}
.theme-preview__mock-line--short {
  width: 50%; opacity: .15;
}
.theme-preview__mock-card {
  margin-top: 8px; padding: 12px;
  background: rgba(255,255,255,.04); border-radius: 8px;
}
.theme-preview__mock-card-line {
  height: 6px; width: 70%; border-radius: 3px; opacity: .18;
}
.theme-preview__mock-card-line--s {
  width: 40%; margin-top: 5px; opacity: .1;
}

.theme-preview__body {
  padding: 20px 24px 24px;
}
.theme-preview__body h3 {
  display: flex; align-items: center; gap: 10px;
  font-size: 20px; font-weight: 700; margin: 0 0 8px;
}
.theme-preview__dot {
  width: 14px; height: 14px; border-radius: 50%; flex-shrink: 0;
}
.theme-preview__desc {
  font-size: 14px; margin: 0 0 20px; line-height: 1.5;
}
.theme-preview__actions {
  display: flex; gap: 10px;
}
.theme-preview__apply {
  padding: 10px 28px; border-radius: var(--radius-md);
  border: 1px solid var(--accent);
  background: var(--accent);
  color: #fff;
  font-size: 14px; font-weight: 600; cursor: pointer;
  transition: background .15s, opacity .15s;
}
.theme-preview__apply:hover { background: var(--accent-hover); }
.theme-preview__apply:disabled {
  opacity: .5; cursor: default;
}
.theme-preview__apply--active {
  background: var(--success); border-color: var(--success);
}

@media (max-width: 768px) {
  .theme-gallery { width: 96vw; max-height: 90vh; }
  .theme-gallery__grid { grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 8px; padding: 14px; }
  .theme-card__preview { height: 70px; }
  .theme-preview { width: 96vw; }
  .theme-preview__hero { height: 160px; }
}
</style>
