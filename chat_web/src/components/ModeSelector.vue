<!--
  模式选择器 — ModeSelector.vue
  光谱主题切换：暗夜紫 | 晨光白 | 暮光暖 | 森语绿
-->
<template>
  <div class="mode-selector" :class="{ 'mode-selector--compact': compact }" role="radiogroup" aria-label="主题模式">
    <button
      v-for="mode in modes"
      :key="mode.value"
      class="mode-btn"
      :class="{ 'mode-btn--active': activeMode === mode.value }"
      :style="{ background: mode.color }"
      :aria-label="mode.label"
      :aria-checked="activeMode === mode.value"
      role="radio"
      @click="setMode(mode.value)"
    >
      <span v-if="activeMode === mode.value" class="mode-btn__check">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
          <polyline points="20 6 9 17 4 12"/>
        </svg>
      </span>
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref, watchEffect } from 'vue';

defineProps<{
  compact?: boolean;
}>();

type Theme = 'nocturne' | 'daylight' | 'ember' | 'verdant';

const modes = [
  { value: 'nocturne' as Theme, label: '暗夜紫', color: '#7c5cfc' },
  { value: 'daylight' as Theme, label: '晨光白', color: '#4468f0' },
  { value: 'ember' as Theme, label: '暮光暖', color: '#f08c3c' },
  { value: 'verdant' as Theme, label: '森语绿', color: '#5aab7a' },
];

/** 从 localStorage 或系统偏好读取初始模式 */
function getInitialTheme(): Theme {
  const stored = localStorage.getItem('theme-mode') as Theme | null;
  if (stored && ['nocturne', 'daylight', 'ember', 'verdant'].includes(stored)) return stored;
  // 系统暗色偏好 → nocturne，否则 daylight
  if (window.matchMedia('(prefers-color-scheme: dark)').matches) return 'nocturne';
  return 'daylight';
}

const activeMode = ref<Theme>(getInitialTheme());

/** 应用主题到 <html> */
watchEffect(() => {
  document.documentElement.setAttribute('data-theme', activeMode.value);
  localStorage.setItem('theme-mode', activeMode.value);
});

function setMode(mode: Theme) {
  activeMode.value = mode;
}
</script>

<style scoped>
.mode-selector {
  display: flex;
  gap: 6px;
  padding: 5px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
}

.mode-btn {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  border: 2px solid transparent;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s var(--ease-out);
  position: relative;
  flex-shrink: 0;
}

.mode-btn:hover {
  border-color: var(--text-muted);
  transform: scale(1.1);
}

.mode-btn--active {
  border-color: var(--accent);
  box-shadow: 0 0 12px var(--accent-glow);
}

.mode-btn__check {
  display: flex;
  align-items: center;
  justify-content: center;
}

.mode-selector--compact {
  flex-direction: column;
  gap: 5px;
  padding: 0;
  background: transparent;
  border: none;
}
.mode-selector--compact .mode-btn {
  width: 22px;
  height: 22px;
  border-radius: 6px;
}

/* 移动端调整 */
@media (max-width: 1024px) {
  .mode-selector { gap: 4px; padding: 4px; }
  .mode-btn { width: 24px; height: 24px; border-radius: 6px; }
}
</style>
