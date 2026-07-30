<script setup lang="ts">
/**
 * ProcessTrace — 通用过程追踪组件
 *
 * 融合了语音日志（debug-log-panel）与内部动态（stage-process），
 * 支持 pane / floating / inline 三种布局形态。
 *
 * Props:
 *   variant   — 'pane' (固定高度面板) | 'floating' (浮层可折叠) | 'inline' (流式嵌入)
 *   entries   — 追踪条目数组
 *   title     — 面板标题（pane 模式必选）
 *   live      — 是否活跃中（显示绿色指示）
 *   compact   — 紧凑模式（padding 更小）
 *   maxHeight — pane 模式最大高度
 *   showClear — 是否显示清空按钮
 *   clearLabel— 清空按钮文案
 *   emptyHint — 空态提示文本
 *
 * Events:
 *   @clear   — 点击清空
 *   @toggle  — floating 模式展开/折叠切换，参数 (isOpen: boolean)
 */

import { ref, computed, watch } from 'vue';

// ── Entry 类型 ───────────────────────────────────────────
export interface ProcessTraceEntry {
  id: string | number;
  ts?: number;
  /** 源标签：如 asr / tts / llm / tool_call / search */
  source?: string;
  /** 阶段标签 */
  phase?: string;
  /** 来源角色名 */
  agent?: string;
  /** 日志级别 */
  level?: 'info' | 'warn' | 'error';
  /** 主文本 */
  text: string;
  /** 耗时 ms（可选，floating 模式可展示） */
  ms?: number;
  /** round 编号（可选） */
  round?: number;
}

// ── Props ────────────────────────────────────────────────
const props = withDefaults(defineProps<{
  variant?: 'pane' | 'floating' | 'inline';
  entries?: ProcessTraceEntry[];
  title?: string;
  live?: boolean;
  compact?: boolean;
  maxHeight?: string;
  showClear?: boolean;
  clearLabel?: string;
  emptyHint?: string;
}>(), {
  variant: 'pane',
  entries: () => [],
  title: '过程追踪',
  live: false,
  compact: false,
  maxHeight: '168px',
  showClear: true,
  clearLabel: '清空',
  emptyHint: '开始后，这里会滚动展示每一步',
});

const emit = defineEmits<{
  clear: [];
  toggle: [isOpen: boolean];
}>();

// ── floating 模式折叠 ───────────────────────────────────
const isOpen = ref(false);
const toggleOpen = () => {
  isOpen.value = !isOpen.value;
  emit('toggle', isOpen.value);
};

const newCount = ref(0);
let _lastSeenId = '';
watch(() => props.entries, (list) => {
  if (isOpen.value) { newCount.value = 0; _lastSeenId = list.length ? String(list[list.length - 1].id) : ''; return; }
  let n = 0;
  for (let i = list.length - 1; i >= 0; i--) {
    if (String(list[i].id) === _lastSeenId) break;
    n++;
  }
  newCount.value = Math.min(n, 99);
  _lastSeenId = list.length ? String(list[list.length - 1].id) : '';
}, { deep: true });

const onClear = () => {
  newCount.value = 0;
  _lastSeenId = '';
  emit('clear');
};

// ── 工具函数 ────────────────────────────────────────────
function formatTime(ts?: number) {
  if (!ts) return '';
  const d = new Date(ts);
  return d.getHours().toString().padStart(2, '0') + ':' +
    d.getMinutes().toString().padStart(2, '0') + ':' +
    d.getSeconds().toString().padStart(2, '0') + '.' +
    String(d.getMilliseconds()).padStart(3, '0');
}

function phaseLabel(phase?: string) {
  const m: Record<string, string> = {
    tool_call: '🔧',
    tool_result: '📋',
    search: '🔍',
    memory: '🧠',
    process: '⚙',
    tts: '🔊',
    asr: '🎤',
    llm: '🤖',
    done: '✅',
    error: '❌',
    scrape: '🕸',
  };
  return phase ? m[phase] || phase : '';
}

function levelClass(level?: string) {
  return level === 'warn' || level === 'error' ? level : '';
}
</script>

<template>
  <!-- ======== pane（面板）模式 — 类似 FreeChatStage 内部动态 ======== -->
  <section
    v-if="variant === 'pane'"
    class="ptrace ptrace--pane"
    :class="{
      'ptrace--compact': compact,
      'ptrace--live': live,
    }"
    :style="{ maxHeight }"
    :aria-label="title"
  >
    <header v-if="title" class="ptrace__head">
      <span class="ptrace__title">{{ title }}</span>
      <span class="ptrace__live-dot" :class="{ 'ptrace__live-dot--on': live }">
        {{ live ? '●' : '○' }} {{ live ? '活跃' : '待命' }}
      </span>
      <button
        v-if="showClear && entries.length"
        type="button"
        class="ptrace__clear"
        @click="onClear"
      >
        {{ clearLabel }}
      </button>
    </header>
    <div class="ptrace__feed">
      <p v-if="!entries.length" class="ptrace__empty">{{ emptyHint }}</p>
      <div
        v-for="ev in entries"
        :key="ev.id"
        class="ptrace__row"
        :class="`ptrace__row--${levelClass(ev.level) || 'info'}`"
      >
        <span v-if="ev.ts" class="ptrace__time">{{ formatTime(ev.ts) }}</span>
        <span v-if="ev.phase" class="ptrace__phase">{{ phaseLabel(ev.phase) }} {{ ev.phase }}</span>
        <span v-if="ev.source && !ev.phase" class="ptrace__source">{{ ev.source.toUpperCase() }}</span>
        <span v-if="ev.agent" class="ptrace__agent">{{ ev.agent }}</span>
        <span class="ptrace__text">{{ ev.text }}</span>
        <span v-if="ev.ms != null" class="ptrace__ms">{{ ev.ms }}ms</span>
      </div>
    </div>
  </section>

  <!-- ======== floating（浮层）模式 — 类似语音日志左下角 ======== -->
  <div
    v-if="variant === 'floating'"
    class="ptrace ptrace--floating"
  >
    <div v-if="isOpen" class="ptrace__float-scroll">
      <div
        v-for="ev in entries"
        :key="ev.id"
        class="ptrace__row ptrace__row--float"
        :class="[
          `ptrace__row--${levelClass(ev.level) || 'info'}`,
          ev.source ? `ptrace__row--src-${ev.source}` : '',
        ]"
      >
        <span v-if="ev.ts" class="ptrace__time">{{ formatTime(ev.ts) }}</span>
        <span v-if="ev.source" class="ptrace__source">{{ ev.source.toUpperCase() }}</span>
        <span v-else-if="ev.phase" class="ptrace__phase">{{ phaseLabel(ev.phase) }}</span>
        <span class="ptrace__text">{{ ev.text }}</span>
        <span v-if="ev.ms != null" class="ptrace__ms">{{ ev.ms }}ms</span>
      </div>
      <div v-if="!entries.length" class="ptrace__empty ptrace__empty--float">
        {{ emptyHint }}
      </div>
    </div>
    <div class="ptrace__float-bar">
      <button
        class="ptrace__toggle"
        :title="isOpen ? '收起' : title || '展开'"
        @click="toggleOpen"
      >
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5">
          <rect x="2" y="3" width="20" height="16" rx="2"/>
          <line x1="8" y1="8" x2="16" y2="8"/>
          <line x1="8" y1="12" x2="12" y2="12"/>
        </svg>
        <span>{{ title || '日志' }}</span>
        <span v-if="newCount" class="ptrace__badge">{{ newCount }}</span>
      </button>
      <button
        v-if="isOpen && showClear && entries.length"
        class="ptrace__clear ptrace__clear--float"
        @click="onClear"
        title="清空"
      >✕</button>
    </div>
  </div>

  <!-- ======== inline（流式嵌入）模式 — 无外框直接放内容 ======== -->
  <div
    v-if="variant === 'inline'"
    class="ptrace ptrace--inline"
  >
    <div
      v-for="ev in entries"
      :key="ev.id"
      class="ptrace__row ptrace__row--inline"
      :class="`ptrace__row--${levelClass(ev.level) || 'info'}`"
    >
      <span v-if="ev.phase" class="ptrace__phase">{{ phaseLabel(ev.phase) }} {{ ev.phase }}</span>
      <span v-if="ev.agent" class="ptrace__agent">{{ ev.agent }}</span>
      <span class="ptrace__text">{{ ev.text }}</span>
      <span v-if="ev.ms != null" class="ptrace__ms">· {{ ev.ms }}ms</span>
    </div>
  </div>
</template>

<style scoped>
/* ============================================================
   ProcessTrace — 通用过程追踪
   三种形态：pane / floating / inline 公用基础，分支差异覆盖
   ============================================================ */

/* ── 基础行 ──────────────────────────────────────────────── */
.ptrace__row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 6px;
  padding: 2px 4px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 10.5px;
  line-height: 1.45;
  color: var(--text-secondary);
}

.ptrace__row--warn { color: #c48a2a; }
.ptrace__row--error { color: #d64545; }

.ptrace__time {
  flex-shrink: 0;
  color: var(--text-muted);
  opacity: 0.85;
}

.ptrace__phase {
  flex-shrink: 0;
  padding: 0 4px;
  border-radius: 3px;
  background: rgba(var(--accent-rgb), 0.12);
  color: var(--accent);
  font-size: 10px;
}
.ptrace__row--warn .ptrace__phase { background: rgba(196, 138, 42, 0.15); color: #c48a2a; }
.ptrace__row--error .ptrace__phase { background: rgba(214, 69, 69, 0.15); color: #d64545; }

.ptrace__source {
  flex-shrink: 0;
  font-weight: 600;
  font-size: 10px;
  opacity: 0.85;
}

.ptrace__agent {
  flex-shrink: 0;
  color: var(--text-primary);
  font-weight: 600;
}

.ptrace__text {
  flex: 1 1 120px;
  min-width: 0;
  word-break: break-word;
}

.ptrace__ms {
  flex-shrink: 0;
  font-size: 10px;
  color: var(--text-muted);
  opacity: 0.75;
}

.ptrace__empty {
  margin: 4px 2px;
  color: var(--text-muted);
  font-size: 11px;
  line-height: 1.5;
  font-family: inherit;
}

/* ── badge ──────────────────────────────────────────────── */
.ptrace__badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 8px;
  background: var(--voice-error, #d64545);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
}

/* ============================================================
   PANE VARIANT
   固定高度面板，带标题栏，类似 FreeChatStage 内部动态
   ============================================================ */
.ptrace--pane {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-top: 1px solid var(--border-light);
  background: var(--bg-secondary);
}

.ptrace--pane.ptrace--live {
  border-top-color: rgba(var(--accent-rgb), 0.25);
}

.ptrace--pane.ptrace--compact {
  flex-basis: 120px;
}

.ptrace__head {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  border-bottom: 1px solid var(--border-light);
}

.ptrace__title {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--text-secondary);
}

.ptrace__live-dot {
  font-size: 10px;
  color: var(--text-muted);
}
.ptrace__live-dot--on {
  color: var(--accent);
}

.ptrace__clear {
  margin-left: auto;
  padding: 0 6px;
  border: none;
  background: transparent;
  font-size: 10px;
  color: var(--text-muted);
  cursor: pointer;
}
.ptrace__clear:hover {
  color: var(--text-primary);
}

.ptrace--pane .ptrace__feed {
  flex: 1;
  overflow-y: auto;
  padding: 6px 10px 10px;
}

/* ============================================================
   FLOATING VARIANT
   左下角固定浮层，无框无背景，文字轻盈融合页面
   ============================================================ */
.ptrace--floating {
  position: fixed;
  left: 12px;
  bottom: 8px;
  z-index: 300;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  max-height: 14vh;
  max-width: 380px;
}

.ptrace__float-scroll {
  width: 100%;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 0;
  margin-bottom: 2px;
  scrollbar-width: none;
}
.ptrace__float-scroll::-webkit-scrollbar { display: none; }

/* floating 行加来源色左侧条 */
.ptrace__row--float {
  padding: 2px 4px;
  border-left: 2px solid transparent;
  opacity: 0.48;
  transition: opacity 0.25s;
  text-shadow: none;
}
.ptrace__row--float:hover { opacity: 0.88; }

/* 来源色（保持鲜艳的标志色） */
.ptrace__row--src-llm { border-left-color: rgba(167, 139, 250, 0.7); }
.ptrace__row--src-asr { border-left-color: rgba(34, 211, 238, 0.7); }
.ptrace__row--src-tts { border-left-color: rgba(52, 211, 153, 0.7); }
.ptrace__row--src-tool_call,
.ptrace__row--src-tool_result { border-left-color: rgba(251, 191, 36, 0.6); }
.ptrace__row--src-process { border-left-color: rgba(167, 139, 250, 0.5); }
.ptrace__row--src-search { border-left-color: rgba(96, 165, 250, 0.6); }
.ptrace__row--src-memory { border-left-color: rgba(232, 121, 249, 0.6); }

.ptrace__row--float.ptrace__row--error { opacity: 1; }

.ptrace__row--float .ptrace__source {
  min-width: 24px;
  color: var(--text-muted);
  font-weight: 500;
  font-size: 9.5px;
}
.ptrace__row--float .ptrace__time {
  color: var(--text-muted);
  width: 62px;
  font-size: 9.5px;
}
.ptrace__row--float .ptrace__text { color: var(--text-primary); font-size: 10.5px; }
.ptrace__row--float .ptrace__ms { color: var(--text-muted); font-size: 9.5px; }

.ptrace__empty--float {
  padding: 12px 4px;
  text-align: left;
  color: var(--text-muted);
  font-size: 10.5px;
}

/* bar 行 */
.ptrace__float-bar {
  display: flex;
  align-items: center;
  gap: 4px;
}

.ptrace__toggle {
  height: 28px;
  padding: 0 10px;
  border: none;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.02em;
  transition: color 0.15s;
  flex: none;
}
.ptrace__toggle:hover {
  color: var(--text-primary);
}

.ptrace__clear--float {
  height: 28px;
  width: 28px;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  transition: color 0.15s;
  flex: none;
}
.ptrace__clear--float:hover {
  color: var(--error);
}

/* ============================================================
   INLINE VARIANT
   流式嵌入，无外框，跟随文档流
   ============================================================ */
.ptrace--inline {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 4px 0;
}

.ptrace__row--inline {
  padding: 1px 2px;
  font-size: 11px;
  opacity: 0.8;
}
</style>
